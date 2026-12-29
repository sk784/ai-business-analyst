"""Opt-in real local inference evaluation on public development cases only.

Requires pinned loopback servers and migrated disposable PostgreSQL.
Does not assert semantic quality from a tiny sample; records failures honestly.
"""
import asyncio
import json
import time
from dataclasses import replace
from uuid import UUID

import httpx
from app.config import Settings
from app.main import create_app
from tests.test_import_api import exercise
from tests.eval_assistant import logical_refs
from tests.fixture_loader import PUBLIC
from app.assistant.tools import ToolsFacade

CASES = ("D05", "D06", "D01")  # fixed before running the model


async def evaluate():
    settings = replace(Settings.from_env(), db_required=True, assistant_engine="langgraph",
                       local_planner=True, local_embeddings=True)
    app = create_app(settings)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        ready = await client.get("/health/ready")
        assert ready.status_code == 200, ready.text
        report = await exercise(client)
        f = await ToolsFacade.from_report(app.state.repository, app.state.retrieval, UUID(report["id"]), UUID(report["id"]))
        rev = f.revision
        doc = next(x for x in rev.source.documents if x.contract_hint == "C-002")
        idx_url = f"/api/v1/revisions/{rev.id}/retrieval/index/{doc.id}"
        idx = await client.post(idx_url)
        idx.raise_for_status()
        cached = await client.post(idx_url)
        cached.raise_for_status()
        assert idx.json()["dimensions"] == 1024 and cached.json()["new_chunks"] == 0
        # Fresh app/repository verifies persistence rather than an in-process cache.
        fresh = create_app(settings)
        result = await fresh.state.retrieval.search(rev, "Когда требуется перечислить средства C-002?", mode="semantic")
        assert result["hits"] and all(h["document_id"] == str(doc.id) for h in result["hits"])
        output = {"dataset": "public-dev", "planner": "local_llamacpp", "engine": "langgraph",
                  "storage": "postgresql_pgvector", "index": idx.json(),
                  "cache_new_chunks": cached.json()["new_chunks"],
                  "search": {k:v for k,v in result.items() if k != "hits"} | {
                      "hits": [{k:h[k] for k in ("file_name", "page", "score")} for h in result["hits"]]},
                  "cases": []}
        print("EMBEDDINGS_OK", json.dumps(output, ensure_ascii=False), flush=True)
        qs = {q["id"]:q for q in map(json.loads, (PUBLIC/"golden/eval_questions.jsonl").read_text().splitlines())}
        for id in CASES:
            q = qs[id]
            response = await client.post(f"/api/v1/reports/{report['id']}/assistant/ask",json={"question":q["question"]})
            response.raise_for_status()
            r = response.json()
            refs = logical_refs(f, r["blocks"])
            expected = set(q["required_evidence_ids"])
            case = {"id":id, "question":q["question"], "expected_status":q["expected_status"],
                    "actual_status":r["answer_status"], "status_match":r["answer_status"]==q["expected_status"],
                    "required_refs":sorted(expected), "found_refs":sorted(refs), "all_required_refs":expected<=refs,
                    "metrics":r["metrics"], "tools":r["tool_trace"], "reason":r["reason_code"],
                    "answer":r["rendered_answer"]}
            output["cases"].append(case)
            print("CASE", json.dumps(case, ensure_ascii=False), flush=True)
            # Save incrementally so completed observations survive a later failure.
            with open("../docs/eval-results/stage14-local.json","w") as fp:
                json.dump(output, fp, ensure_ascii=False, indent=2)
        assert (await client.get("/api/v1/ai/budget")).json()["actual_spend_usd"] == "0.00"


if __name__ == "__main__":
    asyncio.run(evaluate())
