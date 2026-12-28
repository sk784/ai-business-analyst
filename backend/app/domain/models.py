"""Immutable domain objects. No persistence, framework or model dependencies."""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, localcontext
from enum import StrEnum
import re


ZERO = Decimal("0.00")
MAX_AMOUNT = Decimal("999999999999.99")
ID_PATTERN = re.compile(r"[A-Za-z0-9_-]{1,64}")


class DomainError(ValueError):
    """Invalid normalized data or inconsistent identities."""


class ApprovalStatus(StrEnum):
    APPROVED = "APPROVED"
    UNCONFIRMED = "UNCONFIRMED"


class IdentityStatus(StrEnum):
    VERIFIED = "VERIFIED"
    UNKNOWN = "UNKNOWN"
    CONFLICT = "CONFLICT"


class TermType(StrEnum):
    CALENDAR_DAYS_AFTER_APPROVAL = "CALENDAR_DAYS_AFTER_APPROVAL"
    FIXED_DATE = "FIXED_DATE"
    UNKNOWN = "UNKNOWN"
    UNSUPPORTED = "UNSUPPORTED"


class TermStatus(StrEnum):
    VERIFIED = "VERIFIED"
    PROPOSED = "PROPOSED"
    NEEDS_REVIEW = "NEEDS_REVIEW"


class ScopeStatus(StrEnum):
    IN_SCOPE = "IN_SCOPE"
    EXCLUDED_FUTURE = "EXCLUDED_FUTURE"
    EXCLUDED_UNCONFIRMED = "EXCLUDED_UNCONFIRMED"


class PaymentStatus(StrEnum):
    UNPAID = "UNPAID"
    PARTIALLY_PAID = "PARTIALLY_PAID"
    PAID = "PAID"
    EXCESS_PAYMENT = "EXCESS_PAYMENT"


class DueStatus(StrEnum):
    OVERDUE = "OVERDUE"
    DUE_TODAY = "DUE_TODAY"
    NOT_DUE = "NOT_DUE"
    UNKNOWN = "UNKNOWN"
    NO_OUTSTANDING = "NO_OUTSTANDING"


class Classification(StrEnum):
    LINKED = "LINKED"
    UNALLOCATED = "UNALLOCATED"
    OUT_OF_SCOPE = "OUT_OF_SCOPE"


class FindingType(StrEnum):
    EXCESS_PAYMENT = "EXCESS_PAYMENT"
    OVERDUE_BALANCE = "OVERDUE_BALANCE"
    SUSPECTED_DUPLICATE_PAYMENT = "SUSPECTED_DUPLICATE_PAYMENT"
    UNMATCHED_PAYMENT = "UNMATCHED_PAYMENT"
    UNKNOWN_PAYMENT_TERMS = "UNKNOWN_PAYMENT_TERMS"
    UNCONFIRMED_OBLIGATION = "UNCONFIRMED_OBLIGATION"


def validate_id(value: str | None, *, optional: bool = False) -> None:
    if optional and value is None:
        return
    if not isinstance(value, str) or not ID_PATTERN.fullmatch(value):
        raise DomainError("Invalid business identifier")


def validate_date(value: date) -> None:
    if type(value) is not date:
        raise DomainError("Expected a calendar date without a time")


def validate_money(value: Decimal, currency: str) -> Decimal:
    if currency != "RUB":
        raise DomainError("Only RUB is supported")
    if (
        not isinstance(value, Decimal)
        or not value.is_finite()
        or value <= ZERO
        or value > MAX_AMOUNT
        or value.as_tuple().exponent < -2
    ):
        raise DomainError("Expected positive finite Decimal with up to two decimal places")
    with localcontext() as ctx:
        ctx.prec = 32
        return value.quantize(Decimal("0.01"))


def validate_refs(refs: tuple[str, ...]) -> None:
    if not isinstance(refs, tuple) or any(
        not isinstance(ref, str) or not ref.strip() for ref in refs
    ):
        raise DomainError("Invalid evidence references")


@dataclass(frozen=True, slots=True)
class Invoice:
    invoice_id: str
    supplier_id: str
    supplier_name: str
    contract_id: str
    invoice_date: date
    approval_status: ApprovalStatus
    approved_on: date | None
    amount: Decimal
    currency: str = "RUB"
    evidence_ids: tuple[str, ...] = ()

    def __post_init__(self):
        for value in (self.invoice_id, self.supplier_id, self.contract_id):
            validate_id(value)
        if not isinstance(self.supplier_name, str) or not self.supplier_name.strip():
            raise DomainError("Supplier name required")
        validate_date(self.invoice_date)
        if not isinstance(self.approval_status, ApprovalStatus):
            raise DomainError("Invalid approval status")
        if self.approval_status == ApprovalStatus.APPROVED:
            if self.approved_on is None:
                raise DomainError("Approved invoice requires approval date")
        elif self.approved_on is not None:
            raise DomainError("Unconfirmed invoice cannot have approval date")
        if self.approved_on is not None:
            validate_date(self.approved_on)
            if self.approved_on < self.invoice_date:
                raise DomainError("Approval date before invoice date")
        object.__setattr__(self, "amount", validate_money(self.amount, self.currency))
        validate_refs(self.evidence_ids)


