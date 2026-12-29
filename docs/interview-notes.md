# Interview notes — AI Business Analyst
Updated 2026-12-29, checkpoint 0.4.0. Distinguish verified local prototype from unexecuted integrations.

- Why tools instead of asking LLM to calculate money? Decimal engine produces frozen report. Planner selects a typed tool and server-issued fact reference; backend renders numbers directly, no monetary field from model.
- Tool calling vs structured output? The first asks host to execute named typed function; the second constrains decision/answer plan shape. Neither guarantees semantic correctness. Backend checks args/IDs.
- Why LangGraph? Explicit state + branches/loops + termination. Same plan/tool/validate functions run in tested reference engine; genuine StateGraph adapter written, but optional package absent here.
- How prevent invented references? Per-run opaque fact IDs, matching template, evidence from sealed revision. Prevents forged source IDs and user-provided monetary fields in supported plan schema, not necessarily model choice relevance.
- Can the assistant modify financial data? No write tools. Server report-bound context and exact ID filters. Refusal regex is not a production security boundary; still need auth, tenancy and sandbox.
- Unknown vs zero? Unsupported/unknown due amount null; potential duplicates not established loss. Same ID repeated physical rows remain evidence, counted once.
- Why limit calls? Four tool attempts, five planner turns, one correction and timeouts stop loops. This does not replace durable paid budget control.
- What does 42/42 mean? Required logical references covered on known public questions after refinement. Status matching 25/25, not real LLM or holdout answer accuracy. Local tests verified; actual PostgreSQL and LangGraph tests skipped.
