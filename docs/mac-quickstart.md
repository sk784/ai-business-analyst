# Mac mini — free demo and local AI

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
If truly Intel, use the offline demo first. The pinned arm64 binary was
verified by the user on a 16 GB Apple Silicon Mac.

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
The verified Mac had 16 GB RAM. If memory pressure goes yellow/red
or UI stalls, stop the model and return to offline mode. No paid fallback.
Optional Apple Metal acceleration is experimental, not a requirement.
A persistent DB + embedding/hybrid workflow is below; do not run both models
and Docker on 8 GB until the chat-only test is measured. Real contracts
should not be uploaded.

## 4. Verification
Record output of doctor (no credentials), whether setup and demo launch,
the health URL, whether the sample report yields 245000.00 outstanding
and 120000.00 known overdue, actual local model response time, memory
pressure, and any errors. Share these results, not private files or API
keys. Linux tests do not establish macOS compatibility.


## 5. Full persistent local AI (verified on Apple Silicon, 16 GB)

Install Docker Desktop for personal use if needed, start it, and verify
`docker compose version` and `docker info`. All commands below are for a
local synthetic demonstration. Do not expose Docker ports or AI endpoints
beyond loopback; do not commit local credentials.

From a terminal, create the database once. Keep the password file private;
**do not regenerate it for an existing volume**.

```bash
mkdir -p "$HOME/.config/aba"
if [ ! -e "$HOME/.config/aba/postgres.env" ]; then
  (umask 077
   printf 'POSTGRES_USER=analyst\nPOSTGRES_DB=analyst\nPOSTGRES_PASSWORD=%s\n' \
     "$(openssl rand -hex 24)" > "$HOME/.config/aba/postgres.env")
fi
docker run -d --name aba-postgres \
  --env-file "$HOME/.config/aba/postgres.env" \
  -p 127.0.0.1:5433:5432 \
  -v aba_pgdata:/var/lib/postgresql/data \
  pgvector/pgvector:0.8.1-pg16
docker exec aba-postgres pg_isready -U analyst -d analyst
```

Wait until accepting connections. On subsequent launches use
`docker start aba-postgres` if stopped instead of creating another container.
Keep the named volume: deleting it deletes the database. Mac backend and
model servers run on the host, not inside Compose, because the model endpoints
are fixed loopback URLs.

In the repository root, run `./scripts/demo.sh setup` and
`./scripts/local-models.sh setup` if not already done. Keep one terminal
running `./scripts/local-models.sh chat` and another running
`./scripts/local-models.sh embed`. In a third terminal, from the repository:

```bash
cd backend
uv sync --locked --all-extras --group dev
set -a
source "$HOME/.config/aba/postgres.env"
set +a
export POSTGRES_HOST=127.0.0.1
export POSTGRES_PORT=5433
export DB_REQUIRED=true
.venv/bin/python -m alembic upgrade head
.venv/bin/python -m alembic current
LOCAL_PLANNER=true LOCAL_EMBEDDINGS=true ASSISTANT_ENGINE=langgraph \
  .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8002
```

Expected schema: 0005_local_vectors (head). In another terminal open
http://127.0.0.1:8002 and check `/health/ready` and `/api/v1/config`.
The config reports PostgreSQL storage and explicitly enabled local models;
the cloud LLM and spend flags should remain false. Config flags describe
enabled capabilities, not a health probe of the model servers.

For a verified, disposable synthetic database, run the six-question
retrieval evaluation from backend after exporting the PostgreSQL variables:

```bash
.venv/bin/python -m tests.eval_hybrid --out /tmp/aba-hybrid.json
```

For a browser demo select the sample dataset, index all four contracts in
Documents and search in hybrid mode: “Когда требуется перечислить средства
C-002?”. Open page 2. Save the current revision UUID; reopen the same
revision after restarting the service and search without re-indexing.
See [evaluation results](evaluation.md) for results and limits.
No paid inference; keep all services loopback-only.

## 6. Developer and MCP checks

See Swagger UI at the selected backend's `/docs`. The report assistant accepts
`POST /api/v1/reports/{report_id}/assistant/ask` with a JSON question.
The document search endpoint is
`POST /api/v1/revisions/{revision_id}/retrieval/search` with query, mode and k.
Use the actual revision and report IDs.

To exercise the real stdio MCP adapter, start the default backend on port
8000, generate the synthetic report, set REPORT_ID to its UUID, then run
from backend:

```bash
uv sync --locked --extra mcp --group dev
uv run --no-sync python -m app.mcp_adapter.client --report-id "$REPORT_ID" --invoice-id I-002
uv run --no-sync python -m unittest tests.test_mcp_adapter -v
```

The external host can launch `app.mcp_adapter.server` as a stdio subprocess
with a fixed report ID and local backend port; it is not an HTTP MCP server.
For automated integration and browser checks, see [evaluation](evaluation.md)
and the CI workflow.
