# Stage 12 — real database and graph integrations (0.7.0)
Date: 2026-12-29. Local Git checkpoint, no remote publication.

## Observed results
- Python 3.12.16, uv 0.13.15; official package index resolved 79 packages.
  uv.lock regenerated, checked and installed with all extras, dev and browser
  groups. Actual imports: asyncpg 0.30.0, Alembic 1.16.1, SQLAlchemy 2.0.41,
  LangGraph 1.0.10, LangSmith 0.18.3, MCP 1.29.0, FastAPI 0.141.1,
  Pydantic 2.13.4, Playwright 1.62.0.
- Actual PostgreSQL 17.12 and pgvector 0.8.0 from signed Debian repository
  snapshot, extracted locally without privileged system installation. Isolated
  disposable database, random password and port, loopback only. Native UNIX
  socket creation blocked by the environment; used TCP with SCRAM instead.
  All Alembic migrations through 0003_retrieval executed. SQL SELECT confirmed
  the extension version and cosine distance 1 for orthogonal vectors.
  Initial three DB tests passed (16.166 s). No production database accessed.
- Final full regression: **109 tests passed, 0 skipped, 0 failures**, 115.391 s.
  All four PostgreSQL integration tests executed: full import/manual review/
  seal/report and fresh repository read, failed import rolls back, concurrent
  duplicate upload returns one revision, real pgvector indexing/cache/reload
  and independent cosine ranking+scores, cross-revision refusal, and new
  actual LangGraph + persisted report through HTTP from a fresh application.
  The combined scenario returns 120000.00, two tool calls, validated source
  IDs, same-process replay and safe trace. Offline planner; 0 model requests.
- Genuine LangGraph tests: reference parity (answer, status, tool list),
  forbidden action before planner, unknown != zero, loss refusal, bounded
  loop, one corrected foreign fact, document injection, timeout, redaction,
  disabled ambient LangSmith tracing. Genuine MCP initialize/list_tools/
  tool calls/structured content/error cases passed in full regression.
- Frontend: 14/14 tests passed, TypeScript check and production Vite build
  pass. Actual HTTP smoke via Vite proxy and direct FastAPI static serving:
  six asset SHA-256 matches, 4 confirmations, false quote refusal, seal,
  2 reports, all 23 golden summary fields, search/source/assistant/refusal
  and metrics passed. Real Chromium E2E was verified at stage 11; stage 12
  did not repeat it (system Chromium wrapper lacks executable). Frontend
  behavior unchanged except config version in test and package version.
- Public development eval re-executed: assistant status 25/25, required
  references 42/42, model requests 0. Report: 245000.00 outstanding,
  120000.00 known overdue, 25000.00 unknown due, 7 findings. Not a total
  damage figure, not live LLM, not holdout. Retrieval dev eval also executed.

## Changes
- uv.lock, locked CI dependency installs and Dockerfile, optional browser
  group, Compose backend graph default (offline planner), version 0.7.0.
- Scope and financial guardrail tests now execute against actual StateGraph
  and PostgreSQL. No network model invocation; LangSmith tracing disabled in
  graph execution. Shared business logic remains unchanged.
- Compose and five Actions jobs parsed/inspected; Docker dependency sync
  dry-run checked. Native DB verified, not Compose PostgreSQL 16/pgvector
  0.8.1, GitHub Actions, ARM64 or actual Mac mini.

## Remaining gates
- Live LLM tool planner and real embeddings remain unavailable by design.
  Test fixture vectors are not model embeddings; lexical retrieval is real.
- Durable authorization, reservation/settlement, retry bounds and spending
  limit before paid provider access. No external model spend in this stage.
- No production authentication/tenant isolation or public cloud deployment;
  process-local traces/idempotency/metrics remain volatile; test synthetic
  data only. PostgreSQL stores documents/revisions/reports/vectors durably,
  but the graph is not using a durable checkpointer.
- Holdout quality evaluation, actual Mac/Docker test, CI execution, public
  GitHub and demo preparation are still required.
