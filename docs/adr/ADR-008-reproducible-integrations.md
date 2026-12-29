# ADR-008 — Real integration gates and locked dependencies
Date: 2026-12-29. Status: accepted.

## Context
A source adapter and passing test doubles do not establish that a real SQL
extension or a framework works. The project must remain usable without network
model spend and distinguish runtime integration from semantic model accuracy.

## Decision
- Keep the reference runner as the lightweight baseline; run the same bounded
  workflow through actual LangGraph when explicitly selected. Compose defaults
  to LangGraph with the offline planner. Do not silently fall back if missing.
- Disable LangSmith tracing within the graph invocation, even when ambient flags
  enable it. A future explicit observability design must address source privacy.
- Verify real migrations, transactions and pgvector cosine search on a disposable
  native PostgreSQL service; verify independent rank/score parity and revision
  scope with test-only embeddings. Keep exact cosine; add ANN only with evidence.
- Commit uv.lock and consume it with uv sync --locked in local setup, CI and
  Dockerfile. Explicit extras for graph and MCP and dev/browser groups avoid
  forcing optional dependencies into the light baseline. npm ci consumes the
  existing frontend lock.
- Test graph adversarial paths and graph plus persisted report through HTTP.
  The official DB/Graph/MCP/browser CI jobs remain independently reproducible.

## Consequences
No external LLM or embedding call. PostgreSQL data/report durability is proven
on the native test version, not deployment performance, Docker image/ARM64 or
Mac memory. Per-process assistant traces, replay keys and metrics are not
durable. Live model authorization and costs remain blocked. Dependency lock
improves reproducibility, not a claim of zero dependency vulnerabilities.
