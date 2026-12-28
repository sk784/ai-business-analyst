"""Deterministic financial reconciliation; no I/O and no LLM."""
from collections import defaultdict
from dataclasses import fields, replace
from datetime import date, timedelta
from decimal import Decimal, localcontext
from typing import TypeVar

from .models import (
    ZERO, ApprovalStatus, AuditResult, Classification, Contract, DomainError, DueStatus,
    Finding, FindingType, IdentityStatus, Invoice, InvoiceResult, Payment, PaymentResult,
    PaymentStatus, ScopeStatus, Snapshot, Summary, TermStatus, TermType, validate_date,
)

RULE_VERSION = "v1.0"
T = TypeVar("T", Invoice, Payment, Contract)


def refs(*groups: tuple[str, ...]) -> tuple[str, ...]:
    """Stable unique references, also when input rows are permuted."""
    return tuple(sorted({ref for group in groups for ref in group}))


def deduplicate(entries: tuple[T, ...], id_field: str) -> dict[str, T]:
    """Identical normalized business data merges evidence; conflict fails closed."""
    result: dict[str, T] = {}
    for entry in entries:
        key = getattr(entry, id_field)
        existing = result.get(key)
        if existing is not None:
            if any(getattr(existing, f.name) != getattr(entry, f.name)
                   for f in fields(entry) if f.name != "evidence_ids"):
                raise DomainError(f"Conflicting duplicate {id_field}: {key}")
            entry = replace(entry, evidence_ids=refs(existing.evidence_ids, entry.evidence_ids))
        else:
            entry = replace(entry, evidence_ids=refs(entry.evidence_ids))
        result[key] = entry
    return dict(sorted(result.items()))


def _due_date(invoice: Invoice, contract: Contract) -> tuple[date | None, str | None]:
    if contract.term_status != TermStatus.VERIFIED:
        return None, "UNVERIFIED_OR_UNSUPPORTED_TERM"
    assert invoice.approved_on is not None  # guaranteed by normalized model and scope
    if contract.term_type == TermType.FIXED_DATE:
        assert contract.fixed_due_date is not None
        if contract.fixed_due_date < invoice.approved_on:
            return None, "FIXED_DATE_BEFORE_APPROVAL"
        return contract.fixed_due_date, None
    if contract.term_type == TermType.CALENDAR_DAYS_AFTER_APPROVAL:
        assert contract.calendar_days is not None
        try:
            return invoice.approved_on + timedelta(days=contract.calendar_days), None
        except OverflowError:
            return None, "DUE_DATE_OUT_OF_RANGE"
    return None, "UNSUPPORTED_TERM"


def _scope(invoice: Invoice, contract: Contract | None, as_of: date):
    # A dated future confirmation is outside the chosen snapshot, not an overdue obligation.
    if invoice.invoice_date > as_of or (
        invoice.approved_on is not None and invoice.approved_on > as_of
    ):
        return ScopeStatus.EXCLUDED_FUTURE, "AFTER_CUTOFF"
    if invoice.approval_status != ApprovalStatus.APPROVED:
        return ScopeStatus.EXCLUDED_UNCONFIRMED, "INVOICE_UNCONFIRMED"
    if contract is None:
        return ScopeStatus.EXCLUDED_UNCONFIRMED, "CONTRACT_MISSING"
    if contract.supplier_id != invoice.supplier_id:
        return ScopeStatus.EXCLUDED_UNCONFIRMED, "CONTRACT_SUPPLIER_MISMATCH"
    if contract.identity_status != IdentityStatus.VERIFIED:
        return ScopeStatus.EXCLUDED_UNCONFIRMED, "CONTRACT_IDENTITY_UNVERIFIED"
    return ScopeStatus.IN_SCOPE, None


def _money_sum(values) -> Decimal:
    return sum(values, ZERO)


