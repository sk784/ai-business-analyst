# Stage 13 — free-only durable AI accounting (0.8.0)
Date: 2026-12-29. Local Git checkpoint; no public publication.

## Implemented
- Owner's free-only requirement recorded in AGENTS.md. Actual paid model
  usage remains disabled. No API keys, charges or network model calls.
  Existing OpenAI embedding adapter now rejects all but explicit MockTransport.
- Alembic 0004: durable simulation-only account, run claims and per-request
  ledger. Account row lock serializes reservations across connections; integer
  nanodollars; rates are synthetic fixtures, not current provider prices.
- Request reservation committed before transport, validated usage settled even
  for invalid decisions. Unknown usage/error/cancellation holds reserve and
  blocks; an abandoned reservation remains held even after process restart.
  Observed overrun recorded and blocks further calls. No automatic refund/retry.
- SimulatedPlanner uses explicit MockTransport, fixed model.invalid, structured
  JSON decision through real LangGraph tool/validation path. No cloud calls.
  Actual report-backed tools and citations unchanged. Durable run claim and
  per-turn request UUID prevent duplicate simulation after restart; cached
  HTTP replay in same process, 409 after restart. Returned answer remains
  process-local. No raw prompt, source content or key stored in budget tables.
- Direct simulated embedding request uses same ledger; validates vector shape
  and charges usage before validation. Not wired to retrieval/live embedding.
- GET /api/v1/ai/budget, closed-by-default UI panel, separate real $0 from
  synthetic budget. Simulation metrics are explicitly labelled. The accounting
  call count counts committed reservations, so it can include an attempt
  that crashed before entering the transport. Existing workflow latency is
  not an end-to-end production provider SLA.
- CI PostgreSQL job now includes budget integration tests. Version, Python
  lockfile and npm project lock metadata updated; no new dependencies.

## Observed verification
- Native PostgreSQL 17.12 + pgvector 0.8.0 in isolated loopback test DB reused
  from stage 12; Alembic upgrade through 0004 executed and ready probe passed.
- New targeted suite: **10/10**, 32.501 s, including 8 database tests and 2 free
  gate tests. Concurrent 6 reservations with budget for two -> 2 accepted,
  4 rejected; known settlement restores only unused reservation. Durable
  duplicate run/call, zero budget before transport, separate accounts,
  abandoned call, uncertain HTTP/usage, cancellation, observed overrun,
  embedding validation and real LangGraph/FastAPI path tested.
- Full backend regression: **119/119 passed, 0 skipped, 0 failures** (199.137 s), all DB, genuine LangGraph and MCP protocol tests executed.
- After tightening existing embedding adapter constructor: retrieval and
  free-mode targeted rerun **19/19** (10.593 s). The full regression had
  already imported the earlier version; this rerun verifies the final gate.
- Joint graph + PostgreSQL + simulated HTTP decision sequence: invoice tool,
  invalid fact reference, corrected answer 120000.00 RUB, 3 simulated requests,
  300 input + 75 output fixture tokens; synthetic spend 0.000450000 USD,
  actual spend 0.00. Same-key replay no extra calls; fresh app returns 409;
  prohibited payment question produces 0 fixture calls.
- Frontend **15/15** (4 files), 30.23 s; TypeScript + Vite production build
  succeeded. First concurrent run timed out in an existing long workflow
  test at 5 s (it took 5.223 s), not an assertion failure. Raised only that
  test's boundary to 15 s and reran all tests; all passed. New budget display
  test verifies closed gate, $0 actual and separate artificial values.
- Real HTTP smoke test passed: built Vite proxy + direct FastAPI, exact asset
  hashes, upload, manual review, sources, all 23 golden summary fields,
  retrieval and assistant/refusal, metrics and closed budget endpoint.
  Stage 11 real Chromium retained; stage 13 updates browser test but does not
  rerun Chromium (no working browser binary in this test environment).
- uv lock --check, compileall, git diff --check verified. No new Python/npm
  dependencies. Actual Docker image / CI / Mac mini not executed.

## Remaining gates and next step
This is not yet an actual LLM assistant. Fixture transport proves interface,
cost-control and tool workflow, not model accuracy/quality, real usage/prices
or real provider semantics. Byte count + overhead reserve is a fixture proxy,
not a production tokenizer guarantee. No paid authorization, no production
reconciliation tooling, no real budget reset/refund, no authentication or
tenant isolation, no production deployment. Public source demo only synthetic
documents; holdout eval still needed. No browser E2E rerun for stage 13.
Next: explore a small free local model on the Mac (measure memory, latency,
schema adherence and financial correctness), then finish portfolio/demo.
Actual paid API remains disabled unless the owner later explicitly changes
the free-only instruction.
