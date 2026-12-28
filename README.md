# AI Business Analyst
Read-only audit of B2B supplier contracts, invoices and outgoing payments.

**Checkpoint 0.1.0 — day 1–2:** financial calculation core works on normalized synthetic inputs, FastAPI infrastructure runs in offline mode. Docker/PostgreSQL configuration supplied but not executed in the verification environment. Document import, RAG, assistant and frontend are next milestones, not existing features.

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

Open http://127.0.0.1:8000/docs. Available routes: /health/live, /health/ready, /api/v1/config. Offline readiness explicitly reports database not configured. Import and report API are not implemented yet.

## Docker Compose / PostgreSQL (configuration awaits execution)
```bash
cp .env.example .env
# choose local development password in .env
docker compose up --build -d
docker compose ps
curl http://127.0.0.1:8000/health/ready
docker compose logs migrate backend
```

Postgres + pgvector, a one-shot Alembic baseline migration and backend. DB port is not published; backend only loopback. Health reports DB ready only if connection, extension and migration revision pass. Image tag/architecture, actual driver and migration execution must be verified on an environment with Docker and network access. No production auth, do not expose services to network. No frontend container yet. Do not delete volume unless you understand it removes local DB data.

## Architecture
```text
REST API -> application (next) -> pure domain
                               -> DB/ingestion adapters (next)
domain = typed immutable data + reconciliation + lossless serialization
```

- backend/app/domain/models.py: normalized validated dataclasses/enums, Decimal/date.
- backend/app/domain/reconcile.py: stable deduplication, allocation, due dates, anomaly rules and accounting invariants.
- backend/app/domain/serialize.py: money as JSON strings and unknown values as null.
- backend/app/main.py: FastAPI app factory, truthful liveness/readiness and config.
- backend/alembic/: extension migration baseline; business tables in next milestone.
- backend/tests/: fixture comparisons, negative model properties, independent integer-cent oracle, HTTP tests.
- docs/: domain specification, proposed architecture, ADRs, verified status and implementation notes.
- .github/workflows/ci.yml: proposed CI (not yet run on GitHub).

## Engineering boundaries
No LLM in finance, no float arithmetic for money, no auto-confirmation of unknown terms, no lost source lineage on deduplication. Absence of a payment link does not imply proof of debt. An assistant is read-only; provider access is postponed. This project handles only synthetic data until privacy, auth and hostile file processing are addressed.

## Verification and next work
See [status](docs/status.md) for actual results and limitations. Day 3: strict input validation, PDF/CSV/XLSX import, physical source references, transactional immutable revisions in PostgreSQL. Only after these are verified, add RAG and agent.
