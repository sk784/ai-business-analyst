import type { Invoice, Money } from "./types";
export function money(value: Money | undefined): string {
  if (value == null) return "Неизвестно";
  const match = /^(-?)(\d+)\.(\d{2})$/.exec(value);
  if (!match) return "Некорректная сумма";
  return (
    match[1] +
    match[2]!.replace(/\B(?=(\d{3})+(?!\d))/g, "\u00a0") +
    "," +
    match[3] +
    "\u00a0₽"
  );
}
export function dateLabel(value: string | null | undefined): string {
  if (!value) return "Неизвестно";
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  return match ? match[3] + "." + match[2] + "." + match[1] : value;
}
export function today(): string {
  const d = new Date();
  return (
    String(d.getFullYear()) +
    "-" +
    String(d.getMonth() + 1).padStart(2, "0") +
    "-" +
    String(d.getDate()).padStart(2, "0")
  );
}
export const labels: Record<string, string> = {
  VERIFIED: "Подтверждён",
  UNKNOWN: "Неизвестно",
  CONFLICT: "Конфликт",
  NEEDS_REVIEW: "Требует проверки",
  CALENDAR_DAYS_AFTER_APPROVAL: "Календарные дни от подтверждения",
  FIXED_DATE: "Фиксированная дата",
  UNSUPPORTED: "Неподдерживаемое условие",
  PROPOSED: "Предложено",
  IN_SCOPE: "В расчёте",
  EXCLUDED_FUTURE: "После даты отчёта",
  EXCLUDED_UNCONFIRMED: "Не подтверждён счёт",
  NO_OUTSTANDING: "Нет остатка",
  OVERDUE: "Просрочен",
  DUE_TODAY: "Срок сегодня",
  NOT_DUE: "Срок не наступил",
  UNKNOWN_DUE: "Срок неизвестен",
  PAID: "Оплачен",
  PARTIALLY_PAID: "Частично оплачен",
  UNPAID: "Не оплачен",
  OVERPAID: "Переплата",
  EXCESS_PAYMENT: "Переплата",
  SUSPECTED_DUPLICATE_PAYMENT: "Возможный дубль оплаты",
  OVERDUE_BALANCE: "Просроченный остаток",
  UNMATCHED_PAYMENT: "Несопоставленный платёж",
  UNKNOWN_PAYMENT_TERMS: "Неизвестные условия оплаты",
  UNCONFIRMED_OBLIGATION: "Неподтверждённое обязательство",
  UNALLOCATED_PAYMENT: "Несопоставленный платёж",
  DUPLICATE_PAYMENT_ROW: "Повтор строки платежа",
  UNCONFIRMED_INVOICE: "Неподтверждённый счёт",
  OVERDUE_INVOICE: "Просроченный счёт",
  UNKNOWN_DUE_DATE: "Неизвестный срок оплаты",
  ONLY_SUPPLIED_DATA: "Только предоставленные данные",
  UNALLOCATED_MAY_AFFECT_BALANCES:
    "Несопоставленные платежи могут влиять на остаток",
  SOME_PAYMENT_TERMS_UNKNOWN: "Некоторые условия оплаты неизвестны",
  ANSWERED: "Ответ получен",
  PARTIAL: "Частичный ответ",
  INSUFFICIENT_DATA: "Недостаточно данных",
  ERROR: "Ошибка",
  INVOICES: "Реестр счетов",
  PAYMENTS: "Реестр платежей",
  CONTRACT: "Договор",
  PARSED: "Разобран",
  NO_MATCH: "Совпадений нет",
  FOUND: "Найдено",
};
export const label = (value: string | null | undefined) =>
  value == null ? "Неизвестно" : (labels[value] ?? value);
export type InvoiceFilter = "all" | "overdue" | "review";
export function filterInvoices(
  rows: Invoice[],
  filter: InvoiceFilter,
  q: string,
): Invoice[] {
  const text = q.trim().toLowerCase();
  return rows.filter(
    (i) =>
      (filter === "all" ||
        (filter === "overdue" && i.due_status === "OVERDUE") ||
        (filter === "review" && i.requires_review)) &&
      (!text ||
        [i.invoice_id, i.contract_id, i.supplier_id].some((value) =>
          value?.toLowerCase().includes(text),
        )),
  );
}
