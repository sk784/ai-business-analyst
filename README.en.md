# AI Business Analyst

[Русский](README.md)

A local AI-assisted supplier contract, invoice and payment reconciliation prototype. It identifies overdue obligations, overpayments and discrepancies, explains computed results, and links claims to source documents.

Individual AI-assisted pet project, version 0.10.0. Synthetic data only, local execution, no paid APIs.

![Financial report](docs/screenshots/03-report.png)

## Features

- CSV/XLSX and text-layer PDF import; manual verification of contract identities and payment terms against exact quotations.
- Deterministic financial reconciliation at a selected cutoff date using Python Decimal.
- Lexical, semantic and hybrid (RRF) document search with page-level citations.
- LangGraph agent with five read-only tools and structured argument/fact validation.
- Local Qwen3 1.7B and Qwen3-Embedding 0.6B inference; PostgreSQL/pgvector persistence.
- MCP stdio adapter, tool traces, evaluations, automated tests and CI.

## Architecture

React/TypeScript → FastAPI → revision/report services → deterministic financial domain and PostgreSQL. Document search uses pgvector and local embeddings. LangGraph selects constrained read-only tools using the local Qwen model. The model does not calculate money or supply trusted financial facts.

The hybrid search is a separate document-search feature; the assistant contract tool still uses lexical retrieval. See [architecture and boundaries](docs/architecture.md).

Stack: Python 3.12, FastAPI, asyncio, Pydantic, PostgreSQL, pgvector, asyncpg, SQLAlchemy/Alembic, LangGraph, llama.cpp, MCP, React/TypeScript, Vite, Docker, unittest, Vitest, Playwright, GitHub Actions.

## Quick start

Requires uv and Python 3.12; Node.js 24 and npm to build the frontend from the Git clone.

```bash
git clone https://github.com/sk784/ai-business-analyst.git
cd ai-business-analyst
./scripts/demo.sh setup
./scripts/demo.sh run
```

Open http://127.0.0.1:8000. The default demo has no LLM or database and loses in-memory data on restart.

[Full local setup: PostgreSQL, pgvector and both models](docs/mac-quickstart.md), verified on Apple Silicon (16 GB). Model weights and database contents are not included.

## Demo

1. Load the synthetic dataset (two XLSX files and four PDF contracts). Verify each contract from its source and seal the revision. Leave unsupported banking-day terms unknown.
2. Generate the report at 2026-12-28. Expected: RUB 245,000 outstanding, RUB 120,000 known overdue, RUB 35,000 overpaid, seven findings.
3. Ask why invoice I-002 is overdue, then inspect citations and tool trace.
4. In full local mode, index all four contract PDFs; hybrid search for “Когда требуется перечислить средства C-002?” returns C-002 page 2 first on the measured example.

## Verification

| Check | Observed result |
|---|---|
| Backend regression (stage 16) | 131/131 |
| Frontend (stage 17) | 21/21, build passed |
| Local Qwen on Mac, 10 development questions | 10/10 joint fact/status/source checks; median 175.43 ms |
| Mac retrieval, six development questions | Relevant top hit: 5/6 semantic, 6/6 hybrid; hybrid median 125.92 ms |
| GitHub Actions, commit 35675b8 | [All five jobs passed](https://github.com/sk784/ai-business-analyst/actions/runs/52793083476) |
| Paid LLM API calls | 0 |

Small synthetic evaluations do not establish general accuracy or production latency. [Methods and raw results](docs/evaluation.md).

## Limitations

Local synthetic prototype, not a public production service. No authentication, tenant isolation, OCR, payment execution or business-day deadline calculation. Automatic contract-term proposals are disabled; humans verify terms. Paid provider access is disabled; budget handling was tested via simulation.

## Documentation

- [Architecture](docs/architecture.md)
- [Local setup and integration checks](docs/mac-quickstart.md)
- [Evaluation methodology and results](docs/evaluation.md)
- [Financial domain specification](docs/domain-spec.md)
- [Architecture decision records](docs/adr/)

**Sergey Kuznetsov** · Software Engineer, seven years of commercial software development experience · [GitHub](https://github.com/sk784).
