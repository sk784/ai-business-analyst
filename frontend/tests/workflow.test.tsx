// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "../src/App";
import { DocumentsView } from "../src/Documents";
import { api, ApiError } from "../src/api";
import type {
  Contract,
  DocumentMeta,
  Evidence,
  Invoice,
  Report,
  Revision,
  Summary,
} from "../src/types";
vi.mock("../src/api", async (importOriginal) => {
  const original = await importOriginal<typeof import("../src/api")>();
  return {
    ...original,
    api: Object.fromEntries(
      Object.keys(original.api).map((key) => [key, vi.fn()]),
    ),
  };
});
vi.mock("../src/demo", () => ({
  demoFiles: async () => ({
    invoices: new File(["a"], "invoices.xlsx"),
    payments: new File(["b"], "payments.xlsx"),
    contracts: [new File(["c"], "C-001.pdf")],
  }),
}));
const doc: DocumentMeta = {
  id: "doc-1",
  role: "CONTRACT",
  name: "C-001.pdf",
  sha256: "abc",
  mime: "application/pdf",
  byte_size: 3,
  parse_state: "PARSED",
  contract_hint: "C-001",
};
const base: Revision = {
  id: "rev-1",
  dataset_id: "d-1",
  revision_number: 1,
  version: 1,
  state: "DRAFT",
  input_hash: "x",
  warnings: [],
  documents: [doc],
  counts: {
    invoice_rows: 2,
    invoice_unique: 2,
    payment_rows: 1,
    payment_unique: 1,
    contracts: 1,
    confirmed_identities: 0,
    evidence: 1,
  },
};
const blank: Contract = {
  contract_id: "C-001",
  supplier_id: "S-001",
  identity_status: "UNKNOWN",
  term_type: "UNKNOWN",
  term_status: "NEEDS_REVIEW",
  calendar_days: null,
  fixed_due_date: null,
  evidence_ids: [],
  quote: null,
  source_doc_id: null,
  candidate_document_ids: [doc.id],
};
const text = "Оплата 10 календарных дней.";
const ev: Evidence = {
  id: "ev-1",
  revision_id: base.id,
  document: doc,
  kind: "PDF",
  page: 1,
  sheet: null,
  row: null,
  record: null,
  text,
  values: {},
};
const summary: Summary = {
  total_registered_invoices: "300.00",
  total_confirmed_invoices: "300.00",
  total_linked_paid: "100.00",
  total_settled_within_invoice: "100.00",
  total_excess: "0.00",
  total_outstanding: "200.00",
  total_overdue: "100.00",
  total_due_today: "0.00",
  total_not_due: "0.00",
  total_unknown_due: "100.00",
  total_unallocated: "0.00",
  total_in_scope_unique_bank_paid: "100.00",
  total_payments_after_cutoff: "0.00",
  total_unconfirmed_invoices: "0.00",
  invoice_count_in_scope: 2,
  approved_count_in_scope: 2,
  payment_raw_rows: 1,
  payment_unique_count: 1,
  payment_count_in_scope: 1,
  linked_payment_count: 1,
  unmatched_payment_count: 0,
  ignored_duplicate_row_count: 0,
  finding_count: 1,
};
const invoice: Invoice = {
  invoice_id: "I-001",
  contract_id: "C-001",
  supplier_id: "S-001",
  invoice_amount: "200.00",
  paid_amount: "100.00",
  outstanding_amount: "100.00",
  overpaid_amount: "0.00",
  overdue_amount: "100.00",
  due_on: "2026-12-20",
  days_overdue: 8,
  payment_status: "PARTIALLY_PAID",
  due_status: "OVERDUE",
  scope_status: "IN_SCOPE",
  requires_review: false,
  evidence_ids: ["ev-1"],
};
const report: Report = {
  id: "rep-1",
  revision_id: base.id,
  as_of: "2026-12-28",
  completeness_declared: true,
  rule_version: "v1.0",
  state: "READY",
  result: {
    summary,
    invoices: [
      invoice,
      {
        ...invoice,
        invoice_id: "I-002",
        due_on: null,
        due_status: "UNKNOWN",
        overdue_amount: null,
        requires_review: true,
      },
    ],
    findings: [
      {
        type: "OVERDUE_BALANCE",
        subjects: ["I-001"],
        amount: "100.00",
        reason_code: "OVERDUE",
        rule_id: "R1",
        evidence_ids: ["ev-1"],
      },
    ],
    limitations: ["ONLY_SUPPLIED_DATA"],
    preliminary: false,
    currency: "RUB",
  },
};
let current: Revision;
let contract: Contract;
const mock = vi.mocked(api);
const click = (name: string) =>
  fireEvent.click(screen.getByRole("button", { name }));
const nav = (name: string) =>
  fireEvent.click(
    within(screen.getByRole("navigation")).getByRole("button", { name }),
  );
const change = (name: string, value: string) =>
  fireEvent.change(screen.getByLabelText(name, { exact: true }), {
    target: { value },
  });
