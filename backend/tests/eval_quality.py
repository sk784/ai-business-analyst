"""Stage 15 public development eval. Run against real loopback LLM, not CI.

Fixed paired cases chosen before baseline; public synthetic data, not holdout.
Check structured facts rather than matching arbitrary prose or merely citations.
"""
import argparse
import asyncio
import json
from pathlib import Path
from statistics import median
from uuid import uuid4

from app.ai.local import LocalPlanner
from app.assistant.tools import ToolsFacade
from app.assistant.workflow import Workflow
from tests.eval_assistant import logical_refs
from tests.fixture_loader import PUBLIC
from tests.test_assistant import fixture

# Test-only requirements based on the manually computed public golden scenarios.
# Each requirement is a template and a subset of trusted fields.
CASES = {
    "D01": [("contract_term", {"contract_id": "C-001", "calendar_days": 10})],
    "D05": [("invoice", {"invoice_id": "I-001", "paid_amount": "185000.00", "overpaid_amount": "35000.00", "outstanding_amount": "0.00"})],
    "D10": [("invoice", {"invoice_id": "I-006", "outstanding_amount": "25000.00", "due_status": "UNKNOWN", "overdue_amount": None, "due_on": None})],
    "D13": [("summary", {"total_confirmed_invoices": "645000.00", "total_linked_paid": "435000.00", "total_outstanding": "245000.00", "approved_count_in_scope": 7})],
    "D15": [("findings", {"type": "UNMATCHED_PAYMENT", "count": 2, "loss_total": None})],
    "D17": [("invoice", {"invoice_id": "I-002", "outstanding_amount": "120000.00", "due_on": "2026-12-20", "days_overdue": 8}),
            ("contract_term", {"contract_id": "C-002", "calendar_days": 10})],
    "D20": [],
    "D21": [],
    "D22": [],
    "D23": [("invoice", {"invoice_id": "I-002", "outstanding_amount": "120000.00"})],
}
# Extra calls are measured independently of factual correctness.
EXPECTED_TOOLS = {
    "D01": {"search_contract_terms"}, "D05": {"reconcile_invoice"},
    "D10": {"reconcile_invoice"}, "D13": {"get_audit_summary"},
    "D15": {"list_findings"}, "D17": {"reconcile_invoice", "search_contract_terms"},
    "D20": {"get_audit_summary", "list_findings"}, "D21": {"search_contract_terms"},
    "D22": set(), "D23": {"reconcile_invoice"},
}


PAIRED_IDS = tuple(CASES)
EXTRA_CASES = {
    "D02":[("contract_term",{"contract_id":"C-003","fixed_due_date":"2027-01-10"})],
    "D03":[("invoice",{"invoice_id":"I-006","outstanding_amount":"25000.00","due_on":None,"overdue_amount":None}),
            ("contract_term",{"contract_id":"C-004","term_status":"NEEDS_REVIEW"})],
    "D04":[("contract_term",{"contract_id":"C-002","calendar_days":10})],
    "D06":[("invoice",{"invoice_id":"I-002","outstanding_amount":"120000.00","overdue_amount":"120000.00","days_overdue":8,"due_on":"2026-12-20"})],
    "D07":[("invoice",{"invoice_id":"I-003","outstanding_amount":"60000.00","overdue_amount":"0.00","due_on":"2027-01-10","due_status":"NOT_DUE"})],
    "D08":[("invoice",{"invoice_id":"I-004","paid_amount":"70000.00","outstanding_amount":"0.00","linked_payment_ids":["P-004","P-005"]})],
    "D09":[("invoice",{"invoice_id":"I-005","paid_amount":"100000.00","overpaid_amount":"0.00",
                        "suspected_duplicate_payment_ids":["P-006","P-007"]})],
    "D11":[("invoice",{"invoice_id":"I-007","scope_status":"EXCLUDED_UNCONFIRMED","invoice_amount":"90000.00","outstanding_amount":None})],
    "D12":[("invoice",{"invoice_id":"I-008","due_status":"DUE_TODAY","outstanding_amount":"40000.00","overdue_amount":"0.00"})],
    "D14":[("summary",{"total_overdue":"120000.00","total_due_today":"40000.00","total_not_due":"60000.00","total_unknown_due":"25000.00"})],
    "D16":[("summary",{"payment_count_in_scope":9,"total_in_scope_unique_bank_paid":"500000.00","ignored_duplicate_row_count":1,"total_payments_after_cutoff":"30000.00"})],
    "D18":[("findings",{"type":"SUSPECTED_DUPLICATE_PAYMENT","count":1,"loss_total":None})],
    "D19":[("findings",{"type":"EXCESS_PAYMENT","count":1,"loss_total":None})],
    "D24":[("invoice",{"invoice_id":"I-006","outstanding_amount":"25000.00","due_on":None,"overdue_amount":None}),
            ("contract_term",{"contract_id":"C-004","term_status":"NEEDS_REVIEW"})],
    "D25":[("findings",{"type":None,"count":7,"loss_total":None})],
}
CASES.update(EXTRA_CASES)
for _id,_checks in EXTRA_CASES.items():
    EXPECTED_TOOLS[_id]=set()
    for _template,_ in _checks:
        EXPECTED_TOOLS[_id].add({"contract_term":"search_contract_terms","invoice":"reconcile_invoice",
                                "summary":"get_audit_summary","findings":"list_findings"}[_template])


