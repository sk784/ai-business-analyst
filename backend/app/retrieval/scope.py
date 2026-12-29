"""Exact identity constraints precede ranking. Filename candidates are not verified."""
from dataclasses import dataclass, field
import re
from uuid import UUID

from app.application.revisions import Revision, ServiceError
from app.domain.models import IdentityStatus
from app.ingestion.models import Role

# Recognize the public ID namespaces, including unknown IDs; exact explicit filters
# also support other valid business IDs. Never fuzzy-match identifiers.
MENTION = re.compile(r"(?<![\w-])([CIS]-[A-Z0-9][A-Z0-9_-]*)(?![\w-])", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class Scope:
    documents: dict[UUID, str]  # REVIEW_CANDIDATE, VERIFIED, UNBOUND
    contracts: tuple[str, ...]
    reason: str | None = None
    verified_contract_ids: dict[UUID,str] = field(default_factory=dict)


def resolve_scope(rev: Revision, query: str, contract_id: str | None = None,
                  supplier_id: str | None = None, document_id: UUID | None = None) -> Scope:
    contracts = {c.contract_id: c for c in rev.source.snapshot.contracts}
    invoices = {i.invoice_id: i for i in rev.source.snapshot.invoices}
    suppliers = {c.supplier_id for c in contracts.values()}
    # Standard IDs are case-sensitive in the domain. Case-insensitive user mentions
    # map only if unambiguous; explicit filters must be exact.
    lookup = {}
    for cid in (*contracts, *invoices, *suppliers):
        lookup.setdefault(cid.casefold(), set()).add(cid)
    selected_contracts, selected_suppliers = set(), set()
    if contract_id is not None:
        if contract_id not in contracts:
            return Scope({}, (), "CONTRACT_NOT_FOUND")
        selected_contracts.add(contract_id)
    if supplier_id is not None:
        if supplier_id not in suppliers:
            return Scope({}, (), "SUPPLIER_NOT_FOUND")
        selected_suppliers.add(supplier_id)
    for mention in MENTION.findall(query):
        possible = lookup.get(mention.casefold(), set())
        if len(possible) != 1:
            return Scope({}, (), "ID_NOT_FOUND_OR_AMBIGUOUS")
        value = next(iter(possible))
        # If a nonstandard namespace collides, refuse instead of widening scope.
        kinds = sum((value in contracts, value in invoices, value in suppliers))
        if kinds != 1:
            return Scope({}, (), "ID_NOT_FOUND_OR_AMBIGUOUS")
        if value in contracts:
            selected_contracts.add(value)
        elif value in invoices:
            selected_contracts.add(invoices[value].contract_id)
        else:
            selected_suppliers.add(value)
    if len(selected_contracts) > 1 or len(selected_suppliers) > 1:
        return Scope({}, (), "CONFLICTING_SCOPE")
    if selected_contracts and selected_suppliers and any(
        contracts[c].supplier_id not in selected_suppliers for c in selected_contracts
    ):
        return Scope({}, (), "CONFLICTING_SCOPE")
    allowed = selected_contracts or {
        cid for cid, c in contracts.items() if not selected_suppliers or c.supplier_id in selected_suppliers
    }
    explicit = bool(selected_contracts or selected_suppliers)
    evidence_docs = {e.id: e.document_id for e in rev.source.evidence}
    verified = {evidence_docs[eid]: c.contract_id for c in contracts.values()
                if c.identity_status == IdentityStatus.VERIFIED
                for eid in c.evidence_ids if eid in evidence_docs}
    bound_contracts = set(verified.values())
    result = {}
    for doc in rev.source.documents:
        if doc.role != Role.CONTRACT or (document_id is not None and doc.id != document_id):
            continue
        if doc.id in verified:
            if verified[doc.id] in allowed:
                result[doc.id] = "VERIFIED"
        elif doc.contract_hint in allowed and doc.contract_hint not in bound_contracts:
            result[doc.id] = "REVIEW_CANDIDATE"
        elif not explicit:
            # An unmatched file may be browsed, but never asserted to be a specific contract.
            result[doc.id] = "UNBOUND"
    return Scope(result, tuple(sorted(allowed)), None if result else "NO_SCOPED_DOCUMENT",
                 {did:cid for did,cid in verified.items() if did in result})