beforeEach(() => {
  vi.resetAllMocks();
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  current = structuredClone(base);
  contract = { ...blank };
  mock.config.mockResolvedValue({
    version: "0.10.0",
    storage: "memory_volatile",
    assistant_mode: "offline_rules",
    assistant_engine: "reference",
    live_llm_available: false,
    semantic_search_available: false,
  });
  mock.createDataset.mockResolvedValue({ id: "d-1", name: "Учебная сверка" });
  mock.upload.mockResolvedValue(current);
  mock.revision.mockImplementation(async () => current);
  mock.contracts.mockImplementation(async () => ({
    version: current.version,
    state: current.state,
    items: [contract],
  }));
  mock.documentEvidence.mockResolvedValue({ items: [ev] });
  mock.evidence.mockResolvedValue(ev);
  mock.confirm.mockImplementation(async (_rev, _id, body) => {
    if (body.quote !== text)
      throw new ApiError(422, "EVIDENCE_INVALID", "Неверная цитата");
    current = {
      ...current,
      version: 2,
      counts: { ...current.counts, confirmed_identities: 1 },
    };
    contract = {
      ...contract,
      identity_status: "VERIFIED",
      term_type: "CALENDAR_DAYS_AFTER_APPROVAL",
      term_status: "VERIFIED",
      calendar_days: 10,
      quote: text,
      evidence_ids: [ev.id],
      source_doc_id: doc.id,
    };
    return current;
  });
  mock.seal.mockImplementation(async () => {
    current = { ...current, state: "SEALED", version: 3 };
    return current;
  });
  mock.report.mockResolvedValue(report);
  mock.ask.mockResolvedValue({
    assistant_run_id: "run-1",
    report_id: report.id,
    revision_id: base.id,
    as_of: report.as_of,
    answer_status: "ANSWERED",
    reason_code: "OK",
    rendered_answer: "Остаток 100.00",
    planner_mode: "offline_rules",
    engine: "reference",
    limitations: [],
    blocks: [
      {
        block_id: "b",
        template: "invoice",
        data: {},
        evidence_ids: [ev.id],
        incomplete: false,
        evidence_truncated: false,
      },
    ],
    tool_trace: [],
    metrics: {
      duration_ms: 4,
      tool_calls: 1,
      model_requests: 0,
      estimated_cost_usd: "0.00",
    },
  });
  // jsdom may not implement native dialog modal interaction. Only DOM rendering is tested.
  if (!HTMLDialogElement.prototype.showModal)
    HTMLDialogElement.prototype.showModal = function () {
      this.setAttribute("open", "");
    };
});
afterEach(cleanup);
describe("Assistant mode in the global header", () => {
  it.each([
    ["offline_rules", "Offline · без LLM"],
    ["local_llamacpp", "Локальная Qwen · без API-расходов"],
    ["budgeted_simulation", "Симуляция · без LLM"],
    ["unknown", "Режим не определён"],
  ])("reflects backend mode %s", async (mode, expected) => {
    mock.config.mockResolvedValue({
      version: "0.10.0",
      storage: "memory_volatile",
      assistant_mode: mode,
      assistant_engine: "langgraph",
      live_llm_available: false,
      semantic_search_available: false,
    });
    render(<App />);
    const header = document.querySelector(".topbar") as HTMLElement;
    await within(header).findByText(expected);
    if (mode !== "offline_rules")
      expect(within(header).queryByText("Offline · без LLM")).toBeNull();
  });
  it("does not assert offline mode while config is unavailable", async () => {
    mock.config.mockRejectedValue(new Error("unavailable"));
    render(<App />);
    const header = document.querySelector(".topbar") as HTMLElement;
    await within(header).findByText("Backend недоступен");
    expect(within(header).queryByText("Offline · без LLM")).toBeNull();
  });
});
describe("React workflow (simulated API)", () => {
  it("guards report creation, imports, rejects a fabricated quote, confirms, seals, renders exact report, filters, opens source, and preserves chat while navigating", async () => {
    render(<App />);
    await screen.findByText("Backend подключён");
    nav("Финансовый отчёт");
    expect(screen.getByText("Сначала закройте ревизию")).toBeTruthy();
    nav("Загрузка");
    click("Попробовать учебный набор ↗");
    await screen.findByText(/invoices.xlsx ·/);
    click("Загрузить и проверить →");
    await screen.findByText("0 / 1");
    expect(mock.upload).toHaveBeenCalledTimes(1);
    const upload = mock.upload.mock.calls[0]![1];
    expect(upload.getAll("contracts")).toHaveLength(1);
    change("PDF договора", "doc-1");
    await screen.findByLabelText("Страница источника");
    change("Страница источника", "ev-1");
    await screen.findByText(text);
    change("Идентичность договора", "VERIFIED");
    change("Точная цитата", "Вымышлено");
    change("Тип условия", "CALENDAR_DAYS_AFTER_APPROVAL");
    change("Календарные дни", "10");
    click("Сохранить подтверждение");
    await screen.findByText("Код: EVIDENCE_INVALID");
    expect(document.activeElement).toBe(screen.getByRole("alert"));
    change("Точная цитата", text);
    click("Сохранить подтверждение");
    await screen.findByText("1 / 1");
    expect(mock.confirm.mock.calls[1]![2]).toMatchObject({
      expected_version: 1,
      quote: text,
      calendar_days: 10,
      evidence_id: ev.id,
      source_doc_id: doc.id,
    });
    expect(
      (
        screen.getByRole("button", {
          name: "Закрыть ревизию →",
        }) as HTMLButtonElement
      ).disabled,
    ).toBe(true);
    fireEvent.click(screen.getByLabelText(/Я проверил условия/));
    click("Закрыть ревизию →");
    await screen.findByRole("heading", { name: "Параметры отчёта" });
    expect(mock.seal).toHaveBeenCalledWith(base.id, 2);
    expect(
      (screen.getByLabelText("Дата отчёта") as HTMLInputElement).value,
    ).toBe("2026-12-28");
    fireEvent.click(
      screen.getByLabelText("Подтверждаю полноту предоставленных данных"),
    );
    click("Рассчитать отчёт");
    await screen.findByText("Финансовая сводка");
    expect(mock.report).toHaveBeenCalledWith(base.id, "2026-12-28", true);
    expect(
      within(
        screen.getByText("Остаток обязательств").closest(".kpi") as HTMLElement,
      ).getByText("200,00 ₽"),
    ).toBeTruthy();
    click("Просроченные");
    expect(screen.getAllByRole("row")).toHaveLength(2);
    expect(screen.queryByText("I-002")).toBeNull();
    fireEvent.click(
      screen.getAllByRole("button", { name: "Источник 1 ↗" })[0]!,
    );
    await screen.findByText("Скачать оригинал ↓");
    expect(mock.evidence).toHaveBeenCalledWith(
      base.id,
      ev.id,
      expect.any(AbortSignal),
    );
    click("Закрыть источник");
    click("Все");
    change("Поиск счета", "I-002");
    expect(screen.getAllByRole("row")).toHaveLength(2);
    expect(screen.getAllByText("Неизвестно").length).toBeGreaterThan(0);
    nav("Ассистент");
    change("Ваш вопрос", "Остаток I-001?");
    click("Отправить →");
    await screen.findByText("Остаток 100.00");
    expect(mock.ask.mock.calls[0]?.slice(0, 2)).toEqual([
      report.id,
      "Остаток I-001?",
    ]);
    nav("Финансовый отчёт");
    nav("Ассистент");
    expect(screen.getByText("Остаток 100.00")).toBeTruthy();
  }, 15000);
  it("rejects an assistant response from a different report without displaying it", async () => {
    current = { ...base, state: "SEALED", version: 3 };
    mock.reports.mockResolvedValue({ items: [{ ...report, summary }] });
    mock.getReport.mockResolvedValue(report);
    const prior = await mock.ask("rep-1", "test", "key");
    mock.ask.mockResolvedValue({
      ...prior,
      report_id: "foreign",
      rendered_answer: "Запрещённые данные",
    });
    render(<App />);
    change("UUID ревизии", base.id);
    click("Открыть");
    await screen.findByText("Финансовая сводка");
    nav("Ассистент");
    change("Ваш вопрос", "Сводка");
    click("Отправить →");
    await screen.findByText("Ответ относится к другому отчёту");
    expect(screen.queryByText("Запрещённые данные")).toBeNull();
  });
});

