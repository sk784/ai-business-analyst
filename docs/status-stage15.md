# Stage 15 — quality, safety and hybrid search (0.10.0)

Date: 2026-12-29. Stage 14 was the comparison baseline. No paid API calls.

## Acceptance and results
- Actual local Qwen3 1.7B chat planner with LangGraph and a synthetic
  in-memory fixture: fixed public-development questions, exact structured
  checks and source coverage. All amounts from domain tools.
- Baseline / post-change same 10 questions: status 9/10 -> 10/10; facts
  8/10 -> 10/10; all required references 10/10 -> 10/10 (14/14);
  joint pass 8/10 -> 10/10; extra actions 6 -> 0; model requests 15 -> 8;
  median 7764.97 -> 2339.70 ms (~69.9% lower).
- Additional 15 public-development questions: joint 15/15, 28/28
  required references, 0 extra actions, 15 model requests, median 2586.84 ms.
  Across the two post-change runs: 25/25 joint, 42/42 required references.
  Extended run includes minor duplicate-warning and search refinements;
  neither changes the paired cases' evaluated facts.
- Learned Qwen3-Embedding-0.6B, 1024 dimensions, actual pgvector,
  four PDFs / eight chunks. Six fixed scoped public development queries:
  final semantic vs hybrid first hit 5/6 -> 6/6, micro recall@1
  5/7 -> 6/7, recall@3 both 7/7, MRR .9167 -> 1.0.
  First hybrid experiment did not improve overall metrics: one corrected
  query and one regression. Refined fallback-only expansion then improved.
  Reused existing vector index (zero insertions).
- Explicit unknown/conflicting scope fails closed; forbidden writes refused;
  false monetary instructions cannot change trusted results. Unsupported
  penalty calculation and banking-day terms remain unknown/partial.
- Backend regression 131/131, no skips, 50.030 seconds (native PostgreSQL,
  pgvector, LangGraph; MCP stdio integration PASS). Frontend 16/16, 4 test
  files, TypeScript/Vite production build passed. UI tests use simulated API.
- Raw results: [paired baseline](eval-results/stage15-paired-baseline.json),
  [paired improved](eval-results/stage15-paired-improved.json),
  [extended](eval-results/stage15-extended.json),
  [initial hybrid](eval-results/stage15-hybrid-initial.json),
  [final hybrid](eval-results/stage15-hybrid-final.json).

## Remaining
Public development data is not an unseen holdout. Structured checks are not
full natural-language or legal accuracy. Model CPU latency is a local
experiment, not a normal production SLA. Mac mini 8GB resource/performance,
Docker, GitHub-hosted CI and browser E2E not run here. No production auth,
tenant isolation, OCR or public deployment. Assistant's contract search
still lexical; explicit document hybrid search is separate. No real customer
data or commercial validation. Continue with Mac setup, independent holdout,
public-safe GitHub/demo and interview walkthrough rather than adding frameworks.
