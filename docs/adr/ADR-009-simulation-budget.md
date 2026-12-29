# ADR-009 — Durable simulation-only model budget
Date: 2026-12-29. Status: accepted.

## Context
The owner explicitly requests free development. Stage 12 has real database
and graph but process-local run history, no durable accounting, no paid
provider approval and no live model quality evidence. We must test the
plumbing without spending money or pretending fixture answers are model
answers.

## Decision
- Real paid-provider gate remains closed in every runtime configuration.
  Default offline_rules remains free. Explicit developer-injected
  SimulatedPlanner accepts exactly SimulatedModelClient and exactly
  httpx.MockTransport; fixed model.invalid, no key/credentials. No public
  API enables simulation or provisions accounts. Existing embedding HTTP
  adapter also rejects non-mock transport at construction. Test code injection is
  trusted developer code, not a security sandbox.
- Migration 0004 creates simulation-only accounts and durable run/call
  claims. The repository locks the account row during each write; no
  network I/O inside the SQL transaction. Amounts in integer nanodollars
  (1 USD = 10^9 nanos); fixture rates 1000/2000 nanos per input/output
  token, arbitrary, not market pricing. Rate snapshot stored with call.
- Reserve the bounded fixture payload size + 512 and configured max output
  before transport. Commit before sending. Settle cost from validated
  usage BEFORE accepting model content; false references can require
  correction and therefore another separately reserved fixture request.
- Invalid/missing usage, HTTP failure, cancellation -> retain reserve,
  mark uncertain and block account. Crash can leave RESERVED, counted
  indefinitely. Overshoot -> record actual reported fixture usage and
  block; no imaginary guarantee provider cannot exceed a local bound.
  No automatic retries, refund/release, time reset, public update or
  reconciliation endpoint.
- Same report and Idempotency-Key -> stable UUID for the simulated
  workflow. Persist claim; per-turn UUIDv5 prevents repeated reservations.
  The original response can replay from memory, but after restart the
  key returns 409 because the response itself isn't persisted. No raw
  question or model message persisted in accountant tables. New keys can
  legitimately create new runs; concurrency caps total account reserve.
- Read-only budget API and web status separate actual zero from simulated
  amounts. Direct embeddings fixture uses the same accounting; retrieval
  production path stays disabled.

## Consequences
Real SQL and workflow validation, not measured language-model quality.
Crash/uncertain handling errs conservatively and may strand artificial
budget. Cost limits are not actual API spend guarantees; a real tokenizer,
provider usage semantics, versioned verified prices, privacy approval,
durable reconciliation and explicit owner consent are prerequisites for
a future live provider. Account row + aggregate scan is adequate for the
prototype, not a throughput or production SLA. No extra SDK or cloud
service required. Consider local small models for cost-free real inference
on the 8 GB Mac, only after a measured resource and quality check.
