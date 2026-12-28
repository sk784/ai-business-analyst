# Development checkpoint: day 1–2 (Stage 06)
Date: 2026-12-28. Local Git commits; no remote publication.

## Observed results
- Python 3.12.16; FastAPI 0.141.1, Pydantic 2.13.4, HTTPX 0.28.1, Uvicorn 0.52.1 installed in Linux verification environment.
- python -m unittest discover -s tests -v: 47 tests passed. Includes eight public-golden test methods (every summary field, eight invoice results, every finding amount/subjects/evidence set, all payment classifications, cutoff, permutation, incomplete declaration), four HTTP methods, domain boundaries and 100 independently generated integer-kopeck oracle scenarios within one test. No holdout files loaded in this implementation turn.
- Initial run detected verified-contract evidence loss when constructing an evidence-stripped dataclass for dedup comparison; corrected to compare business fields excluding refs without reconstructing invalid contracts. Added duplicate and conflict regression checks. Final run passed.
- python -m compileall -q app alembic tests passed.
- Real Uvicorn started on loopback in Linux; HTTP 200 for liveness, readiness (offline/not_configured), config, OpenAPI and docs. DB readiness success/failure tested with injected probe (not actual PostgreSQL).
- Public CLI computed all 23 summary fields equal prepared gold. 645000 confirmed / 435000 linked / 35000 excess / 245000 outstanding / 120000 known overdue / 65000 unallocated / 7 findings.
- 5000 invoices + 5000 payments pure domain benchmark, 10 runs on Linux: median 253.5 ms, max 377.5 ms; totals verified. Not DB/API benchmark, not Mac result, no p95 inference.
- Compose YAML parsed and expected dependencies/loopback/no DB host port inspected, not executed.
- No expected-audit JSON read in production domain or API. Test fixture loader uses manually verified contract terms explicitly; actual PDF extraction/verification not implemented.

## Unverified and remaining
- Docker, postgres, asyncpg, SQLAlchemy, Alembic, pytest and Ruff unavailable here. Actual Docker image pull/ARM64, migration, connection, PostgreSQL integration, persisted transactions, Mac 8GB memory, CI run not verified.
- uv lock --offline failed missing package cache; bounded online attempt timed out fetching index. Direct versions pinned in pyproject, no fabricated lock file. Produce fully resolved lock + build on authorized network later, confirm package compatibility.
- G1 financial domain for normalized inputs passed, not full G2: no production file importer/XLSX/PDF/atomic snapshot revisions yet; negative fixture files not tested against import. No RAG, LLM, LangGraph, MCP, frontend, real eval/latency/cost, no paid calls.
- HTTP config intentionally reports import/report/AI unavailable. No fake endpoints or fake success.
- The code's financial result depends on validated input and manually confirmed applicable terms. Source IDs and lineage need production resolver. No real customer data; prototype, not production accounting.
- scope_status naming and future-approval convention documented in ADR-002. Day 3 should implement real schema/import and review consistency before binding results API.
- Proposed CI workflow / Alembic baseline are source artifacts, not evidence of a live DB or GitHub CI. No publication or remote Git account action.