@dataclass(frozen=True, slots=True)
class Payment:
    payment_id: str
    supplier_id: str | None
    invoice_id: str | None
    payment_date: date
    amount: Decimal
    currency: str = "RUB"
    purpose: str = ""
    evidence_ids: tuple[str, ...] = ()

    def __post_init__(self):
        validate_id(self.payment_id)
        validate_id(self.supplier_id, optional=True)
        validate_id(self.invoice_id, optional=True)
        validate_date(self.payment_date)
        object.__setattr__(self, "amount", validate_money(self.amount, self.currency))
        if not isinstance(self.purpose, str):
            raise DomainError("Payment purpose must be a string")
        validate_refs(self.evidence_ids)


@dataclass(frozen=True, slots=True)
class Contract:
    contract_id: str
    supplier_id: str
    identity_status: IdentityStatus
    term_type: TermType
    term_status: TermStatus
    calendar_days: int | None = None
    fixed_due_date: date | None = None
    trigger: str | None = None
    evidence_ids: tuple[str, ...] = ()

    def __post_init__(self):
        validate_id(self.contract_id)
        validate_id(self.supplier_id)
        validate_refs(self.evidence_ids)
        if not isinstance(self.identity_status, IdentityStatus):
            raise DomainError("Invalid identity status")
        if not isinstance(self.term_type, TermType) or not isinstance(self.term_status, TermStatus):
            raise DomainError("Invalid term status or type")
        if self.term_type == TermType.CALENDAR_DAYS_AFTER_APPROVAL:
            if (
                type(self.calendar_days) is not int
                or not 0 <= self.calendar_days <= 365
                or self.fixed_due_date is not None
                or self.trigger != "APPROVAL"
            ):
                raise DomainError("Invalid calendar-day terms")
        elif self.term_type == TermType.FIXED_DATE:
            if self.fixed_due_date is None or self.calendar_days is not None or self.trigger is not None:
                raise DomainError("Invalid fixed-date terms")
            validate_date(self.fixed_due_date)
        elif any(value is not None for value in (self.calendar_days, self.fixed_due_date, self.trigger)):
            raise DomainError("Unknown or unsupported terms cannot have a due date rule")
        if self.term_status == TermStatus.VERIFIED and (
            self.identity_status != IdentityStatus.VERIFIED
            or self.term_type not in {TermType.FIXED_DATE, TermType.CALENDAR_DAYS_AFTER_APPROVAL}
            or not self.evidence_ids
        ):
            raise DomainError("Verified terms require verified identity, supported rule and evidence")


@dataclass(frozen=True, slots=True)
class Snapshot:
    invoices: tuple[Invoice, ...]
    payments: tuple[Payment, ...]
    contracts: tuple[Contract, ...]


@dataclass(frozen=True, slots=True)
class InvoiceResult:
    invoice_id: str
    contract_id: str
    supplier_id: str
    invoice_amount: Decimal
    scope_status: ScopeStatus
    payment_status: PaymentStatus | None
    due_status: DueStatus | None
    paid_amount: Decimal | None
    outstanding_amount: Decimal | None
    overpaid_amount: Decimal | None
    overdue_amount: Decimal | None
    due_on: date | None
    days_overdue: int | None
    linked_payment_ids: tuple[str, ...]
    requires_review: bool
    reason_code: str | None
    evidence_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class PaymentResult:
    payment_id: str
    amount: Decimal
    classification: Classification
    linked_invoice_id: str | None
    reason_code: str | None
    evidence_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Finding:
    type: FindingType
    subjects: tuple[str, ...]
    amount: Decimal | None
    rule_id: str
    reason_code: str
    evidence_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Summary:
    total_registered_invoices: Decimal
    total_confirmed_invoices: Decimal
    total_linked_paid: Decimal
    total_settled_within_invoice: Decimal
    total_excess: Decimal
    total_outstanding: Decimal
    total_overdue: Decimal
    total_due_today: Decimal
    total_not_due: Decimal
    total_unknown_due: Decimal
    total_unallocated: Decimal
    total_in_scope_unique_bank_paid: Decimal
    total_payments_after_cutoff: Decimal
    total_unconfirmed_invoices: Decimal
    invoice_count_in_scope: int
    approved_count_in_scope: int
    payment_raw_rows: int
    payment_unique_count: int
    payment_count_in_scope: int
    linked_payment_count: int
    unmatched_payment_count: int
    ignored_duplicate_row_count: int
    finding_count: int


@dataclass(frozen=True, slots=True)
class AuditResult:
    as_of: date
    completeness_declared: bool
    rule_version: str
    preliminary: bool
    currency: str
    summary: Summary
    invoices: tuple[InvoiceResult, ...]
    payments: tuple[PaymentResult, ...]
    findings: tuple[Finding, ...]
    limitations: tuple[str, ...]
