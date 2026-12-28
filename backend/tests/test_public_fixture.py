"""Golden comparisons: all fields in stage 04 expected_audit, not only aggregate values."""
from dataclasses import replace
from datetime import date
from decimal import Decimal
import json
import unittest

from app.domain.models import Classification, FindingType
from app.domain.reconcile import reconcile
from app.domain.serialize import to_jsonable
from tests.fixture_loader import PUBLIC, load_snapshot


class PublicFixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snapshot = load_snapshot()
        cls.cutoff = date(2026, 12, 28)
        cls.result = reconcile(cls.snapshot, cls.cutoff, True)
        cls.expected = json.loads((PUBLIC / "golden/expected_audit.json").read_text())

    def test_all_summary_fields(self):
        self.assertEqual(to_jsonable(self.result.summary), self.expected["summary"])
        self.assertEqual(self.result.as_of.isoformat(), self.expected["as_of"])

    def test_all_invoice_fields_in_gold(self):
        actual = {i.invoice_id: to_jsonable(i) for i in self.result.invoices}
        self.assertEqual(set(actual), {i["invoice_id"] for i in self.expected["invoices"]})
        for expected in self.expected["invoices"]:
            with self.subTest(invoice=expected["invoice_id"]):
                row = dict(actual[expected["invoice_id"]])
                row["excess_amount"] = row["overpaid_amount"]
                if row["scope_status"] != "IN_SCOPE":
                    row["payment_status"] = row["scope_status"]
                self.assertEqual({k: row[k] for k in expected}, expected)

    def test_all_finding_subjects_amounts_and_evidence(self):
        actual = {(f.type.value, f.subjects): to_jsonable(f) for f in self.result.findings}
        expected = {(f["type"], tuple(f["subjects"])): f for f in self.expected["findings"]}
        self.assertEqual(set(actual), set(expected))
        for key, f in expected.items():
            with self.subTest(finding=key):
                self.assertEqual(actual[key]["amount"], f["amount"])
                self.assertEqual(set(actual[key]["evidence_ids"]), set(f["evidence_ids"]))

    def test_all_payment_classifications_and_reasons(self):
        known_links = {
            "P-001": "I-001", "P-002": "I-001", "P-003": "I-002", "P-004": "I-004",
            "P-005": "I-004", "P-006": "I-005", "P-007": "I-005",
        }
        by_id = {r.payment_id: r for r in self.result.payments}
        self.assertEqual(set(by_id), set(known_links) | {"P-008", "P-009", "P-010"})
        for pid, iid in known_links.items():
            self.assertEqual(by_id[pid].classification, Classification.LINKED)
            self.assertEqual(by_id[pid].linked_invoice_id, iid)
            self.assertIsNone(by_id[pid].reason_code)
        for pid, reason in {
            "P-008": "MISSING_INVOICE_LINK", "P-009": "INVOICE_NOT_CONFIRMED_AT_CUTOFF",
        }.items():
            self.assertEqual(by_id[pid].classification, Classification.UNALLOCATED)
            self.assertEqual(by_id[pid].reason_code, reason)
        self.assertEqual(by_id["P-010"].classification, Classification.OUT_OF_SCOPE)
        self.assertEqual(by_id["P-010"].reason_code, "AFTER_CUTOFF")

    def test_permutation_equal_entire_result(self):
        reversed_input = replace(
            self.snapshot, invoices=tuple(reversed(self.snapshot.invoices)),
            payments=tuple(reversed(self.snapshot.payments)),
            contracts=tuple(reversed(self.snapshot.contracts)),
        )
        self.assertEqual(reconcile(reversed_input, self.cutoff, True), self.result)

    def test_incomplete_report_remains_preliminary(self):
        incomplete = reconcile(self.snapshot, self.cutoff, False)
        self.assertTrue(incomplete.preliminary)
        self.assertIn("COMPLETENESS_NOT_DECLARED", incomplete.limitations)
        self.assertEqual(incomplete.summary, self.result.summary)

    def test_later_cutoff(self):
        result = reconcile(self.snapshot, date(2027, 1, 2), True)
        inv = next(i for i in result.invoices if i.invoice_id == "I-008")
        self.assertEqual(inv.paid_amount, Decimal("30000.00"))
        self.assertEqual(inv.overdue_amount, Decimal("10000.00"))
        self.assertEqual(inv.days_overdue, 5)
        self.assertEqual(result.summary.total_outstanding, Decimal("215000.00"))
        self.assertEqual(result.summary.total_overdue, Decimal("130000.00"))
        self.assertEqual(result.summary.total_due_today, Decimal("0.00"))

    def test_duplicate_group_is_not_financial_loss(self):
        group = [f for f in self.result.findings if f.type == FindingType.SUSPECTED_DUPLICATE_PAYMENT]
        self.assertEqual(len(group), 1)
        self.assertEqual(group[0].subjects, ("P-006", "P-007"))
        self.assertIsNone(group[0].amount)
        self.assertEqual(self.result.summary.total_excess, Decimal("35000.00"))
