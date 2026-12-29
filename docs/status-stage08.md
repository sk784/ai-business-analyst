# Stage 08 — retrieval foundation (0.3.0)
Date: 2026-12-29. Local Git, not published.

## Executed
- Final local unittest: 77 total, 74 passed, 3 real PostgreSQL integration tests skipped. Compileall and Git whitespace checks passed.
- Source chunks from actual imported PDF page text with deterministic ID, offsets, document hash, page evidence ID and fragment hash. 8 chunks for the 8-page public case; longer page, overlap, empty text tests.
- Real lexical API and exact ID scoping. Unknown/conflicting ID, cross-revision document, mismatched supplier, missing PDF, unrelated query, manual verification overrides filename; no financial status or version mutated by retrieval.
- Mock-only vector mode: deterministic test fixture, exact cosine, indexing cache, concurrent index requests, separate model namespaces, two-batch failure (no partial index), invalid vector/response and source-scope test. HTTP contract adapter checked with httpx.MockTransport against documented shape, including reversed response indexes and error redaction.
- Public evaluation: 10 questions with required document evidence, 11 required pages; see docs/eval-results/stage08-public-retrieval.json. Raw lexical recall@1 5/11 (45.45%), recall@3 and @5 7/11 (63.64%), all required refs in 6/10 cases at k=5. Explicit non-LLM term expansion (append "срок оплаты подтвержденного счета") recall@1 8/11 (72.73%), recall@3 and @5 11/11, all required refs 10/10 at k=5. Unknown C-999 returned no hits. This is a developer test set, not holdout, no generated answers, no semantic model quality. Raw misses are legitimate NO_MATCH, not guessed answers. The term expansion is evaluated separately, not silently applied to all real API requests. Median application retrieval duration from this small sample ~1 ms, no p95 or Mac claim.
- Real TCP Uvicorn test: upload → C-002 search → page 2 evidence lookup with exact offsets and hash; nonexistent C-999 gives NO_MATCH, semantic request 503; original Stage07 full report flow still passes, all 23 totals unchanged. Whole multi-request scenario observed 0.706 seconds in Linux verification environment, not a latency benchmark.
- No paid external request or holdout use. No expected results read in runtime code.

## Pending gates
- PostgreSQL/pgvector adapter and migration 0003, new opt-in vector integration test with fresh connection, model-scope and Python cosine comparison. Docker/Postgres/asyncpg/SQLAlchemy unavailable here; 3 real integration tests skipped. CI build, migration and Mac ARM64 still not executed.
- No live provider activation until explicit owner approval and durable usage budget. No real language-model extraction, generation, tool calling, answer evaluation or live model cost/latency. Default lexical returns actual quoted source fragments, not answers; semantic and proposal 503.
- No auth, tenant isolation, hostile file sandbox, OCR, UI or production deployment. Memory mode loses vectors and source data on restart. Full dependency lock pending.
- Next: implement read-only tool facade and structured/validated agent workflow; real DB and provider smoke are separate acceptance gates.
