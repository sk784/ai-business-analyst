"""Public offline rules evaluation. No LLM, no holdout, no answer correctness claim."""
import asyncio
import json
import statistics
from uuid import uuid4

from app.assistant.planner import OfflinePlanner
from app.assistant.tools import ToolsFacade
from app.assistant.workflow import Workflow
from tests.fixture_loader import PUBLIC
from tests.test_assistant import fixture


def logical_refs(facade,blocks):
    docs={d.id:d for d in facade.revision.source.documents}
    refs={e.id:e for e in facade.revision.source.evidence}
    logical=set()
    for block in blocks:
        for eid in block["evidence_ids"]:
            e=refs[eid]
            d=docs[e.document_id]
            if e.kind=="PDF":
                logical.add(f"DOC:{d.contract_hint}:P{e.page}")
            elif e.kind=="TABLE":
                values=dict(e.values)
                if d.role.value=="INVOICES":
                    logical.add("INV:"+values["invoice_id"])
                elif d.role.value=="PAYMENTS":
                    logical.add("PAY:"+values["payment_id"])
    return logical


async def evaluate():
    base=fixture()
    results=[]
    qs=[json.loads(line) for line in (PUBLIC/"golden/eval_questions.jsonl").read_text().splitlines()]
    for q in qs:
        f=ToolsFacade(base.report,base.revision,base.retrieval,uuid4())
        r=await Workflow().run(f,OfflinePlanner(),q["question"])
        observed="REFUSED" if r["reason_code"]=="FORBIDDEN_ACTION" else r["answer_status"]
        expected=set(q["required_evidence_ids"])
        found=logical_refs(f,r["blocks"])
        names=[t["name"] for t in r["tool_trace"] if t["status"]=="OK"]
        results.append({"id":q["id"],"category":q["category"],"expected_status":q["expected_status"],
                        "actual_status":observed,"status_match":observed==q["expected_status"],
                        "expected_refs":sorted(expected),"included_refs":sorted(expected&found),
                        "all_required_refs":expected<=found,"successful_tools":names,
                        "any_expected_tool":bool(set(names)&set(q["acceptable_tool_hints"])) if q["acceptable_tool_hints"] else not names,
                        "duration_ms":r["metrics"]["duration_ms"],
                        "reason_code":r["reason_code"]})
    relevant=[x for x in results if x["expected_refs"]]
    required=sum(len(x["expected_refs"]) for x in relevant)
    included=sum(len(x["included_refs"]) for x in relevant)
    return {"dataset":"public-dev","planner":"offline_rules","engine":"reference","cases":len(results),
            "status_matches":sum(x["status_match"] for x in results),
            "evidence_cases":len(relevant),"all_required_ref_cases":sum(x["all_required_refs"] for x in relevant),
            "expected_refs":required,"included_refs":included,
            "evidence_recall":round(included/required,4),
            "any_expected_tool_cases":sum(x["any_expected_tool"] for x in results),
            "median_ms":statistics.median(x["duration_ms"] for x in results),
            "model_requests":0,"details":results,
            "note":"Status and citation coverage only; not semantic correctness, answer quality, holdout or LLM evaluation."}


if __name__=="__main__":
    print(json.dumps(asyncio.run(evaluate()),ensure_ascii=False,indent=2))
