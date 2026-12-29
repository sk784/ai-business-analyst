# Interview notes — AI Business Analyst
Updated 2026-12-29, checkpoint 0.6.0. Distinguish verified local prototype from unexecuted integrations.

- Why tools instead of asking LLM to calculate money? Decimal engine produces frozen report. Planner selects a typed tool and server-issued fact reference; backend renders numbers directly, no monetary field from model.
- Tool calling vs structured output? The first asks host to execute named typed function; the second constrains decision/answer plan shape. Neither guarantees semantic correctness. Backend checks args/IDs.
- Why LangGraph? Explicit state + branches/loops + termination. Same plan/tool/validate functions run in tested reference engine; genuine StateGraph adapter written, but optional package absent here.
- How prevent invented references? Per-run opaque fact IDs, matching template, evidence from sealed revision. Prevents forged source IDs and user-provided monetary fields in supported plan schema, not necessarily model choice relevance.
- Can the assistant modify financial data? No write tools. Server report-bound context and exact ID filters. Refusal regex is not a production security boundary; still need auth, tenancy and sandbox.
- Unknown vs zero? Unsupported/unknown due amount null; potential duplicates not established loss. Same ID repeated physical rows remain evidence, counted once.
- Why limit calls? Four tool attempts, five planner turns, one correction and timeouts stop loops. This does not replace durable paid budget control.
- What does 42/42 mean? Required logical references covered on known public questions after refinement. Status matching 25/25, not real LLM or holdout answer accuracy. Local tests verified; actual PostgreSQL and LangGraph tests skipped.


## Stage 10: real MCP and observability

- MCP vs tool calling vs LangGraph? Tool calling is the model asking a host to execute a named function. MCP is a standardized client/server way to discover and invoke tools; the MCP server need not contain a model. LangGraph coordinates the workflow (nodes, decisions, loops). Our real SDK MCP client invokes the backend tools without any model. The actual LangGraph run remains unverified.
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
