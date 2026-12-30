# AI Business Analyst

[Русская версия](README.md) · **English**
Read-only audit of B2B supplier contracts, invoices and outgoing payments.

**Current checkpoint 0.10.0 — stage 17 (Mac acceptance):** real local Qwen inference, PostgreSQL/pgvector, scoped LangGraph tools and hybrid PDF retrieval tested on Apple Silicon. Offline remains the default; paid APIs remain disabled.

## Overview

AI Business Analyst connects supplier invoices, bank payments and contracts
to explain balances and discrepancies with inspectable sources. The LLM
chooses constrained tools; it does not calculate money. This is a synthetic,
read-only portfolio prototype, **not a production financial or legal service**.

- [Free Mac/Linux demo and resource-conscious setup](docs/mac-quickstart.md)
- [Portfolio walkthrough and GitHub publication checklist](docs/portfolio.md)
- [Architecture](docs/architecture.md) · [ADRs](docs/adr/) · [Interview notes](docs/interview-notes.md)
- [Measured stage 15 quality results](docs/status-stage15.md)
- [Stage 16 validation and release readiness](docs/status-stage16.md)
- [Stage 17 Mac acceptance and measurements](docs/status-stage17-mac.md)

### Measured verification

| Check | Observed result |
|---|---|
| Backend regression (stage 16, native PostgreSQL/pgvector, LangGraph, MCP) | 131/131 |
| Frontend (stage 17) | 21/21, production build passed |
| Public development cases (local Qwen) | 25/25 |
| Separate frozen synthetic validation | 14/14 questions, 11/11 report checks |
| Mac paired local-model eval (stage 17) | 10/10, 14/14 required source references, median 175.43 ms |
| Mac offline browser workflow | User confirmed report matched the synthetic reference |
| Mac local-model browser workflow | I-002 explained with four sources, two tools, one model request; 432.38 ms |
| Mac hybrid retrieval (six public development questions) | Relevant first hit 5/6 semantic, 6/6 hybrid; Recall@1 5/7 → 6/7; Recall@3 7/7 for both |
| Mac hybrid retrieval median | 125.92 ms (semantic 126.83 ms) |
| Mac persistent PostgreSQL/pgvector | Five migrations, vector 0.8.1; existing indexed revision reopened and searched after reported restart |
| GitHub Actions, initial public commit | [All five jobs passed](https://github.com/sk784/ai-business-analyst/actions/runs/52784914872) |
| Paid inference calls | 0 |

Small synthetic evaluations do not establish general accuracy or production performance.
Mac latency was user-reported for the fixed paired scenarios; different machines and
execution settings make this a comparison of environments, not a hardware benchmark.
Mac browser and persistence observations are based on user-reported execution;
the hosted CI result was independently retrieved for the initial public commit.
The Apple Silicon dependency fix and this documentation are subsequent changes.
The prototype is not a public production deployment.

From a Git clone or the delivered ZIP, run:
```bash
./scripts/demo.sh doctor
./scripts/demo.sh setup
./scripts/demo.sh run
```
Open http://127.0.0.1:8000/. This is the free offline demo, no API key or
LLM inference; setup downloads locked dependencies. Run only on loopback.

![Financial report, prior stage 11 browser run on synthetic data](docs/screenshots/03-report.png)

## Quick start: real calculation without database or paid API
Requires Python 3.12. No third-party packages needed for the domain example.

```bash
cd backend
python3.12 -m tests.demo_public
python3.12 -m unittest tests.test_domain tests.test_public_fixture -v
```

The CLI reads public CSV records and **preconfirmed terms from a test fixture** to exercise the actual reconciliation algorithm. It doesn't read the expected-audit JSON or extract contract terms from PDF. It is not the production import API. Golden result JSON is solely a test oracle. See data/public/README.md. The holdout dataset is deliberately absent.

Expected results of the public example as of 2026-12-28 (RUB):
- confirmed 645,000.00; linked paid 435,000.00; excess 35,000.00;
- outstanding 245,000.00, including known overdue 120,000.00;
- unallocated 65,000.00; seven findings.
These are supplied-data classifications, not total losses.

## HTTP service (local only)
Install locked dependencies using Python 3.12 and uv (verified with uv 0.13.15). The committed uv.lock fixes direct and transitive dependencies and includes package hashes. Access to a legitimate package index is required on a fresh install.

```bash
cd backend
uv sync --locked --group dev
uv run --no-sync uvicorn app.main:app --host 127.0.0.1 --port 8000
# separate terminal, same directory:
uv run --no-sync python -m unittest discover -s tests -v
```

Open http://127.0.0.1:8000/docs. The offline service uses **volatile in-memory storage** (restart loses everything). No fallback from PostgreSQL in DB-required mode.

## Web application (stage 11)

The delivery ZIP contains a verified production `frontend/dist` build.
A local FastAPI process serves it at **http://127.0.0.1:8000/** if that
directory exists. No Node process is required for that prebuilt demo. Do not
bind the unauthenticated prototype to a public interface.

For a Git clone or frontend changes (Node.js 24 verified):
```bash
cd frontend
npm ci
npm run build
npm test -- --maxWorkers=2
# In a second terminal, from backend:
uv run --no-sync uvicorn app.main:app --host 127.0.0.1 --port 8000
```
Build before starting FastAPI (restart it after a new initial build). For hot
development use `npm run dev` at http://127.0.0.1:5173/; its fixed same-origin
proxy forwards /api and /health to loopback FastAPI. No CORS or real cloud
model. `npm run preview` serves the built app at 4173 for integration tests.
Node packages are locked in package-lock.json; no node_modules is distributed.

### Demo walkthrough
1. Open the web app; choose **Попробовать учебный набор**. Six genuine synthetic
   input files (two XLSX and four PDF) are loaded. No golden answers are loaded.
2. **Загрузить и проверить**. All four identities start unconfirmed.
3. Select each contract and its matching PDF (filename is only a candidate hint),
   read the page, verify the contract/supplier and manually paste the exact
   payment clause. In the public synthetic example C-001 and C-002 page 2 use
   10 calendar days after approval, C-003 page 1 uses fixed 2027-01-10,
   C-004 page 2 uses unsupported banking days. Read the actual source first.
4. Seal after explicitly acknowledging the remaining unknowns. A report at
   2026-12-28 yields 245,000 RUB outstanding and 120,000 RUB known overdue,
   7 findings, with 25,000 RUB outstanding whose due date is unknown. Declare
   data completeness only if appropriate; otherwise report is preliminary.
5. Filter invoices, open source evidence and download the original. Ask
   "Почему I-002 просрочен и какое условие подтверждает расчёт?" in the
   offline assistant. Open the citation and actual tool trace. Document
   search is lexical; the UI explicitly labels offline rules.
6. Inspect process metrics. Reopen an existing revision by its UUID after
   reloading, if backend still has it. Current chat history is browser memory
   scoped to the selected report; refreshing loses it. No localStorage or
   external analytics. Memory backend loses all datasets on restart; PostgreSQL retains sealed revisions and reports. Assistant traces/replay keys still expire with the process.

### Frontend checks
```bash
# Build first; ports 8000 and 4173 must be free.
(cd backend && uv sync --locked --group dev --group browser)
backend/.venv/bin/python frontend/tests/smoke_http.py
backend/.venv/bin/python -m playwright install chromium
backend/.venv/bin/python frontend/tests/e2e.py
```
Run these from repo root using the backend Python environment. Optional
CHROMIUM_EXECUTABLE selects a locally installed Chromium executable.
ABA_E2E_ARTIFACTS selects a temporary screenshot/log directory. Set ABA_E2E_DIRECT=1 to test the prebuilt app served directly by FastAPI, without Node. Browser and
HTTP smoke tests each launch and terminate only their own local services.
The browser test exercises the built production asset bundle; screenshots in
docs/screenshots use synthetic source data. The frontend CI job installs locked
dependencies and tests the actual Chromium workflow.

### Reproduce the full upload-to-report flow
Use Swagger UI or run the self-contained public demo HTTP test (no paid API):
```bash
cd backend
uv run --no-sync python -m unittest tests.test_import_api.APITests.test_complete_workflow -v
```

1. POST /api/v1/datasets with JSON name; save dataset ID.
2. POST /api/v1/datasets/{dataset_id}/revisions with multipart invoices_file, payments_file and optional repeated contracts PDF parts. Use files from data/public/inputs. A repeated identical byte package returns the existing revision (200), not duplicate rows. To start a fresh draft of the same input use force_new_draft=true and Idempotency-Key.
3. GET /api/v1/revisions/{revision_id}/contracts; inspect candidate documents (filename is a hint only). GET /api/v1/revisions/{revision_id}/documents/{document_id}/evidence lists pages/rows, GET /api/v1/revisions/{revision_id}/evidence/{evidence_id} shows source text/values. Download original file via /documents/{document_id}/download.
4. PUT /api/v1/revisions/{revision_id}/contracts/{contract_id}/confirmation with expected_version, identity_status, term_type, source_doc_id, evidence_id, exact quote, calendar_days or fixed_due_date when applicable. For the synthetic public case only, expected_contract_terms.json shows the human-confirmed terms. Verify them in the documents; never load golden files in production. UNKNOWN/UNSUPPORTED stay for review.
5. POST /api/v1/revisions/{revision_id}/seal with expected_version from latest response. Stale or sealed updates return 409.
6. POST /api/v1/revisions/{revision_id}/reports with as_of="2026-12-28" and completeness_declared=true. GET /api/v1/reports/{report_id} returns the stored result. Every finding carries scoped evidence IDs; repeat identical report parameters returns the existing report.

Only synthetic data, local loopback. Import supports bounded strict templates and textual PDF (not OCR). The human confirms legal identity and terms; quote matching proves presence, not semantics.

## Document search (stage 08)
After uploading a dataset, search its revision via Swagger UI or HTTP:
```bash
curl -X POST "http://127.0.0.1:8000/api/v1/revisions/$REVISION_ID/retrieval/search" \
  -H 'Content-Type: application/json' \
  -d '{"query":"Срок оплаты C-002","k":3,"mode":"lexical"}'
```
Response: exact page-local chunks, chunk ID, evidence ID, document ID, original filename/hash, 0-based offsets in normalized page text, text hash, ranking score and binding state. Resolve a citation via GET /api/v1/revisions/{revision_id}/evidence/{evidence_id}. Candidate filename hints are not a verified contract identity. Explicit contract_id, supplier_id or document_id can further constrain scope. Standard C-/I-/S- exact mentions are recognized (unknown or conflicting IDs never widen scope). Unknown/nonstandard ID namespaces should be sent via explicit scope filters. No hit means NO_MATCH, not a synthesized answer. For term questions use "срок оплаты" with the exact contract/invoice ID; for exact amounts use the financial report, not PDF search.

```bash
cd backend
python -m tests.eval_retrieval
python -m unittest tests.test_retrieval -v
```
The public development eval compares raw questions with a deliberately explicit term-query expansion. Not a holdout or LLM quality metric. The default app disables semantic indexing/search and proposal generation (503). A test-only provider can be injected for deterministic control-flow tests; vectors in this case are token hashes, not learned embeddings. The OpenAI-shaped embedding HTTP adapter is now sealed to MockTransport at construction; the real transport cannot be selected. Live provider activation is explicitly gated until owner authorization and persistent budget control. No environment variable can enable a paid cloud provider; explicit stage 14 flags enable only fixed loopback model endpoints. The PostgreSQL schema (migration 0003, extended by 0005) stores chunk vectors. Stage 12 verified actual pgvector cosine ranking against independent Python cosine using test vectors, including cache reload and scoped search. This does not validate learned embedding relevance.

## Report assistant (stage 09)
After a revision is sealed and a report is generated, use the selected report ID in Swagger UI:
- GET /api/v1/reports/{report_id}/tools — tool schemas.
- POST /api/v1/reports/{report_id}/tools/reconcile_invoice with JSON {"invoice_id":"I-002"}.
- POST /api/v1/reports/{report_id}/assistant/ask with JSON {"question":"Почему I-002 просрочен и какое условие подтверждает расчёт?"}. Optional Idempotency-Key header.
- GET /api/v1/reports/{report_id}/assistant/runs/{run_id} — safe trace, no raw question, sources or rendered answer.

Response includes report/revision IDs, as-of date, state, reason code, server-rendered answer, fact blocks, evidence IDs, trace and timings. Same-run fact IDs + templates only; planner cannot submit amounts, dates, arbitrary citations, report IDs or write actions. Direct tools use strict args and read-only facade. Last 100 runs/replay keys kept in local volatile memory, even in DB-required mode.

Default planner_mode=offline_rules is limited pattern-based routing, NOT an LLM. Engine=reference executes plan/tool/validate nodes without LangGraph. Optional graph integration:
```bash
cd backend
uv sync --locked --extra graph --group dev
ASSISTANT_ENGINE=langgraph uv run --no-sync uvicorn app.main:app --host 127.0.0.1 --port 8000
uv run --no-sync python -m unittest tests.test_assistant.WorkflowTests.test_actual_langgraph_parity tests.test_langgraph_integration -v
```
If LangGraph is explicitly requested while missing, startup fails; no silent emulation. The genuine StateGraph adapter has been executed with LangGraph 1.0.10: parity, guardrail branches, invalid fact correction, loop bounds, timeout and document injection. Ambient LangSmith tracing is explicitly disabled for graph calls; the test checks the effective tracing context. Live planner injection is still rejected. Stage 13 accepts only explicit test-fixture simulation backed by the PostgreSQL ledger; no runtime setting enables it or a paid provider.

```bash
cd backend
python -m tests.eval_assistant
python -m unittest tests.test_assistant -v
```
The original offline public development eval checks status and evidence coverage on 25 questions. Stage 15 additionally evaluates required structured facts and unwanted tool calls using actual local inference; see the measured results below. Neither is a holdout or a general answer-quality guarantee.

## MCP tool server and metrics (stage 10)

MCP provides a standard interface for an external client to discover/call the **same five read-only tools**. It is not a model, and does not call a model. Install the optional official Python SDK:

```bash
cd backend
uv sync --locked --extra mcp --group dev
uv run --no-sync uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Create a report using the upload-to-report steps above. In another terminal, in backend:

```bash
uv run --no-sync python -m app.mcp_adapter.client --report-id "$REPORT_ID" --invoice-id I-002
uv run --no-sync python -m unittest tests.test_mcp_adapter -v
curl http://127.0.0.1:8000/api/v1/metrics
```

Set REPORT_ID to the actual UUID returned by POST /reports. The SDK client launches the real stdio server, initializes MCP, lists the tools and requests summary + optional invoice. For an external MCP host, use the launch command (adjust the actual absolute backend path, executable and UUID):

```bash
uv --directory /absolute/project/backend run --extra mcp python -m app.mcp_adapter.server --report-id "$REPORT_ID" --port 8000
```

The host must launch this as a stdio subprocess, not use an HTTP MCP endpoint. Tool calls cannot change the operator's selected report or backend host. Every successful result includes report/revision IDs, as-of date, fact blocks and evidence IDs. Bridge checks envelope, scope and immutable report metadata; validates args, caps response to 96,000 bytes, sets a 10-second deadline and rejects concurrent calls. This is a local trusted-host boundary, not login/auth or tenant isolation. Both processes use local loopback; do not connect private corporate material to arbitrary MCP hosts that could send it to their own cloud model. Do not run a public endpoint.

Metrics: GET /api/v1/metrics aggregates per-process tool call counts/errors/latency and assistant completed statuses, busy rejections and replay counts. Nearest-rank p50/p95 are calculated on the most recent 128 samples per series (null if no samples). Requests rejected before entering the facade are not tool calls. The metrics are not network-wide, persisted, billing figures or a production monitoring platform; no questions, report IDs or document contents are included.

## Docker Compose / PostgreSQL (full Compose workflow not yet verified)
```bash
cp .env.example .env
# choose local development password in .env
docker compose up --build -d
docker compose ps
curl http://127.0.0.1:8000/health/ready
docker compose logs migrate backend
```

Postgres + pgvector, a one-shot Alembic migration service (extension + business schema) and backend. DB port is not published; backend only loopback. Health reports DB ready only if connection, extension and migration revision pass. The native PostgreSQL 17.12/pgvector 0.8.0 verification passed the three stage 12 migrations and SQL integration tests; stage 13 additionally applied migration 0004 and verified the budget tables; the pinned PostgreSQL 16/pgvector 0.8.1 image was also run successfully as a standalone Docker container on Mac (five migrations and persistence checked). The full Compose workflow has not been executed on Mac. Compose selects the real LangGraph engine by default (offline planner); set ASSISTANT_ENGINE=reference to use the lightweight alternative. No production auth, do not expose services to network. No frontend container yet. Do not delete volume unless you understand it removes local DB data.

## Real database integration tests

Run only against a disposable database with pgvector installed, not a customer database. The tests create persistent synthetic records. Set POSTGRES_HOST, POSTGRES_PORT, POSTGRES_USER, POSTGRES_PASSWORD and POSTGRES_DB for that database, then:

```bash
cd backend
uv sync --locked --all-extras --group dev
uv run --no-sync alembic upgrade head
RUN_POSTGRES_INTEGRATION=1 uv run --no-sync python -m unittest tests.test_postgres_integration -v
```

The test suite verifies actual SQL, persisted source/report retrieval, rollback, concurrent import, scoped cosine search and an actual graph against the persisted report. No test requests a live LLM.

## Free mode and durable model-budget simulation (stage 13)

The default app has no real LLM provider. GET /api/v1/ai/budget and the web
**Состояние системы → Проверить бюджет** panel report a closed spending gate
and actual spending of zero. No environment variable or UI input enables
a paid provider; adding an API key to the environment does not change behavior.

The new Alembic migration 0004 creates three simulation-only tables: account,
run claims and request reservations. All ledger mutations are serialized with
a PostgreSQL account row lock. Before an explicit fixture HTTP request, reserve
the input/output token upper bound at arbitrary fixture rates in integer
nanodollars. Settle observed token usage even for malformed decisions; on
unknown usage retain the reserve and block the account; on observed overrun
record the actual simulated cost and block. A crashed worker leaves a held
reservation. No expiration/refund or public account provisioning.

The integration test uses httpx.MockTransport only, at model.invalid, with
no credential or live network. JSON decisions flow through the same strict
tool/selection validation and actual LangGraph. Request IDs and run claims
prevent duplicate fixture invocations across restarts. A same-process HTTP
replay returns the existing response; after restart the same key is refused
with 409 instead of invoking the model again. Response history is not durable. The budget call count is the number of committed reservations (a crash can occur before the transport starts).

Test against a disposable PostgreSQL with migrated schema and graph extra:
```bash
cd backend
uv sync --locked --all-extras --group dev
uv run --no-sync alembic upgrade head
RUN_POSTGRES_INTEGRATION=1 uv run --no-sync python -m unittest tests.test_budget_integration -v
```

The token cap is a fixture-only bytes-plus-overhead proxy, not a production
tokenizer or a contractual provider bound. The rates are intentionally
synthetic, not today's prices. Paid cloud embedding requests remain disabled; the
embedding accounting protocol is tested directly with mock vectors, not
wired into retrieval endpoints. No learned model results are simulated as
real ones. Future activation needs trusted pricing/config, validated token
bounds, a reconciliation procedure, explicit authorization, privacy controls
and actual provider validation. See ADR-009.

## Architecture
```text
REST API -> application -> pure domain
                        -> DB/ingestion adapters
domain = typed immutable data + reconciliation + lossless serialization
```

- backend/app/domain/models.py: normalized validated dataclasses/enums, Decimal/date.
- backend/app/domain/reconcile.py: stable deduplication, allocation, due dates, anomaly rules and accounting invariants.
- backend/app/domain/serialize.py: money as JSON strings and unknown values as null.
- backend/app/main.py: FastAPI app factory, truthful liveness/readiness and config.
- backend/alembic/: extension baseline + business/retrieval/budget schema (all five migrations verified on Mac PostgreSQL).
- backend/app/ingestion/: bounded parsers, immutable bytes and page/row source IDs.
- backend/app/assistant/: typed tool facade, bounded workflow, optional graph runner, fact registry, rendering and local trace registry.
- backend/app/retrieval/: deterministic chunks, scoped lexical search, provider interface, vector index adapters.
- backend/app/application/: explicit review, revision optimistic version and report lifecycle.
- backend/app/db/: memory adapter and transactional PostgreSQL adapter.
- backend/tests/: fixture comparisons, negative model properties, independent integer-cent oracle, HTTP tests.
- docs/: domain specification, proposed architecture, ADRs, verified status and implementation notes.
- .github/workflows/ci.yml: backend, PostgreSQL, LangGraph, MCP and frontend CI (all five jobs passed on the initial public commit).

## Engineering boundaries
No LLM in finance, no float arithmetic for money, no auto-confirmation of unknown terms, no lost source lineage on deduplication. Absence of a payment link does not imply proof of debt. An assistant is read-only; cloud provider access is postponed. Stage 14 local inference is explicit and loopback-only. This project handles only synthetic data until privacy, auth and hostile file processing are addressed.

## Verification and next work
See [status](docs/status.md) for actual results and limitations. See [Stage 07](docs/status-stage07.md) for the upload-to-report checkpoint. See [Stage 08](docs/status-stage08.md) for retrieval checkpoint and its public eval. See [Stage 09](docs/status-stage09.md) for assistant checkpoint. See [Stage 10](docs/status-stage10.md) for verified MCP and metrics and [Stage 11](docs/status-stage11.md) for the frontend. See [Stage 12](docs/status-stage12.md) for native PostgreSQL, pgvector, real LangGraph and dependency locking. See [Stage 13](docs/status-stage13.md) for durable simulation-only accounting, zero-spend gate, mock transport and budget UI. See [Stage 14](docs/status-stage14.md) and [observed local evaluation](docs/eval-results/stage14-local.json) for real local inference. Stage 16: new synthetic validation, launch guide and public-repo preparation; see docs/status-stage16.md. Stage 17: [Mac acceptance and hosted CI](docs/status-stage17-mac.md). Next: interview preparation and commercial validation; paid providers remain disabled.


## Stage 14: local AI — no paid APIs

The models are not bundled (about 2 GB of downloaded GGUF weights). Use three local terminals on an Apple Silicon Mac or compatible Linux x86_64. Check architecture with `uname -m`. The script pins the two model blobs and official llama.cpp release checksums.

```bash
# From repository root; run once (internet required)
./scripts/local-models.sh setup

# Terminal 1
./scripts/local-models.sh chat

# Terminal 2
./scripts/local-models.sh embed

# Terminal 3, after building frontend (npm ci && npm run build in frontend)
cd backend
uv sync --locked --all-extras --group dev
LOCAL_PLANNER=true LOCAL_EMBEDDINGS=true ASSISTANT_ENGINE=langgraph \
  uv run --no-sync uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000. This quick start uses volatile memory; to persist data, use native PostgreSQL with pgvector and the existing documented POSTGRES_* variables, run `uv run --no-sync alembic upgrade head`, then add `DB_REQUIRED=true`. Do not put the backend in Docker for these loopback model endpoints; host loopback inside a container isn't the Mac's loopback. Compose remains the offline default. Select Documents, index the contract PDFs, and choose semantic search. Assistant contract lookup still uses lexical search. To use only embeddings or only the planner, set just one flag. Stop model servers with Ctrl-C. No subscriptions or model APIs are called.

The Linux CPU baseline and Apple Silicon local inference were tested separately. The Mac observations are not a controlled hardware benchmark. The [Mac guide](docs/mac-quickstart.md) records the verified persistent setup. Start with one model if memory is tight. `ABA_LOCAL_GPU_LAYERS=99 ./scripts/local-models.sh chat` requests optional acceleration (used on the Mac chat run; no controlled GPU/CPU comparison). Intel Mac is not supported by the pinned prebuilt script; compile llama.cpp at the pinned release separately if needed. Avoid sensitive data and exposing the local servers; they have no authentication. Keep the paid gate closed. Local timeouts may take several minutes.

```bash
# Requires both loopback servers and a migrated disposable PostgreSQL instance:
cd backend
uv run --no-sync python -m tests.eval_local
```

Model cards / runtime: [Qwen3-1.7B](https://huggingface.co/Qwen/Qwen3-1.7B), [Qwen3-Embedding-0.6B](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B), [llama.cpp server](https://github.com/ggml-org/llama.cpp/blob/b13800/tools/server/README.md). Both model families have Apache-2.0 licenses; llama.cpp MIT. The initial download is not inference or a paid API call.


## Stage 15 — quality and hybrid retrieval

With the existing local setup, enable the chat planner explicitly via
`LOCAL_PLANNER=true`; indexing still requires the local embedding setup
and PostgreSQL. Document search supports **lexical**, **semantic** and
**hybrid**. The hybrid mode requires a complete in-scope embedding index
and does not silently fall back to text search. It fuses lexical and
cosine ranks using reciprocal rank fusion (RRF), not raw score addition.
Only when the initial lexical result is empty may bounded payment-term
synonyms be used. Hybrid scores are rank scores, not confidence.
Assistant contract tools still use lexical retrieval.

Actual CPU inference on synthetic public-development data: on 10 paired
questions, joint status/fact/source checks rose from 8/10 to 10/10,
unnecessary actions from 6 to 0 and model requests from 15 to 8.
An additional 15 public questions passed the same checks. In six
document-search queries, top first relevant hit rose from 5/6 to 6/6
and micro recall@1 from 5/7 to 6/7. No holdout or Mac SLA claim; the Mac paired retrieval run is documented separately.
See [raw evaluation results](docs/eval-results/) and
[verification details](docs/status-stage15.md).
