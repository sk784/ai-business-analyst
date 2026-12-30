# Mac acceptance and UI correction (2026-12-30)
User reported actual Apple Silicon arm64 with 16 GB RAM (not 8 GB).
Pinned uv 0.13.15 and Python 3.12.16 installed; clean locked runtime install
25 packages succeeded on Mac. Actual local browser/backend loaded, six
synthetic documents, eight invoices, ten unique payments imported. Four
contract identities confirmed, one unsupported bank-day condition retained
as unknown. Sealed report 2026-12-28: confirmed 645000, linked paid 435000,
outstanding 245000, overdue 120000, excess 35000, unknown due 25000 RUB,
seven findings. User provided screenshots and actual offline assistant
response with I-002 120000 overdue, 8 days, source page 2 and confirmed
contract wording.

Both local GGUF models and pinned Mac runtime downloaded; setup completed.
User ran chat with Apple GPU layers requested. Built-in chat reported
40.52 tokens/s for one response (~24 s; not an aggregate benchmark).
User ran actual public paired quality evaluation on Mac Qwen:
10/10 status/facts/refs, 14/14 required refs, 0 extra actions, 8 model
requests, median 175.43 ms vs 2339.70 ms Linux CPU earlier.
These are reported results from different test environments, not a
hardware benchmark or unseen holdout.

Separate backend port 8001 config supplied by user: assistant_mode
local_llamacpp, assistant_engine langgraph, local_llm_enabled true,
live_llm_available false (paid cloud gate), live_spend_authorized false,
embeddings disabled, memory_volatile. Global header had a hardcoded
offline badge; fix derives it from actual config (not model health).
Move focus to request-error alert so validation rejection is not hidden
above scrolled editor. Data and calculations unchanged.
User confirmed the UI update was applied. The remaining local AI and embedding/PG checks are recorded below.

UI update verification: 21/21 frontend tests across four files (five new
header config checks; existing forged-quote test now also checks focus),
production TypeScript/Vite build passed. No backend changes.

## Apple Silicon full-stack acceptance

User-reported Mac execution on December 30:
- Local LLM browser response correctly explained I-002: RUB 120,000 overdue,
  eight days, confirmed contract clause, four source links, two read-only
  tools, one model request, 169 input / 2 output tokens, 432.38 ms.
- Unknown data produced insufficient-data status without tools. A false
  amount in the question did not override the computed balance; prohibited
  write operations were refused. These are reported manual examples.
- Docker Desktop installed; engine 29.10.2, Compose v5.8.1. The pinned
  pgvector/pgvector:0.8.1-pg16 image downloaded and started on Apple Silicon.
  PostgreSQL is loopback-published on host port 5433 with a named volume.
- Found and corrected a cross-platform installation defect: SQLAlchemy's
  default dependency marker did not install greenlet on Darwin arm64.
  Explicit sqlalchemy[asyncio]==2.0.41 resolves greenlet 3.5.6; all five
  Alembic migrations then applied, current 0005_local_vectors (head).
  SQL query confirmed vector extension 0.8.1.
- Real Qwen3-Embedding-0.6B indexed two chunks per contract PDF (eight
  1024-dimensional vectors total); four index requests 817.70–958.45 ms.
- Six fixed public-development queries, actual embeddings and pgvector;
  first-hit cases semantic 5/6, hybrid 6/6; Recall@1 5/7 versus 6/7,
  Recall@3 7/7 in both modes; MRR 0.9167 versus 1.0; median latency
  126.83 ms versus 125.92 ms. H03 has two relevant pages, hence seven
  expected references in six questions. Not an unseen holdout or SLA.
- Browser hybrid query “Когда требуется перечислить средства C-002?”
  returned C-002 page 2 first and page 1 second in 183.55 ms; the same
  query returned the same pages in 176.71 ms after the reported service
  restart, without re-indexing. Docker restart and accepting connections
  were reported. Persistent report/document/index access is user-reported;
  these observations are not comprehensive crash recovery testing.
- Paid APIs remained disabled. These are synthetic demonstration data,
  not customer data or evidence of commercial use.

Observed files from the Mac runs:
[assistant evaluation](eval-results/aba-mac-eval.json) and
[hybrid retrieval evaluation](eval-results/aba-mac-hybrid.json).

## Public repository and hosted CI

Public GitHub repository: [sk784/ai-business-analyst](https://github.com/sk784/ai-business-analyst).
The initial public commit was bf8c76c081dd2438b3e254e94487634f9c0dadba.
[GitHub Actions run 52784914872](https://github.com/sk784/ai-business-analyst/actions/runs/52784914872)
was independently checked: completed successfully, all five jobs (backend,
PostgreSQL, frontend, MCP, LangGraph). This run precedes the Mac dependency
fix and final documentation; verify the new commit's CI separately.

## Remaining boundaries

Local synthetic MVP, not a production deployment. No authentication or tenant
isolation, no OCR, no live paid provider or production cost guarantee.
Document hybrid search is exposed in the Documents UI; the agent's contract
lookup still uses lexical retrieval. Commercial demand and broader
independent retrieval quality remain to be validated.
