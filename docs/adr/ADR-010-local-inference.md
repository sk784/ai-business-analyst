# ADR-010: opt-in free local models, scoped selection

## Context

The owner requests zero external API charges and a Mac mini with 8 GB RAM. Prior stages already verified a deterministic audit, scoped source citations, LangGraph, PostgreSQL/pgvector and a closed paid budget gate. We need actual model inference, not a new test double. We do not claim a small model can replace a financial analyst.

## Decision

- Explicit (default false) LOCAL_PLANNER and LOCAL_EMBEDDINGS switches. Fixed loopback endpoints 8085 and 8086, no configured external URL, no credentials, no proxy or redirects; no paid fallback. No automated model downloads on startup. Use llama.cpp b13800, pinned SHA-256 weights from Ollama's public model registry: Qwen3 1.7B and Qwen3-Embedding 0.6B. This is local inference even though initially downloading software requires internet.
- LLM selects the index of a bounded read-only action menu using JSON-schema constrained decoding. The backend builds arguments from question literals and scope, tools enforce scope and validate types, workflow uses the existing LangGraph graph. Up to two distinct tools in local mode; status and citations are derived from trusted blocks. No amounts, source contents, or raw report rows enter the model prompt. Unsupported prompts and invalid actions fail closed where detectable; a valid but irrelevant selection is still possible.
- Semantic document search uses a separate 1024-dimensional model and query instruction, exact cosine with pgvector. Migration 0005 preserves historical 1536-dimensional vectors, validates stored size and isolates cache by model/version/dimension. No implicit semantic indexing; explicitly select index and search from Documents UI. Agent's contract tool still performs scoped lexical retrieval. This separates planner quality from embedding quality.
- Local calls record observed token usage, request count, wall time and $0 external API fee (not electricity/total cost). Unknown usage remains unknown. Durable simulated budget remains available only in its separate mode; paid gate remains closed.
- No production credentials or sensitive corporate docs in this prototype. Local server has no auth and is loopback-only, not a security boundary against other local software. One local instance/worker; do not expose ports.

## Alternatives

- Cloud free tier: rejected; variable limits, no guarantee of zero charges, transmits data.
- Larger 4B+ LLM: deferred until on-device RAM and latency are measured.
- Tool schemas with verbose generated arguments: avoided on small CPU model; app constructs bounded options, model makes semantic choice. This is a constrained planner/structured output—not provider-native free-form tool calling.
- Replace all existing vector dimensions: rejected; preserve historical cache, fail downgrade if 1024-dimensional rows remain.
- Enable semantic search automatically inside assistant: deferred until indexing readiness and retrieval quality are evaluated.

## Verification

See stage 14 verification; distinguish actual Linux model results, mock boundary tests, public development eval and untested Mac acceleration.
