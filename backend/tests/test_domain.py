"""Boundary, adversarial and independent cent-based reference checks."""
from dataclasses import replace
from datetime import date, timedelta, datetime
from decimal import Decimal
import random
import unittest

from app.domain.models import (
    ApprovalStatus, Classification, Contract, DomainError, DueStatus, FindingType,
    IdentityStatus, Invoice, Payment, PaymentStatus, ScopeStatus, Snapshot, TermStatus, TermType,
)
from app.domain.reconcile import reconcile
from app.domain.serialize import to_jsonable

D = Decimal
BASE = date(2026, 1, 1)


def contract(**changes):
    c = Contract("C", "S", IdentityStatus.VERIFIED, TermType.CALENDAR_DAYS_AFTER_APPROVAL,
                 TermStatus.VERIFIED, 10, None, "APPROVAL", ("doc:p1",))
    return replace(c, **changes)


def invoice(**changes):
    i = Invoice("I", "S", "Supplier", "C", BASE, ApprovalStatus.APPROVED, BASE,
                D("100.00"), evidence_ids=("invoice:2",))
    return replace(i, **changes)


def payment(**changes):
    p = Payment("P", "S", "I", BASE + timedelta(days=1), D("40.00"), purpose="Pay",
                evidence_ids=("payment:2",))
    return replace(p, **changes)


def run(invoices=None, payments=None, contracts=None, cutoff=None):
    return reconcile(Snapshot(
        tuple([invoice()] if invoices is None else invoices),
        tuple([payment()] if payments is None else payments),
        tuple([contract()] if contracts is None else contracts),
    ), cutoff or BASE + timedelta(days=12), True)