def reconcile(snapshot: Snapshot, as_of: date, completeness: bool,
              rule_version: str = RULE_VERSION) -> AuditResult:
    """Calculate a normalized snapshot as of an explicit inclusive calendar date.

    Completeness is declared by the user, not established by this calculation.
    Invalid normalized models and conflicting duplicate IDs fail closed.
    """
    validate_date(as_of)
    if type(completeness) is not bool:
        raise DomainError("Completeness declaration must be boolean")
    if rule_version != RULE_VERSION:
        raise DomainError("Unsupported rule version")
    # Exact within the supported max sizes, even if caller altered Decimal context.
    with localcontext() as ctx:
        ctx.prec = 32
        return _reconcile(snapshot, as_of, completeness, rule_version)


def _reconcile(snapshot: Snapshot, as_of: date, completeness: bool, rule_version: str):
    invoices = deduplicate(snapshot.invoices, "invoice_id")
    payments = deduplicate(snapshot.payments, "payment_id")
    contracts = deduplicate(snapshot.contracts, "contract_id")
    names: dict[str, str] = {}
    owners: dict[str, str] = {}
    for invoice in invoices.values():
        if names.setdefault(invoice.supplier_id, invoice.supplier_name) != invoice.supplier_name:
            raise DomainError(f"Conflicting supplier name: {invoice.supplier_id}")
        if owners.setdefault(invoice.contract_id, invoice.supplier_id) != invoice.supplier_id:
            raise DomainError(f"Conflicting invoice contract supplier: {invoice.contract_id}")

    scopes = {iid: _scope(inv, contracts.get(inv.contract_id), as_of)
              for iid, inv in invoices.items()}
    linked: dict[str, list[Payment]] = defaultdict(list)
    payment_results: list[PaymentResult] = []
    findings: list[Finding] = []

    def finding(kind: FindingType, subjects: tuple[str, ...], amount: Decimal | None,
                reason: str, evidence: tuple[str, ...]) -> None:
        findings.append(Finding(kind, subjects, amount, f"{rule_version}:{kind.value}",
                                reason, evidence))

    for payment in payments.values():
        invoice = invoices.get(payment.invoice_id) if payment.invoice_id else None
        evidence = refs(payment.evidence_ids, invoice.evidence_ids if invoice else ())
        if payment.payment_date > as_of:
            payment_results.append(PaymentResult(
                payment.payment_id, payment.amount, Classification.OUT_OF_SCOPE,
                None, "AFTER_CUTOFF", payment.evidence_ids,
            ))
            continue
        reason = None
        if payment.invoice_id is None:
            reason = "MISSING_INVOICE_LINK"
        elif invoice is None:
            reason = "UNKNOWN_INVOICE"
        elif payment.supplier_id is None:
            reason = "MISSING_SUPPLIER_LINK"
        elif payment.supplier_id != invoice.supplier_id:
            reason = "SUPPLIER_MISMATCH"
        elif scopes[invoice.invoice_id][0] != ScopeStatus.IN_SCOPE:
            reason = "INVOICE_NOT_CONFIRMED_AT_CUTOFF"
        elif invoice.approved_on is not None and payment.payment_date < invoice.approved_on:
            reason = "BEFORE_APPROVAL"
        if reason is not None:
            payment_results.append(PaymentResult(
                payment.payment_id, payment.amount, Classification.UNALLOCATED,
                None, reason, evidence,
            ))
            finding(FindingType.UNMATCHED_PAYMENT, (payment.payment_id,),
                    payment.amount, reason, evidence)
        else:
            assert invoice is not None
            linked[invoice.invoice_id].append(payment)
            payment_results.append(PaymentResult(
                payment.payment_id, payment.amount, Classification.LINKED,
                invoice.invoice_id, None, evidence,
            ))

    duplicate_invoices: set[str] = set()
    for iid, group in linked.items():
        signatures: dict[tuple, list[Payment]] = defaultdict(list)
        for payment in group:
            normalized = " ".join(payment.purpose.split()).casefold()
            if normalized:
                signatures[(payment.supplier_id, iid, payment.payment_date,
                            payment.amount, normalized)].append(payment)
        for matched in signatures.values():
            if len(matched) > 1:
                duplicate_invoices.add(iid)
                finding(
                    FindingType.SUSPECTED_DUPLICATE_PAYMENT,
                    tuple(sorted(p.payment_id for p in matched)),
                    None, "DISTINCT_IDS_SAME_NONEMPTY_PURPOSE_AND_SIGNATURE",
                    refs(invoices[iid].evidence_ids, *(p.evidence_ids for p in matched)),
                )

    invoice_results: list[InvoiceResult] = []
    for iid, invoice in invoices.items():
        scope, scope_reason = scopes[iid]
        contract = contracts.get(invoice.contract_id)
        invoice_evidence = invoice.evidence_ids
        if scope != ScopeStatus.IN_SCOPE:
            review = scope == ScopeStatus.EXCLUDED_UNCONFIRMED
            if review:
                extra = contract.evidence_ids if contract and scope_reason != "INVOICE_UNCONFIRMED" else ()
                finding(FindingType.UNCONFIRMED_OBLIGATION, (iid,), invoice.amount,
                        scope_reason or "UNCONFIRMED", refs(invoice_evidence, extra))
            invoice_results.append(InvoiceResult(
                iid, invoice.contract_id, invoice.supplier_id, invoice.amount, scope,
                None, None, None, None, None, None, None, None, (),
                review, scope_reason, invoice_evidence,
            ))
            continue

        assert contract is not None
        group = linked[iid]
        payment_evidence = refs(invoice_evidence, *(p.evidence_ids for p in group))
        full_evidence = refs(payment_evidence, contract.evidence_ids)
        paid = _money_sum(p.amount for p in group)
        outstanding = max(invoice.amount - paid, ZERO)
        excess = max(paid - invoice.amount, ZERO)
        due_on, due_reason = _due_date(invoice, contract)

        if excess > ZERO:
            payment_status = PaymentStatus.EXCESS_PAYMENT
            finding(FindingType.EXCESS_PAYMENT, (iid,), excess,
                    "PAID_ABOVE_INVOICE_AMOUNT", payment_evidence)
        elif paid == ZERO:
            payment_status = PaymentStatus.UNPAID
        elif outstanding == ZERO:
            payment_status = PaymentStatus.PAID
        else:
            payment_status = PaymentStatus.PARTIALLY_PAID

        if outstanding == ZERO:
            due_status, overdue = DueStatus.NO_OUTSTANDING, ZERO
            days = None if due_on is None else 0
        elif due_on is None:
            due_status, overdue, days = DueStatus.UNKNOWN, None, None
            finding(FindingType.UNKNOWN_PAYMENT_TERMS, (iid,), None,
                    due_reason or "UNKNOWN_TERM", refs(invoice_evidence, contract.evidence_ids))
        elif as_of > due_on:
            due_status, overdue, days = DueStatus.OVERDUE, outstanding, (as_of - due_on).days
            finding(FindingType.OVERDUE_BALANCE, (iid,), overdue,
                    "KNOWN_DUE_DATE_PASSED", full_evidence)
        elif as_of == due_on:
            due_status, overdue, days = DueStatus.DUE_TODAY, ZERO, 0
        else:
            due_status, overdue, days = DueStatus.NOT_DUE, ZERO, 0

        invoice_results.append(InvoiceResult(
            iid, invoice.contract_id, invoice.supplier_id, invoice.amount, scope,
            payment_status, due_status, paid, outstanding, excess, overdue, due_on, days,
            tuple(p.payment_id for p in group),
            iid in duplicate_invoices or due_status == DueStatus.UNKNOWN,
            due_reason, full_evidence,
        ))

    approved = [i for i in invoice_results if i.scope_status == ScopeStatus.IN_SCOPE]
    registered = [i for i in invoice_results if i.scope_status != ScopeStatus.EXCLUDED_FUTURE]
    unconfirmed = [i for i in registered if i.scope_status == ScopeStatus.EXCLUDED_UNCONFIRMED]
    linked_p = [p for p in payment_results if p.classification == Classification.LINKED]
    unmatched = [p for p in payment_results if p.classification == Classification.UNALLOCATED]
    future_p = [p for p in payment_results if p.classification == Classification.OUT_OF_SCOPE]
    bank = linked_p + unmatched

    def invoice_total(field: str) -> Decimal:
        return _money_sum(getattr(i, field) for i in approved if getattr(i, field) is not None)

    def due_total(status: DueStatus) -> Decimal:
        return _money_sum(i.outstanding_amount for i in approved if i.due_status == status)

    summary = Summary(
        total_registered_invoices=_money_sum(i.invoice_amount for i in registered),
        total_confirmed_invoices=_money_sum(i.invoice_amount for i in approved),
        total_linked_paid=invoice_total("paid_amount"),
        total_settled_within_invoice=_money_sum(
            min(i.invoice_amount, i.paid_amount) for i in approved
        ),
        total_excess=invoice_total("overpaid_amount"),
        total_outstanding=invoice_total("outstanding_amount"),
        total_overdue=due_total(DueStatus.OVERDUE),
        total_due_today=due_total(DueStatus.DUE_TODAY),
        total_not_due=due_total(DueStatus.NOT_DUE),
        total_unknown_due=due_total(DueStatus.UNKNOWN),
        total_unallocated=_money_sum(p.amount for p in unmatched),
        total_in_scope_unique_bank_paid=_money_sum(p.amount for p in bank),
        total_payments_after_cutoff=_money_sum(p.amount for p in future_p),
        total_unconfirmed_invoices=_money_sum(i.invoice_amount for i in unconfirmed),
        invoice_count_in_scope=len(registered),
        approved_count_in_scope=len(approved),
        payment_raw_rows=len(snapshot.payments),
        payment_unique_count=len(payments),
        payment_count_in_scope=len(bank),
        linked_payment_count=len(linked_p),
        unmatched_payment_count=len(unmatched),
        ignored_duplicate_row_count=len(snapshot.payments) - len(payments),
        finding_count=len(findings),
    )
    _verify_invariants(summary, invoice_results, payment_results)
    limitations = ["ONLY_SUPPLIED_DATA"]
    if summary.total_unallocated > ZERO:
        limitations.append("UNALLOCATED_MAY_AFFECT_BALANCES")
    if not completeness:
        limitations.append("COMPLETENESS_NOT_DECLARED")
    if summary.total_unknown_due > ZERO:
        limitations.append("SOME_PAYMENT_TERMS_UNKNOWN")
    return AuditResult(
        as_of, completeness, rule_version, not completeness, "RUB", summary,
        tuple(invoice_results), tuple(payment_results),
        tuple(sorted(findings, key=lambda f: (f.type.value, f.subjects))),
        tuple(limitations),
    )


def _verify_invariants(s: Summary, invoices: list[InvoiceResult],
                       payments: list[PaymentResult]) -> None:
    if (
        s.total_confirmed_invoices - s.total_linked_paid + s.total_excess
        != s.total_outstanding
        or s.total_outstanding != (
            s.total_overdue + s.total_due_today + s.total_not_due + s.total_unknown_due
        )
        or s.total_in_scope_unique_bank_paid != s.total_linked_paid + s.total_unallocated
        or s.total_confirmed_invoices != s.total_settled_within_invoice + s.total_outstanding
        or len({p.payment_id for p in payments}) != s.payment_unique_count
    ):
        raise RuntimeError("Financial invariant failed; do not publish the result")
    linked_ids = [pid for inv in invoices for pid in inv.linked_payment_ids]
    linked_payment_ids = [
        p.payment_id for p in payments if p.classification == Classification.LINKED
    ]
    if sorted(linked_ids) != sorted(linked_payment_ids) or len(set(linked_ids)) != len(linked_ids):
        raise RuntimeError("Payment allocation invariant failed")