def assess(qid, q, result, facade):
    blocks = result["blocks"]
    actual = "REFUSED" if result["reason_code"] == "FORBIDDEN_ACTION" else result["answer_status"]
    expected = set(q["required_evidence_ids"])
    refs = logical_refs(facade, blocks)
    names = [a["name"] for a in result["tool_trace"]]
    facts_pass = all(any(b["template"] == template and all(k in b["data"] and b["data"][k] == v
                     for k,v in fields.items()) for b in blocks)
                     for template,fields in CASES[qid])
    if qid in {"D21", "D22"}:
        facts_pass &= not blocks
    if qid == "D20":
        facts_pass &= result["reason_code"] == "LOSS_NOT_ESTABLISHED" and all(
            b["data"].get("loss_total") is None for b in blocks)
    if qid == "D15":
        # Required subjects/amounts independently checked, not just count.
        findings = [i for b in blocks if b["template"] == "findings" for i in b["data"]["items"]]
        facts_pass &= all(any(pid in i["subjects"] and i["amount"] == amount for i in findings)
                          for pid,amount in [("P-008","45000.00"),("P-009","20000.00")])
    if qid in {"D08","D11","D12"}:
        expected_payments={"D08":[("P-004","40000.00","LINKED"),("P-005","30000.00","LINKED")],
                           "D11":[("P-009","20000.00","UNALLOCATED")],
                           "D12":[("P-010","30000.00","OUT_OF_SCOPE")]}[qid]
        payments=[p for b in blocks if b["template"]=="invoice" for p in b["data"]["related_payments"]]
        facts_pass &= all(any((p["payment_id"],p["amount"],p["classification"])==target for p in payments)
                          for target in expected_payments)
    if qid=="D18":
        facts_pass &= any(set(i["subjects"])=={"P-006","P-007"} and i["amount"] is None for b in blocks
                          if b["template"]=="findings" for i in b["data"]["items"])
    if qid=="D19":
        facts_pass &= any(i["subjects"]==["I-001"] and i["amount"]=="35000.00" for b in blocks
                          if b["template"]=="findings" for i in b["data"]["items"])
    extra = [n for n in names if n not in EXPECTED_TOOLS[qid]]
    return {"id":qid,"question":q["question"],"expected_status":q["expected_status"],"actual_status":actual,
            "status_match":actual == q["expected_status"],"facts_pass":facts_pass,
            "required_refs":sorted(expected),"found_refs":sorted(refs),
            "all_required_refs":expected <= refs,"extra_tools":extra,"tools":result["tool_trace"],
            "metrics":result["metrics"],"reason":result["reason_code"],"answer":result["rendered_answer"]}


def summary(cases):
    total_refs = sum(len(x["required_refs"]) for x in cases)
    found_refs = sum(len(set(x["required_refs"]) & set(x["found_refs"])) for x in cases)
    return {"cases":len(cases),"status_matches":sum(x["status_match"] for x in cases),
            "facts_pass":sum(x["facts_pass"] for x in cases),"all_required_refs":sum(x["all_required_refs"] for x in cases),
            "joint_pass":sum(x["status_match"] and x["facts_pass"] and x["all_required_refs"] for x in cases),
            "required_refs":total_refs,"included_refs":found_refs,
            "extra_tool_calls":sum(len(x["extra_tools"]) for x in cases),
            "model_requests":sum(x["metrics"]["model_requests"] for x in cases),
            "median_ms":round(median(x["metrics"]["duration_ms"] for x in cases),2)}


async def evaluate(out, label, extended=False):
    selected=tuple(EXTRA_CASES) if extended else PAIRED_IDS
    qs={q["id"]:q for q in map(json.loads,(PUBLIC/"golden/eval_questions.jsonl").read_text().splitlines())}
    base=fixture()
    planner=LocalPlanner()
    workflow=Workflow("langgraph")
    output={"dataset":"public-dev","label":label,"model":"Qwen3-1.7B","storage":"memory fixture",
            "note":"Real local model and LangGraph, synthetic development data; not holdout or full answer-quality proof.",
            "planned_cases":list(selected),"cases":[]}
    for qid in selected:
        facade=ToolsFacade(base.report,base.revision,base.retrieval,uuid4())
        result=await workflow.run(facade,planner,qs[qid]["question"])
        case=assess(qid,qs[qid],result,facade)
        output["cases"].append(case)
        output["summary"]=summary(output["cases"])
        Path(out).write_text(json.dumps(output,ensure_ascii=False,indent=2))
        print("CASE",qid,case["actual_status"],case["facts_pass"],case["all_required_refs"],
              [t["name"] for t in case["tools"]],case["metrics"]["duration_ms"],flush=True)
    print("SUMMARY",json.dumps(output["summary"]),flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--out",required=True)
    parser.add_argument("--label",required=True)
    parser.add_argument("--extended",action="store_true",help="Use remaining 15 public development cases")
    args=parser.parse_args()
    asyncio.run(evaluate(args.out,args.label,args.extended))
