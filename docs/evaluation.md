# Evaluation and verification

Observed evidence for the synthetic read-only MVP (version 0.10.0). Tests and measurements are not estimates of general model accuracy, commercial performance or a production SLA.

## Regression and CI

| Check | Result |
|---|---|
| Backend regression, stage 16 | 131/131 including PostgreSQL, LangGraph, MCP |
| Frontend, stage 17 | 21/21, production build passed |
| Hosted CI on initial public commit | [All five jobs passed](https://github.com/sk784/ai-business-analyst/actions/runs/52784914872) |
| Hosted CI after the Mac dependency fix, commit 35675b8 | [All five jobs passed](https://github.com/sk784/ai-business-analyst/actions/runs/52793083476) |

Checks cover pure financial logic with golden fixtures and an independent integer-cent oracle, input validation, API and SQL persistence, transactional rollback, scoped vector retrieval, actual LangGraph and MCP, budget simulation, frontend behavior and Chromium end-to-end. Tests against fake vectors or transports are not real model results.

The synthetic report at 2026-12-28 includes 645,000 RUB confirmed invoices; 435,000 matched payments (including excess); 245,000 outstanding; 120,000 known overdue; 35,000 excess; 65,000 unmatched; 25,000 outstanding with unknown deadline; seven findings. These categories are not additive losses.

## Local agent

Public development questions are fixed, not an unseen holdout. Required statuses, fact blocks, source references, tool calls and latency are evaluated. Linux CPU baseline compared ten paired questions: joint pass 8/10 → 10/10, unnecessary actions 6 → 0, requests 15 → 8, median latency 7.76 s → 2.34 s. Fifteen additional public-development questions passed; a separate newly frozen synthetic set passed 14/14 question checks and 11/11 financial report checks. That latter set is deliberately not included; it was not an independent external audit.

On Apple Silicon (16 GB), the user ran the fixed 10-question actual local Qwen evaluation: 10/10 joint status/fact/source checks, 14/14 required references, no extra tool calls, eight model requests, median 175.43 ms. A browser I-002 answer included four sources, two tools, one model request and took 432.38 ms. An unknown identifier gave insufficient data, a false amount in the question did not override the report, and a write operation was refused.

[Raw Mac agent results](eval-results/aba-mac-eval.json) · [Linux baseline](eval-results/stage15-paired-baseline.json) · [Linux improved](eval-results/stage15-paired-improved.json) · [Extended development set](eval-results/stage15-extended.json)

## Document retrieval on Mac

Real Qwen3-Embedding-0.6B and PostgreSQL/pgvector, six fixed questions, four synthetic PDFs (eight chunks/vectors of dimension 1024). Same queries, same data and model for semantic/hybrid ranking. Recall micro-averages over seven expected page references in six questions; one question has two relevant pages.

| Metric | Semantic | Hybrid |
|---|---:|---:|
| Relevant first hit | 5/6 | 6/6 |
| Recall@1 | 5/7 | 6/7 |
| Recall@3 | 7/7 | 7/7 |
| MRR | 0.9167 | 1.0 |
| Median | 126.83 ms | 125.92 ms |

Unknown contract C-999 produced NO_MATCH without provider calls. The user verified C-002 page 2 ranked first in the browser (183.55 ms) and again after the reported restart without reindexing (176.71 ms). This is not exhaustive crash recovery testing.

[Raw Mac retrieval results](eval-results/aba-mac-hybrid.json) · [Linux final hybrid evaluation](eval-results/stage15-hybrid-final.json)

## Mac environment and cost

User-reported Apple Silicon execution: Docker Engine 29.10.2/Compose v5.8.1, PostgreSQL 16 container and pgvector 0.8.1, all five Alembic migrations to 0005_local_vectors. Explicit SQLAlchemy asyncio extra fixed the missing greenlet dependency on macOS arm64. Paid external API calls: zero; actual hardware/resource costs are not measured. The CPU and Mac timings use different environments, not a controlled hardware comparison.

## Reproduce

From backend, default regression tests (opt-in integration tests may be skipped):

```bash
uv sync --locked --all-extras --group dev
.venv/bin/python -m unittest discover -s tests -v
```

For a migrated, disposable PostgreSQL test database, configure POSTGRES_* and run:

```bash
RUN_POSTGRES_INTEGRATION=1 .venv/bin/python -m unittest tests.test_postgres_integration tests.test_budget_integration -v
```

For the actual local learned model and retrieval, follow [local setup](mac-quickstart.md) and execute the modules with the two model servers and disposable database available:

```bash
.venv/bin/python -m tests.eval_quality --label local --out /tmp/aba-eval.json
.venv/bin/python -m tests.eval_hybrid --out /tmp/aba-hybrid.json
```

Frontend tests from frontend: `npm ci`, `npm test -- --maxWorkers=2`, `npm run build`. The hosted workflow at `.github/workflows/ci.yml` also runs the actual browser tests. Do not run tests writing synthetic records against a customer database.
