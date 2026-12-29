# Stage 10 — MCP stdio and observability (0.5.0)
Date 2026-12-29. Local checkpoint; not published.

## Implemented and verified
- Official MCP Python SDK 1.29.0, actual initialize/list_tools/call_tool via stdio subprocess. Standalone diagnostic CLI. Five read-only tools use the same HTTP service, report and schemas. No LLM or duplicated calculation engine.
- Actual local Uvicorn -> dataset upload, human-confirmed contract terms, seal, report -> SDK calls of all five tools. I-002 overdue 120000.00, total outstanding 245000.00, known overdue 120000.00, suggested duplicate count 1, contract term 10 days; I-006 overdue null. Source evidence IDs resolved over REST. Golden expected result used only by tests. Original stored report unchanged.
- Fixed operator-selected report ID, fixed local URL and tool allowlist. Scope override, unknown invoice, forbidden payment tool, invalid type and nonexistent report rejected, session usable after errors. Bridge tests check invalid envelope, mismatch, revision pin, timeout/no retries, concurrent call, redirect, size limit (96,000 bytes), sanitized errors. Envelope validation not a second financial audit. Backend is trusted.
- GET /api/v1/metrics: fixed tool labels, lifetime call/error counts and latest 128 samples p50/p95 per series, assistant statuses/replay/busy. Tests validate bounded window, no IDs/questions, error accounting, replay not double counted, concurrent rejection. Local only, not full API traffic metrics, network latency, billing or persisted monitoring.
- Executed Python 3.12 compileall; 104 unittest cases, 100 pass, 4 skip (3 opt-in PostgreSQL, 1 real LangGraph). Real MCP test and documented CLI executed successfully; seven new test cases. No external model/embedding requests. CI MCP job added but not executed on GitHub.

## Remaining gates
Running PostgreSQL+pgvector, actual LangGraph execution, authorized live model and
embeddings with durable budget, real LLM tool calling/guardrail quality and
holdout eval, frontend and actual Mac/host/demo verification. No public
deployment, login, TLS or tenant isolation. MCP is stdio only; do not expose
backend beyond loopback. External MCP clients may transmit data to cloud LLMs;
use only synthetic examples. Metrics and assistant traces reset on restart.
Not a full commercial product or proof of production AI experience.
