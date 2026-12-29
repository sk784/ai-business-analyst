import type {
  Answer,
  BudgetStatus,
  Config,
  Confirmation,
  Contract,
  Evidence,
  EvidenceMeta,
  Metrics,
  Report,
  ReportRef,
  Revision,
  SearchResult,
} from "./types";
export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public details: unknown[] = [],
  ) {
    super(message);
    this.name = "ApiError";
  }
}
const base = "/api/v1";
const part = encodeURIComponent;
export async function request<T>(
  path: string,
  init: RequestInit = {},
  signal?: AbortSignal,
): Promise<T> {
  const headers = new Headers(init.headers);
  if (typeof init.body === "string")
    headers.set("Content-Type", "application/json");
  const response = await fetch(base + path, {
    ...init,
    headers,
    signal: signal ?? AbortSignal.timeout(60_000),
    cache: "no-store",
  });
  let body: unknown;
  try {
    body = await response.json();
  } catch {
    throw new ApiError(
      response.status,
      "INVALID_RESPONSE",
      "Сервер вернул некорректный ответ. Проверьте FastAPI.",
    );
  }
  if (!response.ok) {
    const error = (
      body as {
        error?: { code?: string; message?: string; details?: unknown[] };
      }
    )?.error;
    throw new ApiError(
      response.status,
      error?.code ?? "HTTP_ERROR",
      error?.message ?? "Запрос не выполнен",
      error?.details ?? [],
    );
  }
  return body as T;
}
const post = <T>(path: string, body: unknown) =>
  request<T>(path, { method: "POST", body: JSON.stringify(body) });
export const revPath = (id: string) => "/revisions/" + part(id);
export const repPath = (id: string) => "/reports/" + part(id);
export const download = (rev: string, doc: string) =>
  base + revPath(rev) + "/documents/" + part(doc) + "/download";
export const api = {
  config: () => request<Config>("/config"),
  createDataset: (name: string) =>
    post<{ id: string; name: string }>("/datasets", { name }),
  upload: (id: string, form: FormData) =>
    request<Revision>("/datasets/" + part(id) + "/revisions", {
      method: "POST",
      body: form,
    }),
  revision: (id: string) => request<Revision>(revPath(id)),
  contracts: (id: string) =>
    request<{ version: number; state: string; items: Contract[] }>(
      revPath(id) + "/contracts",
    ),
  documentEvidence: (rev: string, doc: string) =>
    request<{ items: EvidenceMeta[] }>(
      revPath(rev) + "/documents/" + part(doc) + "/evidence",
    ),
  evidence: (rev: string, id: string, signal?: AbortSignal) =>
    request<Evidence>(revPath(rev) + "/evidence/" + part(id), {}, signal),
  confirm: (rev: string, id: string, body: Confirmation) =>
    request<Revision>(
      revPath(rev) + "/contracts/" + part(id) + "/confirmation",
      { method: "PUT", body: JSON.stringify(body) },
    ),
  seal: (rev: string, version: number) =>
    post<Revision>(revPath(rev) + "/seal", { expected_version: version }),
  report: (rev: string, as_of: string, completeness_declared: boolean) =>
    post<Report>(revPath(rev) + "/reports", { as_of, completeness_declared }),
  reports: (rev: string) =>
    request<{ items: ReportRef[] }>(revPath(rev) + "/reports"),
  getReport: (id: string) => request<Report>(repPath(id)),
  ask: (id: string, question: string, key: string) =>
    request<Answer>(repPath(id) + "/assistant/ask", {
      method: "POST",
      body: JSON.stringify({ question }),
      headers: { "Idempotency-Key": key },
    }, AbortSignal.timeout(380_000)),
  search: (id: string, query: string, mode: "lexical" | "semantic" | "hybrid" = "lexical") =>
    request<SearchResult>(revPath(id) + "/retrieval/search", {
      method: "POST", body: JSON.stringify({ query, mode, k: 5 }),
    }, AbortSignal.timeout(mode === "lexical" ? 60_000 : 150_000)),
  indexDocument: (id: string, doc: string) =>
    request<{new_chunks: number; cached_chunks: number; dimensions: number}>(revPath(id) + "/retrieval/index/" + part(doc), { method: "POST" }, AbortSignal.timeout(320_000)),
  metrics: () => request<Metrics>("/metrics"),
  budget: () => request<BudgetStatus>("/ai/budget"),
};
