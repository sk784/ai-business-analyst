import { describe, it, expect } from "vitest";
import { dateLabel, filterInvoices, money } from "../src/format";
import type { Invoice } from "../src/types";
const row = (id: string, due: string, review: boolean): Invoice => ({
  invoice_id: id,
  contract_id: "C-001",
  supplier_id: "S-001",
  invoice_amount: "100.00",
  paid_amount: "0.00",
  outstanding_amount: "100.00",
  overpaid_amount: "0.00",
  overdue_amount: null,
  due_on: null,
  days_overdue: null,
  payment_status: "UNPAID",
  due_status: due,
  scope_status: "IN_SCOPE",
  requires_review: review,
  evidence_ids: [],
});
describe("financial presentation", () => {
  it("preserves exact decimal strings and grouping", () =>
    expect(money("12345678901234567890.07")).toBe(
      "12\u00a0345\u00a0678\u00a0901\u00a0234\u00a0567\u00a0890,07\u00a0₽",
    ));
  it("distinguishes zero from unknown", () => {
    expect(money(null)).toBe("Неизвестно");
    expect(money("0.00")).toBe("0,00\u00a0₽");
  });
  it("never coerces malformed values", () =>
    expect(money("NaN")).toBe("Некорректная сумма"));
  it("formats signed amount without losing precision", () =>
    expect(money("-1000.01")).toBe("-1\u00a0000,01\u00a0₽"));
  it("uses a calendar label without timezone shift", () => {
    expect(dateLabel("2026-12-28")).toBe("28.12.2026");
    expect(dateLabel(null)).toBe("Неизвестно");
  });
  it("filters on authoritative statuses, not client money calculation", () => {
    const rows = [
      row("I-001", "OVERDUE", false),
      row("I-002", "UNKNOWN", true),
      row("I-003", "NO_OUTSTANDING", false),
    ];
    expect(
      filterInvoices(rows, "overdue", "").map((r) => r.invoice_id),
    ).toEqual(["I-001"]);
    expect(
      filterInvoices(rows, "review", "s-001").map((r) => r.invoice_id),
    ).toEqual(["I-002"]);
    expect(filterInvoices(rows, "all", "not-found")).toEqual([]);
  });
});
