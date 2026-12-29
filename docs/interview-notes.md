# Interview notes — AI Business Analyst
Updated 2026-12-29, checkpoint 0.7.0. Distinguish verified local prototype from unexecuted integrations.

- Why tools instead of asking LLM to calculate money? Decimal engine produces frozen report. Planner selects a typed tool and server-issued fact reference; backend renders numbers directly, no monetary field from model.
- Tool calling vs structured output? The first asks host to execute named typed function; the second constrains decision/answer plan shape. Neither guarantees semantic correctness. Backend checks args/IDs.
- Why LangGraph? Explicit state + branches/loops + termination. Same plan/tool/validate functions run in tested reference engine; genuine StateGraph adapter now executed and compared against reference (stage 12).
- How prevent invented references? Per-run opaque fact IDs, matching template, evidence from sealed revision. Prevents forged source IDs and user-provided monetary fields in supported plan schema, not necessarily model choice relevance.
- Can the assistant modify financial data? No write tools. Server report-bound context and exact ID filters. Refusal regex is not a production security boundary; still need auth, tenancy and sandbox.
- Unknown vs zero? Unsupported/unknown due amount null; potential duplicates not established loss. Same ID repeated physical rows remain evidence, counted once.
- Why limit calls? Four tool attempts, five planner turns, one correction and timeouts stop loops. This does not replace durable paid budget control.
- What does 42/42 mean? Required logical references covered on known public questions after refinement. Status matching 25/25, not real LLM or holdout answer accuracy. Local tests verified; real PostgreSQL and LangGraph tests additionally passed at stage 12.


## Stage 10: real MCP and observability

- MCP vs tool calling vs LangGraph? Tool calling is the model asking a host to execute a named function. MCP is a standardized client/server way to discover and invoke tools; the MCP server need not contain a model. LangGraph coordinates the workflow (nodes, decisions, loops). Our real SDK MCP client invokes the backend tools without any model. The actual LangGraph run was verified at stage 12.
- Why separate stdio adapter? One calculation engine, no duplicate financial logic or database; two local processes share results via FastAPI. It also works with volatile report storage. The MCP process is launched by the client and communicates over stdin/stdout; it does not expose a TCP listener.
- Why fixed report context? A caller cannot override the report ID or choose a URL, method, SQL or write action. Same Pydantic schemas for internal, HTTP and MCP tools. Metadata is pinned after the first successful call. Still need authorization before multi-user deployment; read-only annotations describe intent, they are not access control.
- Structured content? MCP's output includes validated JSON fact blocks and exact evidence references; null stays null. Separate protocol tests against real Uvicorn confirm 120000.00 overdue, cannot widen scope or call payment tools. Backend remains trusted calculation source.
- Observability? Counters for actual executions and errors, completed assistant statuses, replay/busy counts, rolling latency per fixed tool label. p95 is the nearest-rank latency among the last 128 samples, not a performance SLA. No queries or IDs used as metric labels. Reset on restart; separate process instances not aggregated. No cost telemetry for a model we never called.


## Stage 11: web application

- Why React and TypeScript? A typed presentation layer for staged imports,
  document review, report and assistant. React state tracks the selected
  immutable revision and report. TypeScript checks compile-time API shapes,
  not every runtime JSON response; backend remains authoritative.
- Why same origin? Vite local proxy in development and FastAPI static files in
  the prebuilt demo keep URLs relative. No broad CORS, no separate production
  frontend container yet. Browser sends actual multipart uploads to FastAPI.
- How is money rendered? Decimal values arrive as decimal strings. Group digits
  directly for display; avoid Number conversion/rounding and browser-based
  financial logic. Unknown null remains unknown; not zero.
- How avoid stale contract edits? PUT contains expected_version. Backend rejects
  stale data and invalid exact citations, UI offers refresh. A seal is explicit.
  New scope clears previous report and chat. A response whose IDs differ is
  rejected; runtime endpoint checks remain the security boundary.
- Testing pyramid: 14 frontend cases (format, HTTP transport, React DOM with
  simulated API) + HTTP smoke against real Vite+FastAPI + real Chromium E2E through
  built frontend. The browser test verifies actual user interactions and server
  responses. No Mac performance claims or production tenancy/auth.

## Stage 12: genuine integrations and reproducibility

- PostgreSQL vs SQLite? PostgreSQL gives concurrent transactions, constraints,
  row locks and an extensible SQL engine. Here a transactional import is atomic,
  duplicate concurrent imports converge, and report/source rows survive a new
  connection. We do not claim production throughput; current adapter opens
  short-lived asyncpg connections, not a configured connection pool.
- pgvector? A PostgreSQL extension with a vector type and distance operators.
  We use scoped exact cosine search, not HNSW. Cosine compares direction,
  not currency amount. SQL ranking matched an independent Python implementation
  on the same deterministic test vectors. Real model embeddings are a different
  verification gate; a hash-vector test does not prove semantic accuracy.
