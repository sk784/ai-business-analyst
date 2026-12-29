# ADR-011 — Scoped local actions and hybrid retrieval
Status: accepted for MVP (2026-12-29).

## Context
Stage 14 made learned local inference available but allowed unrelated actions
and missed requested contract conditions. The tiny model is expensive in
CPU time relative to rule-based validation. Dense search missed some exact
contract wording. We need measurable improvements, not another framework.

## Decision
- Capture the public development baseline with actual local chat inference.
  Evaluate status, required structured facts, required source IDs and extra
  calls; keep the original offline/domain tests. Do not tune against holdout.
- Validate explicit entity IDs and conflicting scope before running the
  model; reject mutations. A constrained integer selects one typed action.
  Only narrowly requested follow-up tools are added by trusted code.
  Financial data, amounts and citations remain deterministic.
- Add explicit hybrid document search: scoped lexical and exact cosine
  top-20, RRF with k=20, deterministic ties (lexical first). When original
  lexical matches are absent, expand supported payment-term synonyms.
  Limit candidate and result sizes. Require a complete scoped index.
- Explicitly mark potential duplicates as findings, not established loss;
  do not compute unsupported penalties or bank-day deadlines.
- Durably record baseline, first failed hybrid variant, revised variant and
  independent-of-runtime assertions in the development suite.

## Alternatives and consequences
Native function calling and repeated model reasoning are more general, but
not necessary for this constrained read-only MVP. Rule-based intent guards
are narrow and need testing of paraphrases. Full reranking/HNSW adds resource
and complexity; exact cosine and RRF are sufficient for eight test chunks.
No raw addition of incomparable cosine/lexical scores. Hybrid is an explicit
document search path, not yet the assistant contract tool. Public development
metrics may be optimistic; holdout, Mac measurements and real user validation
remain required.