class DomainBoundaryTests(unittest.TestCase):
    def test_empty_snapshot(self):
        result = run([], [], [])
        self.assertEqual(result.summary.total_outstanding, D("0.00"))
        self.assertEqual(result.summary.finding_count, 0)

    def test_no_payment(self):
        row = run(payments=[]).invoices[0]
        self.assertEqual(row.payment_status, PaymentStatus.UNPAID)
        self.assertEqual(row.outstanding_amount, D("100.00"))

    def test_decimal_cents_exact(self):
        i = invoice(amount=D("0.30"))
        p1 = payment(amount=D("0.10"))
        p2 = payment(payment_id="P2", amount=D("0.20"))
        result = run([i], [p1, p2]).invoices[0]
        self.assertEqual(result.payment_status, PaymentStatus.PAID)
        self.assertEqual(result.paid_amount, D("0.30"))

    def test_invalid_amounts(self):
        for amt in [D("0"), D("-1"), D("NaN"), D("sNaN"), D("Infinity"),
                    D("0.001"), D("1.000"), D("1000000000000"), 0.1, "1.00"]:
            with self.subTest(amt=amt), self.assertRaises(DomainError):
                payment(amount=amt)

    def test_currency_validation(self):
        with self.assertRaises(DomainError):
            payment(currency="EUR")

    def test_approval_status_consistency(self):
        for fields in [
            {"approved_on": BASE - timedelta(days=1)},
            {"approved_on": None},
            {"approval_status": ApprovalStatus.UNCONFIRMED},
            {"invoice_date": datetime(2026, 1, 1)},
        ]:
            with self.subTest(fields=fields), self.assertRaises(DomainError):
                invoice(**fields)

    def test_bad_identifier(self):
        for v in ["", " I", "bad/path", "a" * 65]:
            with self.subTest(v=v), self.assertRaises(DomainError):
                payment(payment_id=v)

    def test_invalid_contract_rules(self):
        for fields in [
            {"calendar_days": -1}, {"calendar_days": 366}, {"calendar_days": True},
            {"trigger": None}, {"evidence_ids": ()},
            {"identity_status": IdentityStatus.UNKNOWN},
            {"fixed_due_date": BASE},
        ]:
            with self.subTest(fields=fields), self.assertRaises(DomainError):
                contract(**fields)

    def test_zero_day_term_on_approval(self):
        result = run(payments=[], contracts=[contract(calendar_days=0)], cutoff=BASE)
        self.assertEqual(result.invoices[0].due_status, DueStatus.DUE_TODAY)
        self.assertEqual(result.invoices[0].days_overdue, 0)

    def test_payment_on_due_day(self):
        result = run(payments=[payment(payment_date=BASE + timedelta(days=10),
                                       amount=D("100.00"))], cutoff=BASE+timedelta(days=10))
        self.assertEqual(result.invoices[0].due_status, DueStatus.NO_OUTSTANDING)
        self.assertEqual(result.invoices[0].overdue_amount, D("0.00"))

    def test_fixed_date_before_approval_unknown(self):
        c = contract(term_type=TermType.FIXED_DATE, calendar_days=None,
                     trigger=None, fixed_due_date=BASE - timedelta(days=1))
        row = run(contracts=[c]).invoices[0]
        self.assertEqual(row.due_status, DueStatus.UNKNOWN)
        self.assertIsNone(row.overdue_amount)
        self.assertEqual(row.reason_code, "FIXED_DATE_BEFORE_APPROVAL")

    def test_proposed_term_not_used(self):
        row = run(contracts=[contract(term_status=TermStatus.PROPOSED)]).invoices[0]
        self.assertIsNone(row.due_on)
        self.assertIsNone(row.overdue_amount)

    def test_unknown_term_fully_paid(self):
        row = run(contracts=[contract(term_status=TermStatus.PROPOSED)],
                  payments=[payment(amount=D("100.00"))]).invoices[0]
        self.assertEqual(row.due_status, DueStatus.NO_OUTSTANDING)
        self.assertEqual(row.overdue_amount, D("0.00"))
        self.assertIsNone(row.days_overdue)

    def test_missing_contract_excludes_invoice(self):
        result = run(contracts=[])
        self.assertEqual(result.invoices[0].scope_status, ScopeStatus.EXCLUDED_UNCONFIRMED)
        self.assertIsNone(result.invoices[0].outstanding_amount)
        self.assertEqual(result.payments[0].classification, Classification.UNALLOCATED)

    def test_unverified_identity_excludes_invoice(self):
        c = contract(identity_status=IdentityStatus.UNKNOWN, term_status=TermStatus.PROPOSED)
        self.assertEqual(run(contracts=[c]).summary.total_confirmed_invoices, D("0.00"))

    def test_contract_supplier_conflict(self):
        result = run(contracts=[contract(supplier_id="S2")])
        self.assertEqual(result.invoices[0].reason_code, "CONTRACT_SUPPLIER_MISMATCH")
        self.assertEqual(result.summary.total_unallocated, D("40.00"))

    def test_supplier_mismatch(self):
        result = run(payments=[payment(supplier_id="S2")])
        self.assertEqual(result.payments[0].reason_code, "SUPPLIER_MISMATCH")
        self.assertEqual(result.summary.total_outstanding, D("100.00"))

    def test_unknown_invoice_and_missing_supplier(self):
        cases = [
            (payment(invoice_id="OTHER"), "UNKNOWN_INVOICE"),
            (payment(supplier_id=None), "MISSING_SUPPLIER_LINK"),
        ]
        for p, reason in cases:
            with self.subTest(reason=reason):
                self.assertEqual(run(payments=[p]).payments[0].reason_code, reason)

    def test_payment_before_approval(self):
        i = invoice(approved_on=BASE + timedelta(days=2))
        result = run(invoices=[i])
        self.assertEqual(result.payments[0].reason_code, "BEFORE_APPROVAL")
        self.assertEqual(result.summary.total_linked_paid, D("0.00"))

    def test_future_invoice_or_approval_out_of_scope(self):
        for i in [
            invoice(invoice_date=BASE + timedelta(days=20), approved_on=BASE+timedelta(days=20)),
            invoice(approved_on=BASE+timedelta(days=20)),
        ]:
            with self.subTest(i=i):
                result = run(invoices=[i])
                self.assertEqual(result.invoices[0].scope_status, ScopeStatus.EXCLUDED_FUTURE)
                self.assertEqual(result.summary.total_registered_invoices, D("0.00"))
                self.assertEqual(result.summary.total_unallocated, D("40.00"))

    def test_future_payment_excluded_inclusive_boundary(self):
        cutoff = BASE + timedelta(days=12)
        p1 = payment(payment_date=cutoff, amount=D("30.00"))
        p2 = payment(payment_id="P2", payment_date=cutoff+timedelta(days=1))
        result = run(payments=[p1,p2], cutoff=cutoff)
        self.assertEqual(result.summary.total_linked_paid, D("30.00"))
        self.assertEqual(result.summary.total_payments_after_cutoff, D("40.00"))

    def test_conflicting_duplicate_payment(self):
        with self.assertRaisesRegex(DomainError, "Conflicting duplicate payment_id"):
            run(payments=[payment(), payment(amount=D("40.01"))])

    def test_duplicate_payment_merges_evidence(self):
        result = run(payments=[payment(), payment(evidence_ids=("payment:7",))])
        self.assertEqual(result.summary.total_linked_paid, D("40.00"))
        self.assertEqual(result.summary.ignored_duplicate_row_count, 1)
        self.assertIn("payment:7", result.invoices[0].evidence_ids)

    def test_duplicate_invoice_merges_evidence(self):
        result = run(invoices=[invoice(), invoice(evidence_ids=("invoice:7",))])
        self.assertEqual(result.summary.total_confirmed_invoices, D("100.00"))
        self.assertIn("invoice:7", result.invoices[0].evidence_ids)

    def test_conflicting_duplicate_invoice(self):
        with self.assertRaisesRegex(DomainError, "Conflicting duplicate invoice_id"):
            run(invoices=[invoice(), invoice(amount=D("101.00"))])

    def test_distinct_id_same_signature_grouped_once(self):
        ps = [payment(purpose="PAY"), payment(payment_id="P2",purpose=" pay "),
              payment(payment_id="P3",purpose="Pay")]
        result = run(payments=ps)
        groups = [f for f in result.findings if f.type == FindingType.SUSPECTED_DUPLICATE_PAYMENT]
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0].subjects, ("P", "P2", "P3"))
        self.assertEqual(result.summary.total_linked_paid, D("120.00"))
        self.assertIsNone(groups[0].amount)

    def test_empty_purpose_no_duplicate_finding(self):
        result = run(payments=[payment(purpose=""), payment(payment_id="P2", purpose=" ")])
        self.assertNotIn(FindingType.SUSPECTED_DUPLICATE_PAYMENT, {f.type for f in result.findings})

    def test_same_amount_different_purpose_no_finding(self):
        result = run(payments=[payment(), payment(payment_id="P2", purpose="Different")])
        self.assertNotIn(FindingType.SUSPECTED_DUPLICATE_PAYMENT, {f.type for f in result.findings})

    def test_inconsistent_supplier_name_rejected(self):
        with self.assertRaisesRegex(DomainError, "Conflicting supplier name"):
            run(invoices=[invoice(), invoice(invoice_id="I2", supplier_name="Other")])

    def test_inconsistent_contract_supplier_rejected(self):
        with self.assertRaisesRegex(DomainError, "Conflicting invoice contract supplier"):
            run(invoices=[invoice(), invoice(invoice_id="I2", supplier_id="S2")])

    def test_conflicting_contract_rules_rejected(self):
        with self.assertRaisesRegex(DomainError, "Conflicting duplicate contract_id"):
            run(contracts=[contract(), contract(calendar_days=5)])

    def test_maximum_amount_and_penny_difference(self):
        row = run(invoices=[invoice(amount=D("999999999999.99"))],
                  payments=[payment(amount=D("999999999999.98"))]).invoices[0]
        self.assertEqual(row.outstanding_amount, D("0.01"))

    def test_unsupported_rule_version(self):
        with self.assertRaises(DomainError):
            reconcile(Snapshot((), (), ()), BASE, True, "future")

    def test_json_unknown_and_money(self):
        row = to_jsonable(run(contracts=[contract(term_status=TermStatus.PROPOSED)]).invoices[0])
        self.assertIsNone(row["overdue_amount"])
        self.assertEqual(row["paid_amount"], "40.00")


