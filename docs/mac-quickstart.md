# Mac mini (8 GB) — free demo and local AI

The ordinary demo works without a model, database, Docker, payment, key,
or Node process. It runs on loopback only. The assembled ZIP has a prebuilt
web app; a Git clone builds it with Node.js 24. Do not expose this prototype
to the public Internet.

## 1. Check machine
Open Terminal in the extracted `ai-business-analyst` folder.
```bash
./scripts/demo.sh doctor
```
If uv is absent, install it using the official instructions at
https://docs.astral.sh/uv/getting-started/installation/ (or Homebrew
`brew install uv` if Homebrew is already installed). No paid plan required.
The lock requires Python 3.12; uv can install it during explicit setup.
If needed for a Git clone, install Node.js 24 from https://nodejs.org/.
Setup needs Internet for dependency downloads, not inference.

## 2. Start the minimal demo
```bash
./scripts/demo.sh setup
./scripts/demo.sh run
```
Open http://127.0.0.1:8000/ in Safari. In this mode no language model is
running. Select the sample dataset, confirm the four contractual conditions
from the source and make the report dated 2026-12-28. Use README's demo
walkthrough. Ctrl-C stops; all in-memory data is lost. Repeat freely.
If port 8000 is occupied, stop the other service yourself (do not kill
unknown processes). No credentials or private documents required.

## 3. Try an actual local LLM, one model at a time
Check `uname -m`. The supplied checked script supports Apple Silicon
(`arm64`) and Linux x86_64; it does not supply Intel macOS binaries. If
`x86_64` on an Apple Silicon machine, relaunch Terminal without Rosetta.
If truly Intel, use the offline demo first. The script's pinned binary is
not yet verified on the user's Mac.

```bash
./scripts/local-models.sh setup
# Keep this terminal open:
ABA_LOCAL_THREADS=2 ./scripts/local-models.sh chat
# In a second terminal (after ./scripts/demo.sh setup):
cd backend
uv sync --locked --group dev --extra graph
LOCAL_PLANNER=true LOCAL_EMBEDDINGS=false DB_REQUIRED=false ASSISTANT_ENGINE=langgraph \
  .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```
Stop the ordinary demo before this. Download includes both GGUF weights
(~2 GB), but only chat is loaded. First request may take a while. Check
Activity Monitor (memory pressure, swap, CPU) and close other heavy apps.
Actual Mac RAM and latency are unmeasured. If memory pressure goes yellow/red
or UI stalls, stop the model and return to offline mode. No paid fallback.
Optional Apple Metal acceleration is experimental, not a requirement.
A persistent DB + embedding/hybrid workflow is the separate advanced mode
in README; do not run both models and Docker on 8 GB until the chat-only
test is measured. Real contracts should not be uploaded.

## 4. Verification report for your Mac
Record output of doctor (no credentials), whether setup and demo launch,
the health URL, whether the sample report yields 245000.00 outstanding
and 120000.00 known overdue, actual local model response time, memory
pressure, and any errors. Share these results, not private files or API
keys. Linux tests do not establish macOS compatibility.
