"""Bounded inputs and immutable provenance objects."""
from dataclasses import dataclass, field
from enum import StrEnum
from uuid import UUID, uuid5
from hashlib import sha256

from app.domain.models import Snapshot


class Role(StrEnum):
    CONTRACT = "CONTRACT"
    INVOICES = "INVOICES"
    PAYMENTS = "PAYMENTS"


class ImportIssue(ValueError):
    """Safe error returned by the import boundary."""

    def __init__(self, code: str, message: str, *, file: str | None = None,
                 row: int | None = None, field: str | None = None, other_row: int | None = None,
                 status: int = 422):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status
        self.details = {
            k: v for k, v in {"file_name": file, "row": row, "field": field,
                              "other_row": other_row}.items() if v is not None
        }


@dataclass(frozen=True, slots=True)
class FileInput:
    name: str
    content: bytes = field(repr=False)


@dataclass(frozen=True, slots=True)
class SourceDocument:
    id: UUID
    role: Role
    name: str
    sha256: str
    mime: str
    content: bytes = field(repr=False)
    parse_state: str = "PARSED"
    contract_hint: str | None = None


@dataclass(frozen=True, slots=True)
class Evidence:
    id: str
    document_id: UUID
    kind: str
    page: int | None = None
    sheet: str | None = None
    record: int | None = None
    row: int | None = None
    text: str | None = None
    values: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True, slots=True)
class PreparedImport:
    id: UUID
    fingerprint: str
    snapshot: Snapshot
    documents: tuple[SourceDocument, ...]
    evidence: tuple[Evidence, ...]
    warnings: tuple[str, ...]


def make_document(revision: UUID, role: Role, file: FileInput, mime: str,
                  hint: str | None = None, parse_state: str = "PARSED") -> SourceDocument:
    digest = sha256(file.content).hexdigest()
    # Identical files in different revisions never have interchangeable evidence IDs.
    doc_id = uuid5(revision, f"{role}:{file.name}:{digest}")
    return SourceDocument(doc_id, role, file.name, digest, mime, file.content, parse_state, hint)


def evidence_id(document: SourceDocument, locator: str) -> str:
    return str(uuid5(document.id, locator))
