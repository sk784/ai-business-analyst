"""Paired retrieval evaluation using actual local embeddings + pgvector.

Queries fixed before evaluating hybrid. Public development set, not holdout.
Both ranks use the same model, scope, data and query.
"""
import argparse
import asyncio
import json
from dataclasses import replace
from pathlib import Path
from statistics import median
from uuid import UUID

import httpx

from app.config import Settings
from app.main import create_app
from tests.test_import_api import exercise

CASES = [
    ("H01","Какой срок оплаты по C-001?",{"DOC:C-001:P2"}),
    ("H02","На какую дату установлен фиксированный срок по C-003?",{"DOC:C-003:P1"}),
    ("H03","3 рабочих дня на отчётность в C-002 означают срок платежа?",{"DOC:C-002:P2","DOC:C-002:P1"}),
    ("H04","Где написано про 5 банковских дней оплаты по C-004?",{"DOC:C-004:P2"}),
    ("H05","Когда требуется перечислить средства C-002?",{"DOC:C-002:P2"}),
    ("H06","Когда нужно погасить подтверждённый счёт по C-001?",{"DOC:C-001:P2"}),
]


def summarize(cases, mode):
    total_refs=sum(len(c["expected"]) for c in cases)
    return {"recall_at_1": round(sum(len(set(c["expected"]) & {h["logical"] for h in c[mode]["hits"][:1]}) for c in cases)/total_refs,4),
            "recall_at_3": round(sum(len(set(c["expected"]) & {h["logical"] for h in c[mode]["hits"][:3]}) for c in cases)/total_refs,4),
            "first_hit_cases":sum(bool(c[mode]["hits"] and c[mode]["hits"][0]["logical"] in c["expected"]) for c in cases),
            "mrr":round(sum(next((1/i for i,h in enumerate(c[mode]["hits"],1) if h["logical"] in c["expected"]),0) for c in cases)/len(cases),4),
            "median_ms":round(median(c[mode]["elapsed_ms"] for c in cases),2)}


async def evaluate(out, revision_id=None):
    settings=replace(Settings.from_env(),db_required=True,assistant_engine="langgraph",local_embeddings=True)
    app=create_app(settings)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://test") as c:
        ready=await c.get("/health/ready")
        assert ready.status_code==200, ready.text
        if revision_id is None:
            report=await exercise(c)
            revision_id=report["revision_id"]
        rev=await app.state.repository.get_revision(UUID(revision_id))
        output={"dataset":"public-dev","model":"Qwen3-Embedding-0.6B","storage":"postgresql_pgvector","cases":[],"indices":[]}
        def save():
            Path(out).write_text(json.dumps(output,ensure_ascii=False,indent=2))
        for doc in rev.source.documents:
            if doc.role.value=="CONTRACT":
                idx=await c.post(f"/api/v1/revisions/{rev.id}/retrieval/index/{doc.id}")
                idx.raise_for_status()
                item=idx.json()
                assert item["dimensions"]==1024
                output["indices"].append(item)
                print("INDEX",doc.name,item["new_chunks"],item["elapsed_ms"],flush=True)
                save()
        for cid,question,refs in CASES:
            case={"id":cid,"question":question,"expected":sorted(refs)}
            for mode in ("semantic","hybrid"):
                r=await c.post(f"/api/v1/revisions/{rev.id}/retrieval/search",
                               json={"query":question,"k":3,"mode":mode})
                r.raise_for_status()
                result=r.json()
                assert result["status"]=="FOUND" and result["provider_calls"]==1
                for h in result["hits"]:
                    source=(await c.get(f"/api/v1/revisions/{rev.id}/evidence/{h['evidence_id']}")).json()
                    assert source["text"][h["start"]:h["end"]]==h["text"]
                    assert f"DOC:{h['contract_hint']}:" in {x.rsplit("P",1)[0] for x in refs}
                case[mode]={"elapsed_ms":result["elapsed_ms"],"ranking":result["ranking"],"hits":[{
                    "logical":f"DOC:{h['contract_hint']}:P{h['page']}","score":h["score"]} for h in result["hits"]]}
            output["cases"].append(case)
            output["summary"]={mode:summarize(output["cases"],mode) for mode in ("semantic","hybrid")}
            save()
            print("CASE",cid,case["semantic"]["hits"],case["hybrid"]["hits"],flush=True)
        unknown=(await c.post(f"/api/v1/revisions/{rev.id}/retrieval/search",
                 json={"query":"Срок оплаты C-999","mode":"hybrid"})).json()
        assert unknown["status"]=="NO_MATCH" and unknown["provider_calls"]==0
        output["unknown_scope"]={"status":unknown["status"],"provider_calls":unknown["provider_calls"]}
        output["note"]="Actual learned vectors and real pgvector; six public development questions, not held out."
        save()
        print("SUMMARY",json.dumps(output["summary"]),flush=True)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--out",required=True)
    parser.add_argument("--revision-id",help="Reuse the same indexed synthetic revision for paired ranking retest")
    args=parser.parse_args()
    asyncio.run(evaluate(args.out,args.revision_id))
