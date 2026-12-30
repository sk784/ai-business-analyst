# Portfolio / interview presentation

AI Business Analyst is an original read-only B2B supplier invoice and
payment reconciliation prototype. Built as an individual pet project;
AI-assisted development using Codex, with explicit acceptance criteria and
verification. Synthetic data only. Not commercial production experience.

## 90-second story
A finance analyst receives separate bank exports, invoices and contract PDFs.
They need to verify what is actually due and why. My service imports data,
validates identities and asks a human to confirm contractual terms; a
deterministic Decimal-based audit calculates balances at an explicit cutoff.
An assistant chooses strictly read-only tools and displays evidence. I
implemented local Qwen inference, pgvector semantic and hybrid document
search, a LangGraph workflow, and an MCP adapter. I compared actual model
calls before and after narrowing routing; domain correctness does not depend
on the model. The trade-offs are deliberately small scope, no public
production deployment and an unvalidated commercial opportunity.

## 4-minute demo
1. Start offline demo. Import two sample XLSX and four sample PDFs.
2. Manually verify identity/terms, show exact page citations, one unsupported
   bank-day term. Deliberately reject a fake quote; do not imply automatic
   extraction of every legal term.
3. As of 2026-12-28: 245,000 RUB outstanding, 120,000 overdue, 25,000 unknown
   due date, seven findings. Explain why findings are not additive losses.
4. Ask “Почему I-002 просрочен и какое условие подтверждает расчёт?”.
   Open source and tool trace. Offline mode uses deterministic rules.
5. Switch to the verified full Mac setup (local Qwen, PostgreSQL/pgvector),
   ask the same question and inspect actual tool calls and latency. In
   Documents, index the four PDFs once and search in hybrid mode. Reopen
   the existing indexed revision from PostgreSQL. If the environment is
   unavailable, show recorded observations rather than a fake live model.
6. Finish: no paid inference, safety limits, test metrics, future holdout,
   auth/privacy and product validation. Keep a fallback screenshot/report.

## CV bullets (English)
- Built an AI-assisted financial document reconciliation pet project with
  Python/FastAPI, PostgreSQL/pgvector, React/TypeScript, LangGraph and MCP;
  implemented source-linked read-only tool execution and deterministic
  Decimal-based audit calculations.
- Integrated opt-in local Qwen inference and hybrid document retrieval;
  evaluated structured facts, evidence, tool calls and latency on synthetic
  development data. Improved paired development checks from 8/10 to 10/10
  and reduced median response latency from 7.76s to 2.34s on Linux CPU.
- Automated backend/frontend integration tests, pinned dependencies,
  documented technical decisions and implemented GitHub Actions workflows;
  all five jobs passed on the initial public commit. Do not claim public
  production deployment or commercial AI experience.

## Publication checklist (initial release record)
- Public repo: `ai-business-analyst`, description
  “Read-only financial reconciliation assistant with local AI, typed tools
  and source-linked document search.”
- Keep only synthetic public examples. Exclude private validation dataset,
  runtime logs, database, model weights, credentials and vendor caches.
- Review entire Git history before public push; code author identity is
  currently a local project identity, not a verified GitHub account.
- Choose a code license intentionally (not assumed). Existing dependencies
  retain their respective licenses; local weights are not distributed.
- Create a **new empty** repository under your GitHub account and use HTTPS
  or SSH as configured. Do not force-push or overwrite an existing repo.
- After review:
  ```bash
  git remote add origin https://github.com/<YOUR_ACCOUNT>/ai-business-analyst.git
  git push -u origin main
  ```
  For the delivered ZIP, restore the complete history with
  `git clone ai-business-analyst.git.bundle ai-business-analyst-git`.
  Do not push the extracted non-Git directory and do not add the ZIP itself.
- The public repository is sk784/ai-business-analyst; initial hosted CI passed.
  Observe CI again after each change. Live app remains local. No paid hosting
  needed.

## Additional independent-of-tuning validation
Stage 16 used new synthetic amounts, identifiers, contracts and dates, frozen
before real inference. Deterministic audit: 11/11 summary checks. Qwen agent:
14/14 checks of facts, status, required citations, allowed tool calls and
specified reasons. Combined public development and separate new validation:
39 scenario passes, not a statistical accuracy estimate. No claim of an
external independent evaluator. Avoid disclosing private validation fixture
on GitHub or tuning against it; keep it outside repository.
