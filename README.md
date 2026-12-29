# AI Business Analyst
Read-only audit of B2B supplier contracts, invoices and outgoing payments.

**Checkpoint 0.2.0 — day 3:** uploads of PDF/CSV/XLSX, source evidence, explicit manual confirmation, sealed revisions and deterministic reports verified end-to-end with the volatile memory adapter. PostgreSQL adapter and Alembic schema implemented; actual DB execution is pending. No RAG, LLM, agent or frontend yet.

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
Install declared dependencies using uv (or use a pre-installed Python 3.12 environment with FastAPI, Uvicorn, Pydantic and HTTPX). Version resolution requires access to a legitimate package index; the full lock could not be generated in the verification environment.

```bash
cd backend
uv sync --group dev
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
# separate terminal, same directory:
uv run python -m unittest discover -s tests -v
```

Open http://127.0.0.1:8000/docs. The offline service uses **volatile in-memory storage** (restart loses everything). No fallback from PostgreSQL in DB-required mode.

### Reproduce the full upload-to-report flow
Use Swagger UI or run the self-contained public demo HTTP test (no paid API):
```bash
cd backend
uv run python -m unittest tests.test_import_api.APITests.test_complete_workflow -v
```

1. POST /api/v1/datasets with JSON name; save dataset ID.
2. POST /api/v1/datasets/{dataset_id}/revisions with multipart invoices_file, payments_file and optional repeated contracts PDF parts. Use files from data/public/inputs. A repeated identical byte package returns the existing revision (200), not duplicate rows. To start a fresh draft of the same input use force_new_draft=true and Idempotency-Key.
3. GET /api/v1/revisions/{revision_id}/contracts; inspect candidate documents (filename is a hint only). GET /api/v1/revisions/{revision_id}/documents/{document_id}/evidence lists pages/rows, GET /api/v1/revisions/{revision_id}/evidence/{evidence_id} shows source text/values. Download original file via /documents/{document_id}/download.
4. PUT /api/v1/revisions/{revision_id}/contracts/{contract_id}/confirmation with expected_version, identity_status, term_type, source_doc_id, evidence_id, exact quote, calendar_days or fixed_due_date when applicable. For the synthetic public case only, expected_contract_terms.json shows the human-confirmed terms. Verify them in the documents; never load golden files in production. UNKNOWN/UNSUPPORTED stay for review.
5. POST /api/v1/revisions/{revision_id}/seal with expected_version from latest response. Stale or sealed updates return 409.
6. POST /api/v1/revisions/{revision_id}/reports with as_of="2026-12-28" and completeness_declared=true. GET /api/v1/reports/{report_id} returns the stored result. Every finding carries scoped evidence IDs; repeat identical report parameters returns the existing report.

Only synthetic data, local loopback. Import supports bounded strict templates and textual PDF (not OCR). The human confirms legal identity and terms; quote matching proves presence, not semantics.

## Docker Compose / PostgreSQL (configuration awaits execution)
```bash
cp .env.example .env
# choose local development password in .env
docker compose up --build -d
docker compose ps
curl http://127.0.0.1:8000/health/ready
docker compose logs migrate backend
```

Postgres + pgvector, a one-shot Alembic migration service (extension + business schema) and backend. DB port is not published; backend only loopback. Health reports DB ready only if connection, extension and migration revision pass. Image tag/architecture, actual driver and migration execution must be verified on an environment with Docker and network access. No production auth, do not expose services to network. No frontend container yet. Do not delete volume unless you understand it removes local DB data.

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
- backend/alembic/: extension baseline + business schema (both await actual DB run).
- backend/app/ingestion/: bounded parsers, immutable bytes and page/row source IDs.
- backend/app/application/: explicit review, revision optimistic version and report lifecycle.
- backend/app/db/: memory adapter and transactional PostgreSQL adapter.
- backend/tests/: fixture comparisons, negative model properties, independent integer-cent oracle, HTTP tests.
- docs/: domain specification, proposed architecture, ADRs, verified status and implementation notes.
- .github/workflows/ci.yml: proposed CI (not yet run on GitHub).

## Engineering boundaries
No LLM in finance, no float arithmetic for money, no auto-confirmation of unknown terms, no lost source lineage on deduplication. Absence of a payment link does not imply proof of debt. An assistant is read-only; provider access is postponed. This project handles only synthetic data until privacy, auth and hostile file processing are addressed.

## Verification and next work
See [status](docs/status.md) for actual results and limitations. See [Stage 07](docs/status-stage07.md) for the upload-to-report checkpoint. Next: run real database integration and migration, then add retrieval and citations. Do not claim the PostgreSQL gate passed until its integration tests run against a real service.
