# ADR-001: executable foundation and pure domain first
Status: accepted for day 1–2, 2026-12-28.
Context: 8 GB development machine; financial rules must be tested independently before DB and LLM integration.
Decision: Python 3.12 pure immutable dataclasses/Decimal/date, FastAPI app factory. PostgreSQL/pgvector via Compose and Alembic baseline. Use stdlib unittest now (pytest-compatible test classes), because pytest/package index unavailable in verification environment. Preserve direct version pins, generate actual lock when resolver available. Explicit offline health, no fake database.
Alternatives: SQLite shortcut or app-coupled calculations; rejected because they obscure target relational infrastructure and deterministic behavior. No npm/frontend dependencies until UI phase.
Consequences: domain CLI works without packages/DB, HTTP independently testable; real DB/migration/lock must still be executed. Revisit when Docker/package index available.
