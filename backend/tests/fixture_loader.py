"""TEST ONLY: load CSV fixtures and preconfirmed terms, not golden audit results."""
import csv
from datetime import date
from decimal import Decimal
import json
from pathlib import Path

from app.domain.models import (
    ApprovalStatus, Contract, IdentityStatus, Invoice, Payment, Snapshot, TermStatus, TermType,
)

PUBLIC = Path(__file__).resolve().parents[2] / "data/public"


def load_snapshot(root: Path = PUBLIC) -> Snapshot:
    def records(name):
        with (root / "inputs" / name).open(encoding="utf-8", newline="") as file:
            return list(csv.DictReader(file))

    invoices = tuple(Invoice(
        invoice_id=r["invoice_id"], supplier_id=r["supplier_id"],
        supplier_name=r["supplier_name"], contract_id=r["contract_id"],
        invoice_date=date.fromisoformat(r["invoice_date"]),
        approval_status=ApprovalStatus(r["approval_status"]),
        approved_on=date.fromisoformat(r["approved_on"]) if r["approved_on"] else None,
        amount=Decimal(r["amount"]), currency=r["currency"],
        evidence_ids=(f'INV:{r["invoice_id"]}',),
    ) for r in records("invoices.csv"))
    payments = tuple(Payment(
        payment_id=r["payment_id"], supplier_id=r["supplier_id"] or None,
        invoice_id=r["invoice_id"] or None, payment_date=date.fromisoformat(r["payment_date"]),
        amount=Decimal(r["amount"]), currency=r["currency"], purpose=r["purpose"],
        evidence_ids=(f'PAY:{r["payment_id"]}',),
    ) for r in records("payments.csv"))
    # Explicit fixture of USER-CONFIRMED terms. Not an extraction or production import path.
    terms = json.loads((root / "golden/expected_contract_terms.json").read_text(encoding="utf-8"))
    contracts = tuple(Contract(
        contract_id=r["contract_id"], supplier_id=r["supplier_id"],
        identity_status=IdentityStatus(r["identity_status"]), term_type=TermType(r["term_type"]),
        term_status=TermStatus(r["term_status"]), calendar_days=r["calendar_days"],
        fixed_due_date=date.fromisoformat(r["fixed_due_date"]) if r["fixed_due_date"] else None,
        trigger=r["trigger"], evidence_ids=(r["source"]["evidence_id"],),
    ) for r in terms)
    return Snapshot(invoices, payments, contracts)
