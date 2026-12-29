export type Money = string | null;
export type Identity = "VERIFIED" | "UNKNOWN" | "CONFLICT";
export type Term =
  | "CALENDAR_DAYS_AFTER_APPROVAL"
  | "FIXED_DATE"
  | "UNKNOWN"
  | "UNSUPPORTED";
export interface DocumentMeta {
  id: string;
  role: "INVOICES" | "PAYMENTS" | "CONTRACT";
  name: string;
  sha256: string;
  mime: string;
  byte_size: number;
  parse_state: string;
  contract_hint: string | null;
}
export interface Revision {
  id: string;
  dataset_id: string;
  revision_number: number;
  version: number;
  state: "DRAFT" | "SEALED";
  input_hash: string;
  warnings: string[];
  documents: DocumentMeta[];
  counts: {
    invoice_rows: number;
    invoice_unique: number;
    payment_rows: number;
    payment_unique: number;
    contracts: number;
    confirmed_identities: number;
    evidence: number;
  };
}
export interface Contract {
  contract_id: string;
  supplier_id: string;
  identity_status: Identity;
  term_type: Term;
  term_status: string;
  calendar_days: number | null;
  fixed_due_date: string | null;
  evidence_ids: string[];
  quote: string | null;
  source_doc_id: string | null;
  candidate_document_ids: string[];
}
export interface EvidenceMeta {
  id: string;
  kind: "PDF" | "TABLE";
  page: number | null;
  sheet: string | null;
  row: number | null;
  record: string | null;
}
export interface Evidence extends EvidenceMeta {
  revision_id: string;
  document: DocumentMeta;
  text: string | null;
  values: Record<string, unknown>;
}
export interface Confirmation {
  expected_version: number;
  identity_status: Identity;
  term_type: Term;
  source_doc_id: string | null;
  evidence_id: string | null;
  quote: string | null;
  calendar_days: number | null;
  fixed_due_date: string | null;
}
export interface Summary {
  total_registered_invoices: string;
  total_confirmed_invoices: string;
  total_linked_paid: string;
  total_settled_within_invoice: string;
  total_excess: string;
  total_outstanding: string;
  total_overdue: string;
  total_due_today: string;
  total_not_due: string;
  total_unknown_due: string;
  total_unallocated: string;
  total_in_scope_unique_bank_paid: string;
  total_payments_after_cutoff: string;
  total_unconfirmed_invoices: string;
  invoice_count_in_scope: number;
  approved_count_in_scope: number;
  payment_raw_rows: number;
  payment_unique_count: number;
  payment_count_in_scope: number;
  linked_payment_count: number;
  unmatched_payment_count: number;
  ignored_duplicate_row_count: number;
  finding_count: number;
}
export interface Invoice {
  invoice_id: string;
  contract_id: string;
  supplier_id: string;
  invoice_amount: Money;
  paid_amount: Money;
  outstanding_amount: Money;
  overpaid_amount: Money;
  overdue_amount: Money;
  due_on: string | null;
  days_overdue: number | null;
  payment_status: string | null;
  due_status: string | null;
  scope_status: string;
  requires_review: boolean;
  evidence_ids: string[];
}
export interface Finding {
  type: string;
  subjects: string[];
  amount: Money;
  evidence_ids: string[];
  reason_code: string;
  rule_id: string;
}
export interface Report {
  id: string;
  revision_id: string;
  as_of: string;
  completeness_declared: boolean;
  rule_version: string;
  state: "READY";
  result: {
    summary: Summary;
    invoices: Invoice[];
    findings: Finding[];
    limitations: string[];
    preliminary: boolean;
    currency: "RUB";
  };
}
export interface ReportRef {
  id: string;
  revision_id: string;
  as_of: string;
  completeness_declared: boolean;
  state: string;
  summary: Summary;
}
export interface Config {
  version: string;
  storage: string;
  assistant_mode: string;
  assistant_engine: string;
  live_llm_available: boolean;
  semantic_search_available: boolean;
}
export interface SearchHit {
  chunk_id: string;
  evidence_id: string;
  file_name: string;
  page: number;
  document_binding: string;
  text: string;
  score: number;
}
export interface SearchResult {
  revision_id: string;
  status: string;
  reason: string | null;
  hits: SearchHit[];
  mode: string;
  elapsed_ms: number;
}
export interface Answer {
  assistant_run_id: string;
  report_id: string;
  revision_id: string;
  as_of: string;
  answer_status: string;
  reason_code: string;
  rendered_answer: string;
  planner_mode: string;
  engine: string;
  limitations: string[];
  blocks: {
    block_id: string;
    template: string;
    data: Record<string, unknown>;
    evidence_ids: string[];
    incomplete: boolean;
    evidence_truncated: boolean;
  }[];
  metrics: {
    duration_ms: number;
    tool_calls: number;
    model_requests: number | null;
    input_tokens?: number | null;
    output_tokens?: number | null;
    estimated_cost_usd: string | null;
    simulation?: { calls: number; input_tokens: number; output_tokens: number; simulated_spent_usd: string; simulated_held_usd: string; usage_complete: boolean };
  };
  tool_trace: {
    name: string;
    status: string;
    reason_code: string | null;
    duration_ms: number;
  }[];
}
export interface MetricsSeries {
  count: number;
  errors: number;
  sample_count: number;
  p50_ms: number | null;
  p95_ms: number | null;
}
export interface Metrics {
  scope: string;
  sample_window: number;
  assistant: MetricsSeries & {
    replays: number;
    busy_rejections: number;
    statuses: Record<string, number>;
  };
  tools: Record<string, MetricsSeries>;
  live_model_enabled: boolean;
}

export interface BudgetStatus {
  mode: "closed" | "simulation";
  live_spend_authorized: boolean;
  actual_spend_usd: string;
  simulated_limit_usd: string;
  simulated_spent_usd: string;
  simulated_held_usd: string;
  simulated_available_usd: string;
  calls: number;
  blocked: boolean;
}
