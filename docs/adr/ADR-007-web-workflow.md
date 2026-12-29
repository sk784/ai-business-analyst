# ADR-007: React workflow over one authoritative FastAPI

Date: 2026-12-29 | Accepted for local MVP.

**Context:** Make deterministic audit and source-linked assistant demonstrable
as a product, without a separate database, cloud frontend, paid AI or framework
for global state.

**Decision:** React + strict TypeScript + Vite. Six functional views: upload,
contract review, financial report, assistant, document search, system metrics.
Local component state and one App-level selected revision/report; no Redux
or client-side financial calculations. Plain source excerpts rendered as text,
not HTML. Amount strings formatted without casting to Number. Explicit
unknown/null states, immutable seal, backend optimistic versioning. Reject
assistant/search/evidence results with unexpected scope. UI disables concurrent
mutating requests and exposes backend error codes. Browser history is memory
only; resume via explicit revision UUID. Prebuilt frontend served by FastAPI
at root and /assets when present; development same-origin Vite proxy.

**Alternatives:** Server-rendered templates reduce JS but do not exercise React
and TypeScript; separate remote frontend/CORS increases exposure and deployment
complexity; large data-grid/design frameworks and client state libraries are
unnecessary for this bounded use case.

**Consequences:** No Node server needed for prebuilt single-process demo. Source
repo contains lockfile, app code and tests; dist is a generated archive extra.
Production auth, tenancy, route history and durable chat remain outside MVP.
Request JSON is statically typed, not fully decoded at runtime. No OCR or live
model is implied. Only synthetic examples; do not expose backend beyond loopback.

**Verification:** Clean npm ci, TypeScript + production Vite build, frontend
unit/DOM tests, actual HTTP asset/proxy audit and genuine browser E2E. See
stage 11 verification log. Real Mac or CI runs still outstanding.
