import { afterEach, describe, it, expect, vi } from "vitest";
import { api, request } from "../src/api";
const fetchMock = vi.fn();
afterEach(() => {
  vi.unstubAllGlobals();
  fetchMock.mockReset();
});
function stub(body: unknown, status = 200) {
  fetchMock.mockResolvedValue(
    new Response(JSON.stringify(body), {
      status,
      headers: { "Content-Type": "application/json" },
    }),
  );
  vi.stubGlobal("fetch", fetchMock);
}
describe("API transport", () => {
  it("sends same-origin relative URLs, scoped and encoded", async () => {
    stub({ id: "x" });
    await api.evidence("revision", "a/b");
    expect(fetchMock.mock.calls[0]?.[0]).toBe(
      "/api/v1/revisions/revision/evidence/a%2Fb",
    );
  });
  it("does not set a multipart content type manually", async () => {
    stub({});
    const form = new FormData();
    form.append("x", "y");
    await api.upload("d", form);
    const init = fetchMock.mock.calls[0]?.[1];
    expect(init.body).toBe(form);
    expect(init.headers.has("Content-Type")).toBe(false);
  });
  it("sends strict confirmation payload and version", async () => {
    stub({});
    await api.confirm("r", "C-001", {
      expected_version: 3,
      identity_status: "UNKNOWN",
      term_type: "UNKNOWN",
      source_doc_id: null,
      evidence_id: null,
      quote: null,
      calendar_days: null,
      fixed_due_date: null,
    });
    const init = fetchMock.mock.calls[0]?.[1];
    expect(init.method).toBe("PUT");
    expect(JSON.parse(init.body).expected_version).toBe(3);
    expect(init.headers.get("Content-Type")).toBe("application/json");
  });
  it("passes structured backend errors without inventing data", async () => {
    stub(
      { error: { code: "CONFLICT", message: "Ревизия изменена", details: [] } },
      409,
    );
    await expect(api.revision("x")).rejects.toMatchObject({
      status: 409,
      code: "CONFLICT",
      message: "Ревизия изменена",
    });
  });
  it("labels a non-JSON response as an error", async () => {
    fetchMock.mockResolvedValue(new Response("<html>", { status: 502 }));
    vi.stubGlobal("fetch", fetchMock);
    await expect(request("/config")).rejects.toMatchObject({
      code: "INVALID_RESPONSE",
    });
  });
  it("passes the user request idempotency key and report scope", async () => {
    stub({});
    await api.ask("rep", "Сводка", "key-1");
    const [url, init] = fetchMock.mock.calls[0]!;
    expect(url).toBe("/api/v1/reports/rep/assistant/ask");
    expect(init.headers.get("Idempotency-Key")).toBe("key-1");
    expect(JSON.parse(init.body)).toEqual({ question: "Сводка" });
  });
});