class IndependentIntegerOracleTests(unittest.TestCase):
    def test_seeded_independent_integer_oracle(self):
        # Derive expected totals using integer kopecks with independently generated
        # valid mappings. No golden results, no imports from implementation helpers.
        rng = random.Random(271828)
        for trial in range(100):
            invoices = []
            payments = []
            expected = {"confirmed": 0, "paid": 0, "excess": 0, "outstanding": 0,
                        "overdue": 0, "today": 0, "not_due": 0, "unallocated": 0}
            cutoff = BASE + timedelta(days=15)
            for index in range(rng.randint(1, 20)):
                iid = f"I-{index}"
                approval = rng.randint(0, 10)  # due in 10..20
                amount = rng.randint(1, 50000)
                paid = 0
                expected["confirmed"] += amount
                invoices.append(invoice(invoice_id=iid, invoice_date=BASE,
                                        approved_on=BASE+timedelta(days=approval),
                                        amount=D(amount)/100))
                for j in range(rng.randint(0, 4)):
                    count = rng.randint(1, 50000)
                    wrong_supplier = rng.randrange(4) == 0
                    future = rng.randrange(5) == 0
                    before = approval > 0 and rng.randrange(4) == 0
                    day = 16 if future else approval-1 if before else approval
                    payments.append(payment(payment_id=f"P-{index}-{j}", invoice_id=iid,
                                            supplier_id="WRONG" if wrong_supplier else "S",
                                            payment_date=BASE+timedelta(days=day),
                                            amount=D(count)/100))
                    if not future:
                        if wrong_supplier or before:
                            expected["unallocated"] += count
                        else:
                            paid += count
                expected["paid"] += paid
                outstanding = amount - min(amount, paid)
                expected["outstanding"] += outstanding
                expected["excess"] += paid - min(amount, paid)
                bucket = "overdue" if approval+10 < 15 else "today" if approval+10 == 15 else "not_due"
                expected[bucket] += outstanding
            rng.shuffle(invoices)
            rng.shuffle(payments)
            actual = run(invoices, payments, cutoff=cutoff).summary
            observed = {
                "confirmed": actual.total_confirmed_invoices, "paid": actual.total_linked_paid,
                "excess": actual.total_excess, "outstanding": actual.total_outstanding,
                "overdue": actual.total_overdue, "today": actual.total_due_today,
                "not_due": actual.total_not_due, "unallocated": actual.total_unallocated,
            }
            with self.subTest(trial=trial):
                self.assertEqual(observed, {k: D(v)/100 for k,v in expected.items()})
