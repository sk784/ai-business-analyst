# Stage 11 — React/TypeScript web workflow (0.6.0)
Date 2026-12-29. Local checkpoint, not published.

## Implemented and verified
- React 19.3.1, TypeScript 5.8.3 strict, Vite 6.4.6, npm lockfile generated and
  actual fresh npm ci executed successfully (Node 24.24.0). Production build
  succeeds, synthetic source asset hashes validated; no golden files bundled.
- Six UI views: upload two registers + PDF, manual review, sealed report,
  assistant, source/document search, local system metrics. Real API calls.
  Scope, version and error handling; evidence modal/download, exact decimal
  strings and unknown/null handling, explicit completeness / preliminary,
  client-side filtering, current report questions and trace. Recover via
  explicit revision UUID while backend retains data.
- FastAPI optionally serves built frontend and only generated /assets;
  Vite proxy remains available for development/tests. Delivery includes dist
  (not tracked in source Git), so prebuilt demo needs only backend process.
- 14 frontend tests (6 format, 6 API transport, 2 React DOM simulated API);
  104 backend tests (100 pass, 4 skipped — 3 real PostgreSQL and 1 LangGraph).
  Actual HTTP smoke through built Vite preview / FastAPI, all six input SHA-256
  hashes and all 23 golden summary fields matched, real source links and
  refusal. Synthetic gold read by tests only.
- Actual Chromium 152 E2E: load demo from generated assets, false quote rejected,
  manually confirm 4 terms, seal, preliminary and completeness-declared reports,
  245000.00 outstanding, 120000.00 known overdue, 7 findings, filtering and
  evidence modal, lexical search, assistant/refusal, metrics, mobile overflow
  check, explicit revision resume. Zero browser page errors or external
  requests. Five actual screenshots in docs/screenshots.
- Standard Playwright browser CDN initially returned 403 and system Chromium
  missing; actual Chromium obtained via an isolated npm package
  @sparticuz/chromium 152.0.0 (test environment only, not a product dependency).
  Playwright 1.62.0. CI includes clean dependency install/build/HTTP/browser,
  but GitHub Actions not run.

## Remaining gates
No live LLM/embedding, actual LangGraph/PG/pgvector runtime, durable model
budget, holdout quality eval, public release, auth, tenancy, production
monitoring, or real Mac mini run. UI/assistant state is memory only; open
revision using UUID, no persistent chat or routing. Prototype health/status
labels accurately identify offline rules. Business data must remain synthetic
until authorization/privacy controls exist. No external model spend.