describe("Local semantic search (simulated HTTP API)", () => {
  it("exposes index and explicit semantic search only when enabled", async () => {
    mock.indexDocument.mockResolvedValue({new_chunks: 2, cached_chunks: 0, dimensions: 1024});
    mock.search.mockResolvedValue({revision_id: base.id, status: "FOUND", reason: null,
      hits: [{chunk_id: "chunk-1", evidence_id: ev.id, file_name: doc.name, page: 2,
        document_binding: "VERIFIED", text: "Условие оплаты", score: 0.8}],
      mode: "semantic", elapsed_ms: 70});
    const run = async <T,>(_msg: string, callback: () => Promise<T>) => callback();
    const open = vi.fn();
    render(<DocumentsView revision={base} run={run} busy={false} open={open} toImport={() => {}} semanticAvailable />);
    click("Индексировать");
    await screen.findByRole("button", {name: /Индекс: 2/});
    expect(mock.indexDocument).toHaveBeenCalledWith(base.id, doc.id);
    change("Режим поиска", "semantic");
    change("Поиск по договорам", "Срок C-001");
    click("Найти");
    await screen.findByText("Условие оплаты");
    expect(mock.search).toHaveBeenCalledWith(base.id, "Срок C-001", "semantic");
    change("Режим поиска", "hybrid");
    click("Найти");
    await screen.findByText("Условие оплаты");
    expect(mock.search).toHaveBeenCalledWith(base.id, "Срок C-001", "hybrid");

    click("Источник 1 ↗");
    expect(open).toHaveBeenCalledWith(ev.id);
  });
});
