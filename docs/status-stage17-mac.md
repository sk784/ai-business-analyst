# Mac acceptance and UI correction (2026-12-30, ongoing)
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
User confirmed the UI update was applied. Next: publish the portfolio source, then finish local AI browser answer and embedding/PG setup.

UI update verification: 21/21 frontend tests across four files (five new
header config checks; existing forged-quote test now also checks focus),
production TypeScript/Vite build passed. No backend changes.
