"""Public development retrieval-only evaluation; NOT an LLM or holdout evaluation."""
import asyncio
import json
import statistics
from uuid import uuid4

from app.ingestion.parser import prepare_import
from app.retrieval.service import RetrievalService
from app.retrieval.store import MemoryVectorStore
from tests.fixture_loader import PUBLIC
from tests.test_import_api import confirmed, inputs


async def evaluate():
    revision=confirmed(prepare_import(uuid4(),*inputs()))
    service=RetrievalService(MemoryVectorStore())
    questions=[json.loads(x) for x in (PUBLIC/"golden/eval_questions.jsonl").read_text().splitlines()]
    cases=[]
    for q in questions:
        expected={x for x in q["required_evidence_ids"] if x.startswith("DOC:")}
        if not expected:
            continue
        raw=await service.search(revision,q["question"])
        # Explicit tool-style query expansion, NOT a model-generated query.
        # Retain all original words/IDs and add the domain query "срок оплаты".
        term=await service.search(revision,q["question"]+" срок оплаты подтвержденного счета")
        def logical(result):
            return [f"DOC:{h['contract_hint']}:P{h['page']}" for h in result["hits"]]
        cases.append({"id":q["id"],"expected":sorted(expected),"raw":logical(raw),"term_query":logical(term),
                      "raw_elapsed_ms":raw["elapsed_ms"],"term_query_elapsed_ms":term["elapsed_ms"]})
    def metric(field):
        total=sum(len(c["expected"]) for c in cases)
        out={}
        for k in (1,3,5):
            hits=sum(len(set(c["expected"])&set(c[field][:k])) for c in cases)
            complete=sum(set(c["expected"])<=set(c[field][:k]) for c in cases)
            out[f"recall@{k}"]={"hits":hits,"required":total,"fraction":round(hits/total,4),
                                "all_required_cases":complete,"cases":len(cases)}
        times=[c[field+"_elapsed_ms"] for c in cases]
        out["median_ms"]=statistics.median(times)
        return out
    absent=await service.search(revision,next(q["question"] for q in questions if q["id"]=="D21"))
    return {"dataset":"public-dev","mode":"lexical_bm25_prefix","raw":metric("raw"),"term_query":metric("term_query"),
            "unknown_contract":{"status":absent["status"],"hits":len(absent["hits"])},
            "details":cases,"note":"not held out; document evidence only; no answer generation, not semantic model quality"}


if __name__=="__main__":
    print(json.dumps(asyncio.run(evaluate()),ensure_ascii=False,indent=2))
