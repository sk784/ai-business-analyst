# Stage 14 — opt-in local inference (0.9.0)
Date: 2026-12-29. No paid APIs or public repository publication.

## Implementation
- Pinned llama.cpp b13800, Qwen3 1.7B chat and Qwen3-Embedding 0.6B, SHA-256 verified downloads. Models are not included in Git.
- Explicit independent local planner/embedding flags; default offline. Fixed loopback endpoints, no proxy, no redirects, no credentials, no outbound model fallback. Unknown and invalid model outputs are not silently substituted.
- Constrained local structured output (integer action selection), Python constructs read-only typed tool inputs, explicit ID and revision scope enforced, maximum two tools in local mode. Existing LangGraph engine executes results; amounts/quotes come from trusted code, not generated prose. Tokens and actual call count visible. Paid budget gate remains closed.
- Migration 0005 allows 1024 and 1536 dimensions with validation. Cache isolation by provider/model/size/revision; semantic search returns actual ranked source chunks. New frontend index and mode selection, local planner label, token telemetry. Agent source retrieval still lexical.
- Opt-in setup script supports pinned Apple Silicon and Linux x86_64 release binaries; no automatic download. Mac Metal acceleration optional, not verified. Native backend required for fixed loopback model servers.

## Verification approach
- Actual local Linux llama.cpp CPU model calls, no external inference. Actual native PG17 + pgvector, not SQLite or fake database.
- Public dev cases selected in eval_local.py before running. See docs/eval-results/stage14-local.json: observed status, source coverage, model usage and timing per case. This small public-dev sample does **not** certify semantic correctness, production performance or holdout quality.
- Embedding retrieval query for C-002 returns two pages scoped to that document; page 2 (direct payment source) ranked second. No automatic acceptance based on similarity, no claim of perfect ranking.
- Full regression and UI test results in final verification report.

## Limitations
CPU latency is significant; Mac 8GB simultaneous usage and acceleration unmeasured. Models only see question and short action menu, not raw source text. Planner may choose irrelevant valid actions; lexical/semantic ranking are distinct user-visible modes. Inputs are synthetic; no auth, multi-tenancy, OCR, automatic contract term extraction or production deployment. No GitHub push or live paid model.

## Verified regression (repeated after environment reset)
- Backend: **124/124 passed**, zero skipped/failures, 101.657 s; fresh native PostgreSQL 17.12 + pgvector 0.8.0, Alembic migrations through 0005, actual LangGraph and stdio MCP. Mixed 1024/1536-dimensional vector cache and SQL CHECK constraint verified. Offline-only pass: 111 passed, 13 DB integration tests skipped.
- Frontend: **16/16 passed**, four test files; TypeScript/Vite production build passed. UI tests mock HTTP; local model/DB path verified separately, not via Chromium.
- Actual local model eval: three public-dev questions, 3/3 statuses + required evidence; 6 chat requests, 584 input and 12 output tokens, median 42.02 seconds. D01 returned an unnecessary finding. Zero external API fees. Indexing 2 real 1024-d chunks in 47.49 s, cached rerun inserts zero; actual semantic query 7.11 s, relevant payment page ranked second.
- Linux pinned runtime and both GGUF hashes verified by setup script; compileall, uv lock --check, shell syntax and git diff --check passed. Mac 8GB, Docker, GitHub-hosted CI and browser E2E not executed at this stage.
