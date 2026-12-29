# Stage 16 — release and portfolio preparation

2026-12-29. Runtime version 0.10.0 (unchanged from stage 15). No paid APIs.

## New frozen synthetic validation
An evaluation fixture was authored after the stage-15 runtime was committed,
outside the Git repository, with new IDs, documents, dates, amounts and
expected values specified before running the model. Manifest and all six
input files were SHA-256 checked before inference. No tuning or modification
of application logic after observing the results. This is **not** an
independent external evaluator, real-user holdout, or statistical guarantee.
It is a separately authored post-development validation scenario.

Four new two-page PDFs, seven invoices (including unconfirmed/future),
eight payment rows (including an exact repeated row and possible duplicate).
CSV parser, explicit human-confirmation inputs, immutable sealed revision,
deterministic reconcile, LangGraph + real Qwen3-1.7B on Linux CPU.
11/11 manually calculated summary checks, 14/14 question checks
(status + structured facts + required source IDs + allowed tool calls +
specified refusal/insufficient-data reasons). Report remained unchanged.
11 actual paid-free local model requests; median all questions 2050.60 ms.
The three preflight cases included unknown ID, forbidden write, conflicting
scope. Includes PDF instruction injection and monetary instruction tampering.
New private validation fixture, expected values and per-case results are
delivered separately, not tracked or bundled into public project source.
Generic runner: `backend/tests/eval_external.py` (requires local chat server).
Do not tune against it; when tuning, use a development dataset and create a
new unseen external validation afterwards.

## Launch and publication
- `scripts/demo.sh doctor|setup|run` is a zero-paid-API offline demo
  launcher. Existing environment launcher actually tested with inherited
  true flags: health ready, offline_core, memory_volatile, built UI served.
  Downloads are explicit setup only. A clean offline setup attempt failed
  because the dependency cache lacked anyio; fresh installation requires
  access to a package index. Mac not tested.
- Actual HTTP smoke: both built same-origin FastAPI and real Vite proxy;
  six exact input hashes, upload, four confirmations, fabricated quote
  rejection, seal, two reports, 23 golden summary fields, source links,
  search, assistant refusal and metrics PASS. Not a browser DOM test.
- Browser E2E attempted; failed before browser launch because the installed
  Chromium wrapper points to a missing binary. Existing screenshots in
  repository are from the prior verified stage 11 run, not stage 16.
- Mac 8 GB: [quickstart](mac-quickstart.md), offline first, chat-only
  optional, no Docker or concurrent models required for the first demo.
- [Portfolio walkthrough](portfolio.md), README, publication checklist,
  honest English CV bullets, screenshot from previously verified run.
- Existing repository history scanned for prohibited file paths, blobs
  over 5 MB, and common private-key/access-token patterns: no matches
  in scanned history. This is only a pattern scan, not complete security
  review. Code license choice and actual GitHub publication are pending.

## Remaining acceptance
Run the actual Mac setup/set memory measurements; choose license; publish
after owner verifies repository and GitHub account; verify hosted CI and
rerun browser E2E with working Chromium. No real customer validation,
production auth, public service, Docker run or commercial claim.

## Repeated regression
131/131 backend tests passed (75.767 s), no skips, real native PG17/pgvector
and LangGraph; actual MCP stdio PASS. Frontend 16/16 in four test files and
TypeScript/Vite built. compileall, uv lock --check, bash syntax and
git diff --check passed. No hosted CI run. A fresh package install could not
be validated without network/cache; launcher was validated in existing env.
No product-runtime changes in this stage, so version remains 0.10.0.
