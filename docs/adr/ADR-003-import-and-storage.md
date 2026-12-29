# ADR-003 — source import, review, revisions and persistence
Date: 2026-12-29. Status: implemented; database execution pending.

## Decision
- Separate byte parsing (CSV/XLSX/PDF), human review, domain calculations, repository storage and HTTP. Store original bytes + SHA-256, role and display name. Reference each physical CSV record/line, Excel sheet/row, PDF page by revision-scoped UUID. Preserve equal duplicate physical rows so evidence survives deduplication.
- Strict templates, UTF-8 CSV, one named sheet in XLSX; formula/error/external-link and bounded ZIP checks. PDF text only (no OCR). Reject corrupted/unsupported files. Limits: 10 MiB/file, 50 MiB/package, max 20 PDFs, max 30 pages/PDF, 1 MiB extracted text/PDF, 5000 data rows/register.
- Import creates DRAFT; filenames are hints only. Confirm identity and term through explicit human action with quote actually present on a scoped page. This is provenance validation, not semantic extraction or proof the human selected the correct clause. Review of unsupported terms never fabricates dates.
- Content fingerprint includes role + hash; filename/order does not affect identity, first import name is retained. Forced copy has a separate UUID and requires idempotency key; same key with different payload conflicts. Revision number and optimistic version are separate concepts.
- Seal freezes revision through application API; report parameters and rules version determine unique run. Original source/evidence, typed physical rows and contracts are relational; report JSONB keeps exact serialized deterministic result. No duplicated materialized aggregates until needed.
- PostgreSQL uses explicit transactions and row locks; read consistent snapshots using repeatable-read. Local volatile memory adapter supports the same API without dependency on DB. Never silently fall back if DB_REQUIRED=true.
- Parsing and calculation use a bounded thread offload to avoid blocking async request processing. Actual PostgreSQL connection per operation rather than an unmeasured complex pool; revisable after load tests.

## Consequences / limits
- No public auth, tenant isolation, upload sandbox, global resource quotas, OCR, retention policy or complete malicious-input protection. Use only synthetic trusted local inputs. Full document bytes currently loaded during revision lookup; replace with metadata projection and/ or object storage if scale requires. DB immutability applies to service API, not an administrator's direct SQL.
- PostgreSQL schema and adapter are code only until migration, integration and restart tests run on real DB. CI definition includes a service job but has not run remotely.
- No LLM/embeddings or vector storage used yet. Pages are evidence, not retrieval chunks. RAG will add chunk IDs referencing existing pages. No need for background worker or separate microservices at current scale.
