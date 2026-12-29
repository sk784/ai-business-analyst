"""Application layer: explicit confirmation, immutable revisions and report lifecycle."""
from dataclasses import dataclass, replace
from datetime import date
from uuid import UUID, uuid4

from app.domain.models import (
    Contract, DomainError, IdentityStatus, Snapshot, TermStatus, TermType,
)
from app.domain.reconcile import RULE_VERSION
from app.ingestion.models import PreparedImport, Role


class ServiceError(ValueError):
    def __init__(self, code: str, message: str, status: int):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def missing():
    return ServiceError("NOT_FOUND", "Объект не найден", 404)


def conflict(message="Ревизия изменена или уже закрыта"):
    return ServiceError("CONFLICT", message, 409)


@dataclass(frozen=True, slots=True)
class Dataset:
    id: UUID
    name: str


@dataclass(frozen=True, slots=True)
class Revision:
    dataset_id: UUID
    number: int
    version: int
    state: str
    source: PreparedImport
    # Exact user-confirmed quote, kept separately from the supporting page.
    confirmations: tuple[tuple[str, str], ...] = ()

    @property
    def id(self):
        return self.source.id


@dataclass(frozen=True, slots=True)
class Confirmation:
    expected_version: int
    identity_status: IdentityStatus
    term_type: TermType
    source_doc_id: UUID | None
    evidence_id: str | None
    quote: str | None
    calendar_days: int | None
    fixed_due_date: date | None


@dataclass(frozen=True, slots=True)
class Report:
    id: UUID
    revision_id: UUID
    as_of: date
    completeness: bool
    rule_version: str
    result: dict


def new_revision(dataset_id, number, source):
    return Revision(dataset_id, number, 1, "DRAFT", source)


def check_draft(rev: Revision, expected_version: int):
    if rev.state != "DRAFT" or rev.version != expected_version:
        raise conflict()


def confirm(rev: Revision, contract_id: str, command: Confirmation) -> Revision:
    check_draft(rev, command.expected_version)
    current = next((c for c in rev.source.snapshot.contracts if c.contract_id == contract_id), None)
    if current is None:
        raise missing()
    identity, term = command.identity_status, command.term_type
    doc_id, eid, quote = command.source_doc_id, command.evidence_id, command.quote
    normalized = " ".join(quote.split()) if quote else ""
    if identity == IdentityStatus.VERIFIED:
        doc = next((d for d in rev.source.documents if d.id == doc_id), None)
        ev = next((e for e in rev.source.evidence if e.id == eid), None)
        if (
            doc is None or doc.role != Role.CONTRACT or doc.parse_state != "PARSED"
            or ev is None or ev.document_id != doc.id or ev.kind != "PDF"
            or not normalized or not ev.text or normalized not in ev.text
        ):
            raise ServiceError("EVIDENCE_INVALID", "Нужна точная цитата из PDF этой ревизии", 422)
        # A document may attest only one contract in this bounded MVP.
        evidence_docs = {e.id: e.document_id for e in rev.source.evidence}
        for other in rev.source.snapshot.contracts:
            if other.contract_id != contract_id and other.identity_status == IdentityStatus.VERIFIED:
                if any(evidence_docs.get(ref) == doc.id for ref in other.evidence_ids):
                    raise ServiceError("DOCUMENT_ALREADY_BOUND", "PDF уже привязан к другому договору", 409)
    else:
        if term != TermType.UNKNOWN or doc_id is not None or eid is not None or quote is not None:
            raise ServiceError("UNVERIFIED_IDENTITY", "Для неподтверждённой идентичности срок неизвестен", 422)
    allowed = term in (TermType.FIXED_DATE, TermType.CALENDAR_DAYS_AFTER_APPROVAL)
    if term == TermType.FIXED_DATE and command.fixed_due_date is not None:
        # The fixed date cannot precede approval for any applicable invoice.
        if any(i.contract_id == contract_id and i.approved_on is not None
               and i.approved_on > command.fixed_due_date for i in rev.source.snapshot.invoices):
            raise ServiceError("FIXED_DATE_BEFORE_APPROVAL", "Срок раньше даты подтверждения счёта", 422)
    try:
        updated = Contract(
            current.contract_id, current.supplier_id, identity, term,
            TermStatus.VERIFIED if allowed else TermStatus.NEEDS_REVIEW,
            command.calendar_days, command.fixed_due_date,
            "APPROVAL" if term == TermType.CALENDAR_DAYS_AFTER_APPROVAL else None,
            (eid,) if eid else (),
        )
    except DomainError:
        raise ServiceError("TERM_INVALID", "Некорректное условие оплаты", 422) from None
    entries = tuple(updated if c.contract_id == contract_id else c for c in rev.source.snapshot.contracts)
    new_source = replace(rev.source, snapshot=replace(rev.source.snapshot, contracts=entries))
    confirmations = dict(rev.confirmations)
    if normalized:
        confirmations[contract_id] = normalized
    else:
        confirmations.pop(contract_id, None)
    return replace(rev, version=rev.version + 1, source=new_source,
                   confirmations=tuple(sorted(confirmations.items())))


def seal(rev: Revision, expected_version: int) -> Revision:
    check_draft(rev, expected_version)
    return replace(rev, state="SEALED", version=rev.version + 1)
