# ADR-006: MCP as a report-bound stdio adapter

Date: 2026-12-29 | Accepted for local synthetic MVP.

**Context.** Reuse the same read-only financial tools for a host that understands
MCP; preserve deterministic calculations, report and revision scope, and minimal
memory footprint.

**Decision.** Optional official Python MCP SDK 1.29.0. Low-level stdio server and
SDK client. Five tools listed with the canonical Pydantic argument schema and
validated structured result. Operator selects a report UUID at process launch;
the host cannot override it. Forward only fixed POST tool routes to the running
loopback FastAPI backend. No second database or domain calculation, no direct
SQL, no new model, no remote transport. Validate envelope, fact templates and
immutable revision/date properties. Reject redirects, extra arguments, unknown
tools, oversize response and timeout; bounded single active call, no retries.
Protocol errors return generic safe codes.

**Alternatives.** Separate MCP server with its own DB/repository duplicates
configuration and breaks volatile memory mode. In-process MCP HTTP endpoint
adds a remote surface and lifecycle/auth complexity. The bridge uses one
extra process and local HTTP roundtrip but isolates protocol dependencies.

**Consequences.** MCP annotations are descriptive, not ACLs. Backend is the trusted
authority; the bridge does not recalculate or independently authenticate source
content. Only local operator plus synthetic data are supported. External clients
may relay source text to their own model. No auth/tenancy/production remote use.

**Validation.** Real ClientSession -> stdio subprocess -> Uvicorn -> existing
facade, including actual import/report, five tools, structuredContent, evidence
resolution, negative calls, no fallback, unchanged report. Unit tests cover
scope/malformed output, deadline, response size, concurrency and redaction.
CI job checks actual SDK availability, then executes protocol integration.

**Revisit.** Only after actual multi-user demand, auth, consent and data-retention
model; consider MCP Streamable HTTP then, not before.
