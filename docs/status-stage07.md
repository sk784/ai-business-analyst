# Stage 07 — document import and report lifecycle
Date: 2026-12-29. Version 0.2.0. Local Git; remote not published.

## Implemented and verified in volatile memory mode
- Real PDF text extraction preserving page and byte hash; strict CSV/XLSX parsing; raw physical rows, exact data validation and scoped source IDs; original file download.
- Explicit human review with exact matching quote, no automatic trust from filenames, unsupported banking-day terms retained as needs review.
- Draft revision, optimistic version, seal, immutable report on explicit as_of and completeness; idempotent import/report; forced new draft with idempotency key.
- Real loopback Uvicorn HTTP test of import through report, repeated operations, status codes, evidence resolution, wrong-scope reference and invalid import. Wall time 1.041s for full multi-request test run, **not latency percentile or Mac measurement**.
- Public CSV and XLSX: 4 PDFs, 8 PDF pages, 8 invoice rows, 11 payment rows, 27 source refs, 10 unique payments. All 23 summary fields, every golden invoice field and 7 findings (type, subjects, amount and physical evidence) compared. The second P-006 occurrence is preserved, not double-counted. 14 negative sample files checked: 10 reject, 3 valid files with business inconsistencies accepted and classified, 1 instruction-containing PDF treated as data. No model attack resistance evaluated.
- Public report as of 2026-12-28, RUB: registered 735000; confirmed 645000; linked 435000; excess 35000; outstanding 245000; known overdue 120000; due today 40000; not yet due 60000; unknown due 25000; unallocated 65000; 7 findings. Findings overlap and cannot be summed as loss.
- Tests and golden fixtures are test-only, no withheld/holdout data used. No network model requests or paid API calls.

## Database gate — not passed
- PostgreSQL migration 0002, real asyncpg adapter, transaction/lock logic, scoped foreign keys, uniqueness and opt-in PostgreSQL tests added. No available Docker/postgres nor asyncpg/SQLAlchemy/Alembic runtime in the verification environment. Final local unittest: 59 tests, 57 passed, 2 opt-in real integration tests skipped. Do not interpret unit/HTTP success as evidence of transactional persistence.
- GitHub Actions workflow contains real pgvector PostgreSQL service and migration/integration steps; execution not verified. Full dependency lock still unavailable. Mac ARM64 build and memory usage not measured.
- Need actual DB migration, persisted results across new connections, rollback and concurrent import test; later validate cross-version and Mac resource behavior.
- Bounded local MVP file support, not production-ready hostile file handling, no auth/tenant isolation. No OCR, RAG, AI agent, MCP, frontend, deployed site or measured model quality/cost yet.

## Commands
```bash
cd backend
python -m compileall -q app alembic tests
python -m unittest discover -s tests -v
# On a migrated disposable PostgreSQL instance only:
RUN_POSTGRES_INTEGRATION=1 python -m unittest tests.test_postgres_integration -v
```
