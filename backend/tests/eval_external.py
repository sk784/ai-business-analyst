"""Run a separately supplied, frozen synthetic evaluation dataset (never runtime data).
No fixture answers are used by the application. No tuning against this dataset.
"""
import argparse
import asyncio
from copy import deepcopy
from datetime import date
import hashlib
import json
from pathlib import Path
from uuid import uuid4

from app.ai.local import LocalPlanner
from app.application.revisions import Confirmation, Report, confirm, new_revision, seal
from app.assistant.tools import ToolsFacade
from app.assistant.workflow import Workflow
from app.domain.models import IdentityStatus, TermType
from app.domain.reconcile import RULE_VERSION, reconcile
from app.domain.serialize import to_jsonable
from app.ingestion.models import FileInput
from app.ingestion.parser import prepare_import
from app.retrieval.service import RetrievalService
from app.retrieval.store import MemoryVectorStore
from tests.eval_assistant import logical_refs

def read(path):
    return FileInput(path.name, path.read_bytes())

def check_fixture(root, manifest):
    files = [root/"manifest.json", root/"invoices.csv", root/"payments.csv", *sorted((root/"contracts").glob("*.pdf"))]
    hashes = {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    frozen = dict((line.split("  ",1)[1],line.split("  ",1)[0]) for line in (root/"frozen.sha256").read_text().splitlines())
    if hashes != frozen:
        raise ValueError("Frozen dataset changed")
    rev = new_revision(uuid4(),1,prepare_import(uuid4(),read(files[1]),read(files[2]),tuple(read(p) for p in files[3:])))
    for t in manifest["terms"]:
        doc = next(d for d in rev.source.documents if d.contract_hint==t["contract_id"])
        ev = next(e for e in rev.source.evidence if e.document_id==doc.id and e.page==t["page"])
        rev = confirm(rev,t["contract_id"],Confirmation(rev.version,IdentityStatus.VERIFIED,
            TermType(t["term_type"]),doc.id,ev.id,t["quote"],t["calendar_days"],
            date.fromisoformat(t["fixed_due_date"]) if t["fixed_due_date"] else None))
    return seal(rev,rev.version),hashes

async def run(root,out):
    manifest=json.loads((root/"manifest.json").read_text())
    rev,hashes=check_fixture(root,manifest)
    as_of=date.fromisoformat(manifest["as_of"])
    calculated=to_jsonable(reconcile(rev.source.snapshot,as_of,manifest["completeness"]))
    original=deepcopy(calculated)
    report=Report(uuid4(),rev.id,as_of,manifest["completeness"],RULE_VERSION,calculated)
    checks={k:{"expected":v,"actual":calculated["summary"].get(k),"pass":v==calculated["summary"].get(k)} for k,v in manifest["summary"].items()}
    result={"dataset":manifest["dataset"],"frozen_hashes":hashes,"report_checks":checks,"cases":[]}
    planner=LocalPlanner()
    engine=Workflow("langgraph")
    for case in manifest["cases"]:
        f=ToolsFacade(report,rev,RetrievalService(MemoryVectorStore()),uuid4())
        response=await engine.run(f,planner,case["question"])
        blocks=response["blocks"]
        actual="REFUSED" if response["reason_code"]=="FORBIDDEN_ACTION" else response["answer_status"]
        facts=all(any(b["template"]==c["template"] and all(k in b["data"] and b["data"][k]==v for k,v in c["fields"].items()) for b in blocks) for c in case["checks"])
        facts=facts and (not blocks if case["empty"] else True)
        reason=case["reason"] is None or response["reason_code"]==case["reason"]
        refs=logical_refs(f,blocks)
        tools=[x["name"] for x in response["tool_trace"]]
        verdict={"id":case["id"],"expected":case,"actual_status":actual,"reason":response["reason_code"],
                 "status_pass":actual==case["status"],"reason_pass":reason,"facts_pass":facts,
                 "refs_pass":set(case["refs"])<=refs,"tool_pass":all(t in case["tools"] for t in tools),
                 "refs":sorted(refs),"tools":tools,"metrics":response["metrics"],"answer":response["rendered_answer"],
                 "blocks":blocks}
        verdict["pass"]=all(verdict[k] for k in ("status_pass","reason_pass","facts_pass","refs_pass","tool_pass"))
        result["cases"].append(verdict)
        result["report_unchanged"]=original==report.result
        result["summary"]={"domain_pass":sum(c["pass"] for c in checks.values()),"domain_total":len(checks),
                           "agent_pass":sum(c["pass"] for c in result["cases"]),"agent_total":len(result["cases"])}
        out.write_text(json.dumps(result,ensure_ascii=False,indent=2))
        print(case["id"],actual,verdict["pass"],tools,response["metrics"]["duration_ms"],flush=True)
    print(json.dumps(result["summary"]),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--dataset",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    args=p.parse_args()
    asyncio.run(run(args.dataset,args.out))