- Why Alembic? Ordered schema migrations make the schema reproducible.
  Readiness checks both extension and exact migration revision. Migration is a
  separate command/service; never silently create or alter schema on requests.
- Why LangGraph instead of a simple loop? StateGraph explicitly defines plan,
  tool and validate nodes, and routes based on the state. Bounded loops,
  controlled corrections, and guardrails are shared between real graph and
  reference; tests verify parity and failure paths. No autonomous write tools,
  no checkpoint persistence or external tracing. LangGraph is not an LLM.
- Why lock dependencies? pyproject pins the intended direct packages; uv.lock
  resolves transitive packages and wheel hashes. CI and container use
  --locked; if metadata and lock disagree, the build fails rather than resolving
  a different environment. Node already uses npm ci/package-lock.json.
- Does PostgreSQL make the assistant history durable? No. The financial data
  and report are durable, but run registry, replay keys and metrics are local
  process memory. A separate durable cost-control design must precede live
  providers. The database tests used native PostgreSQL 17.12 and pgvector
  0.8.0, not the proposed Docker image or an actual Mac.

## Stage 13 — budget, idempotency and model transport

- **Reservation vs settlement**: before a provider request we commit a worst-case
  simulated charge in PostgreSQL (integer nanodollars, no floating point
  currency); after response we settle validated token usage. The budget check
  locks the account row so two processes cannot both consume the same balance.
  No SQL lock is held during HTTP. Real-provider tokenizer/rates not verified.
- **Uncertain outcome**: a timeout or crash doesn't prove a provider never
  processed the request. Keep the reservation; if failure is observed,
  block further calls until reconciliation; never blindly retry or refund it.
  Known overrun is recorded honestly and blocks the account.
- **Idempotency**: stable request identity is persisted before work. Same
  key replays while answer cache lives; across process restart return 409,
  not a duplicate model call. A different key is a new operation. This is not
  exactly-once external execution, and response persistence remains future work.
- **MockTransport vs actual LLM**: HTTP-shaped test responses verify decision
  parsing, accounting and integration with real LangGraph and SQL, not
  model reasoning quality or prices. App stays offline by default; no actual
  token charges. User's preference is zero paid spend.

## Stage 14 — local inference (talking points)
- What changes versus a rule-based assistant? A learned model chooses the next allowed action based on the question. It produces a schema-constrained integer, not unrestricted SQL, arguments or money. Python maps that integer to a typed tool call and verifies the scope. LangGraph manages the transitions; rendering is deterministic.
- Why not ask LLM to calculate? Monetary rounding, cutoff dates and duplicate detection must be reproducible, unit tested, and explainable. Decimal + explicit domain rules remain the source of truth.
- What is an embedding? A numeric representation of a text fragment; similar meanings tend to have similar vectors. Local Qwen3-Embedding provides 1024 values. pgvector sorts by cosine distance within the revision/document/model scope; rank is not proof of legal relevance. Index and query are model-version matched.
- Why not HNSW? We have small bounded corpora; exact cosine is easier to verify. Approximate indexing needs scale benchmarks and recall measurements first.
- How do you control costs? Local requests have zero paid API fee, but hardware/electricity/time are costs. Local runtime is explicit, fixed to loopback. Token counts and latency are observed. Real paid provider disabled; separate simulation tests budgeting.
- Structured output vs native tool calling: constrained selection is our application-level tool calling approach; we did not use model-provider native function calling. It suits a tiny model and reduces generation latency. The tradeoff is a narrow action menu.
- Observed evidence: public-dev quality results in stage14-local.json. Explain misses and irrelevant actions instead of calling three questions a production benchmark. Native Mac runtime not yet verified.

## Stage 15 — quality and hybrid retrieval
- **Evals:** make a fixed set of questions, specify expected status, factual
  fields, source IDs and acceptable tools, then run both implementations.
  A citation or an attractive answer alone does not prove correctness.
  Development data is for tuning, unseen holdout is for evaluation.
- **Hybrid search:** lexical search matches words, embeddings match semantic
  similarity. Reciprocal rank fusion combines positions, not incompatible
  raw scores. Example: rank 1 in both lists gets 2/21; a hit in one list
  alone gets 1/21. Actual measured six-query result is promising, not general.
- **Guardrails:** the model chooses an allowed action, not arbitrary SQL or
  money. Backend validates ID and scope and directly rejects mutations.
  Like a strongly typed event in Flutter, the selected action is mapped to
  a validated handler; unlike Bloc, LangGraph controls workflow execution.
- **Trade-off:** fewer model passes cut cost and latency but narrow behavior.
  Treat unknown as unknown and possible duplicate as suspicion. A second
  model is not needed to render reproducible numbers.
