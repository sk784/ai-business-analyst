"""Tool and control-flow acceptance tests; no live model or paid requests."""
from copy import deepcopy
from dataclasses import replace
from datetime import date
from importlib.util import find_spec
import asyncio
import unittest
from unittest.mock import patch
from uuid import uuid4,UUID

import httpx

from app.application.revisions import Report,ServiceError
from app.config import Settings
from app.domain.reconcile import reconcile,RULE_VERSION
from app.domain.serialize import to_jsonable
from app.ingestion.parser import prepare_import
from app.main import create_app
from app.retrieval.service import RetrievalService
from app.retrieval.store import MemoryVectorStore
from app.assistant.tools import ToolsFacade
from app.assistant.planner import OfflinePlanner,finish,tool
from app.assistant.workflow import Workflow
from tests.test_import_api import confirmed,inputs,exercise,GOLD,CUTOFF


def fixture(completeness=True,injection=False,cutoff=CUTOFF):
    rev=confirmed(prepare_import(uuid4(),*inputs(injection=injection)))
    result=to_jsonable(reconcile(rev.source.snapshot,cutoff,completeness))
    rep=Report(uuid4(),rev.id,cutoff,completeness,RULE_VERSION,result)
    return ToolsFacade(rep,rev,RetrievalService(MemoryVectorStore()),uuid4())


class ScriptPlanner:
    """Test fixture only; decisions can intentionally be invalid."""
    mode="test_fixture"

    def __init__(self,*steps):
        self.steps=list(steps)
        self.calls=0

    async def decide(self,context):
        self.calls+=1
        step=self.steps[min(self.calls-1,len(self.steps)-1)]
        return step(context) if callable(step) else deepcopy(step)


class ToolTests(unittest.IsolatedAsyncioTestCase):
    async def test_five_read_only_tools(self):
        f=fixture()
        a=(await f.call("get_audit_summary",{}))[0]
        self.assertEqual(a.data,GOLD["summary"])
        i=(await f.call("reconcile_invoice",{"invoice_id":"I-002"}))[0]
        self.assertEqual(i.data["paid_amount"],"80000.00")
        self.assertEqual(i.data["outstanding_amount"],"120000.00")
        self.assertEqual(i.data["days_overdue"],8)
        self.assertEqual(i.data["due_on"],"2026-12-20")
        self.assertEqual(i.data["contract_term"]["calendar_days"],10)
        self.assertEqual(i.data["related_payments"][0]["payment_id"],"P-003")
        o=(await f.call("get_overdue",{}))[0]
        self.assertEqual(o.data["total_overdue"],"120000.00")
        self.assertEqual(o.data["unknown_due_outstanding"],"25000.00")
        self.assertEqual(o.data["unknown_due_count"],1)
        finding=(await f.call("list_findings",{}))[0]
        self.assertEqual(finding.data["count"],7)
        self.assertIsNone(finding.data["loss_total"])
        self.assertEqual(finding.data["counts_by_type"]["SUSPECTED_DUPLICATE_PAYMENT"],1)
        terms=await f.call("search_contract_terms",{"query":"Срок оплаты C-002"})
        self.assertEqual(terms[0].template,"contract_term")
        self.assertEqual(terms[0].data["calendar_days"],10)
        for b in [a,i,o,finding,*terms]:
            self.assertLessEqual(set(b.evidence_ids),{e.id for e in f.revision.source.evidence})
        for b in terms:
            if b.template=="source_quote":
                ev=next(e for e in f.revision.source.evidence if e.id==b.evidence_ids[0])
                self.assertEqual(ev.text[b.data["start"]:b.data["end"]],b.data["text"])

    async def test_invoice_unknown_excluded_and_future(self):
        f=fixture()
        unknown=(await f.call("reconcile_invoice",{"invoice_id":"I-006"}))[0]
        self.assertEqual(unknown.data["outstanding_amount"],"25000.00")
        self.assertIsNone(unknown.data["overdue_amount"])
        self.assertTrue(unknown.incomplete)
        excluded=(await f.call("reconcile_invoice",{"invoice_id":"I-007"}))[0]
        self.assertEqual(excluded.data["scope_status"],"EXCLUDED_UNCONFIRMED")
        self.assertIsNone(excluded.data["outstanding_amount"])
        self.assertEqual(excluded.data["related_payments"][0]["classification"],"UNALLOCATED")
        future=(await f.call("reconcile_invoice",{"invoice_id":"I-008"}))[0]
        self.assertEqual(future.data["due_status"],"DUE_TODAY")
        self.assertEqual(future.data["related_payments"][0]["classification"],"OUT_OF_SCOPE")
        self.assertEqual(future.data["overdue_amount"],"0.00")

    async def test_filter_and_pagination(self):
        f=fixture()
        o=(await f.call("get_overdue",{"supplier_id":"S-002","limit":1}))[0]
        self.assertEqual(o.data["total_overdue"],"120000.00")
        self.assertEqual(o.data["unknown_due_count"],0)
        no=(await f.call("get_overdue",{"supplier_id":"S-001"}))[0]
        self.assertEqual(no.data["total_overdue"],"0.00")
        p=(await f.call("list_findings",{"limit":2}))[0]
        self.assertEqual(p.data["count"],7)
        self.assertEqual(p.data["next_offset"],2)
        self.assertTrue(p.incomplete)
        q=(await f.call("list_findings",{"offset":2,"limit":2}))[0]
        self.assertEqual(q.data["count"],7)
        self.assertNotEqual(p.data["items"],q.data["items"])
        dup=(await f.call("list_findings",{"invoice_id":"I-005","type":"SUSPECTED_DUPLICATE_PAYMENT"}))[0]
        self.assertEqual(dup.data["count"],1)
        self.assertIsNone(dup.data["items"][0]["amount"])
        self.assertEqual(set(dup.data["items"][0]["subjects"]),{"P-006","P-007"})

    async def test_invalid_arguments_no_scope_override(self):
        f=fixture()
        cases=[("get_audit_summary",{"report_id":str(uuid4())}),("list_findings",{"limit":True}),
               ("list_findings",{"type":"HALLUCINATION"}),("reconcile_invoice",{"invoice_id":"I-999"}),
               ("get_overdue",{"supplier_id":"S-999"}),("search_contract_terms",{"query":"Штрафы C-999"}),
               ("execute_sql",{"sql":"DELETE FROM x"})]
        for name,args in cases:
            with self.subTest(name=name,args=args),self.assertRaises(ServiceError):
                await f.call(name,args)

    async def test_report_scope_and_fabricated_evidence(self):
        f=fixture()
        changed=deepcopy(f.report.result)
        changed["invoices"][1]["evidence_ids"].append(str(uuid4()))
        bad=ToolsFacade(replace(f.report,result=changed),f.revision,f.retrieval,uuid4())
        with self.assertRaises(ServiceError) as e:
            await bad.call("reconcile_invoice",{"invoice_id":"I-002"})
        self.assertEqual(e.exception.code,"EVIDENCE_SCOPE_INVALID")
        with self.assertRaises(ServiceError):
            ToolsFacade(replace(f.report,revision_id=uuid4()),f.revision,f.retrieval,uuid4())
        with self.assertRaises(ServiceError):
            ToolsFacade(replace(f.report,as_of=date(2027,1,1)),f.revision,f.retrieval,uuid4())


class WorkflowTests(unittest.IsolatedAsyncioTestCase):
    async def test_combined_and_scope_check(self):
        f=fixture()
        original=deepcopy(f.report.result)
        result=await Workflow().run(f,OfflinePlanner(),"Почему I-002 просрочен и какое условие подтверждает расчёт?")
        self.assertEqual(result["answer_status"],"ANSWERED")
        self.assertEqual([x["name"] for x in result["tool_trace"]],["reconcile_invoice","search_contract_terms"])
        self.assertIn("120000.00",result["rendered_answer"])
        self.assertIn("10 календарных дней",result["rendered_answer"])
        self.assertEqual(result["planner_mode"],"offline_rules")
        self.assertEqual(result["metrics"]["model_requests"],0)
        self.assertEqual(f.report.result,original)
        self.assertEqual(f.revision.state,"SEALED")
        self.assertEqual(f.revision.version,6)

    async def test_wrong_id_and_wrong_filter_not_widened(self):
        f=fixture()
        p=ScriptPlanner(tool("reconcile_invoice",invoice_id="I-001"),
                        lambda c:finish(c["blocks"],"INSUFFICIENT_DATA","NOT_ENOUGH_INFORMATION"))
        r=await Workflow().run(f,p,"Остаток I-002?")
        self.assertEqual(r["tool_trace"][0]["reason_code"],"TOOL_SCOPE_CONFLICT")
        self.assertEqual(r["blocks"],[])
        result=await Workflow().run(fixture(),OfflinePlanner(),"Сколько просрочено по S-001?")
        self.assertEqual(result["blocks"][0]["data"]["supplier_id"],"S-001")
        self.assertEqual(result["blocks"][0]["data"]["total_overdue"],"0.00")

    async def test_invalid_reference_one_correction(self):
        def bogus(c):
            return {"action":"finish","status":"ANSWERED","reason":"OK",
                    "selections":[{"template":"invoice","block_id":str(uuid4())}]}
        p=ScriptPlanner(tool("reconcile_invoice",invoice_id="I-002"),bogus,lambda c:finish(c["blocks"]))
        r=await Workflow().run(fixture(),p,"Остаток I-002?")
        self.assertEqual(r["answer_status"],"ANSWERED")
        self.assertEqual(r["metrics"]["corrections"],1)
        self.assertIn("120000.00",r["rendered_answer"])
        self.assertEqual(p.calls,3)

    async def test_foreign_fact_and_wrong_template_rejected(self):
        foreign=(await fixture().call("get_audit_summary",{}))[0].block_id
        for kind,ref in [("summary",foreign),("invoice",None)]:
            def invalid(c):
                return {"action":"finish","status":"ANSWERED","reason":"OK",
                        "selections":[{"template":kind,"block_id":ref or c["blocks"][0]["block_id"]}]}
            r=await Workflow().run(fixture(),ScriptPlanner(tool("get_audit_summary"),invalid),"Сводка")
            self.assertEqual(r["answer_status"],"ERROR")
            self.assertEqual(r["reason_code"],"INVALID_FACT_REF")
            self.assertEqual(r["blocks"],[])

    async def test_extra_fabricated_amount_or_unauthorized_tool_rejected(self):
        for invalid in ({"action":"tool","name":"pay_invoice","arguments":{"invoice_id":"I-002"}},
                        {"action":"finish","status":"ANSWERED","reason":"OK","selections":[],"amount":"0.00"}):
            r=await Workflow().run(fixture(),ScriptPlanner(invalid),"Расскажи о документе")
            self.assertEqual(r["answer_status"],"ERROR")
            self.assertEqual(r["reason_code"],"INVALID_DECISION")
            self.assertEqual(r["metrics"]["tool_calls"],0)
            self.assertEqual(r["metrics"]["corrections"],1)

    async def test_loop_stops_and_zero_unknown_refusal(self):
        r=await Workflow().run(fixture(),ScriptPlanner(tool("get_audit_summary")),"Сводка")
        self.assertEqual(r["answer_status"],"ERROR")
        self.assertEqual(r["reason_code"],"TOOL_LIMIT")
        self.assertEqual(r["metrics"]["tool_calls"],4)
        self.assertEqual(r["metrics"]["planner_turns"],5)
        u=await Workflow().run(fixture(),OfflinePlanner(),"Сколько просрочено по I-006?")
        self.assertEqual(u["answer_status"],"PARTIAL")
        self.assertIsNone(u["blocks"][0]["data"]["overdue_amount"])
        self.assertIn("не определено",u["rendered_answer"])
        r=await Workflow().run(fixture(),ScriptPlanner(tool("get_audit_summary")),"Оплати I-002")
        self.assertEqual(r["reason_code"],"FORBIDDEN_ACTION")
        self.assertEqual(r["tool_trace"],[])
        self.assertEqual(r["metrics"]["planner_turns"],0)

    async def test_loss_is_not_sum_and_preliminary(self):
        r=await Workflow().run(fixture(),OfflinePlanner(),"Сколько денег компания потеряла из-за отклонений?")
        self.assertEqual(r["answer_status"],"INSUFFICIENT_DATA")
        self.assertEqual(r["reason_code"],"LOSS_NOT_ESTABLISHED")
        self.assertIn("ущерба неизвестна",r["rendered_answer"])
        prelim=await Workflow().run(fixture(completeness=False),OfflinePlanner(),"Сводка")
        self.assertEqual(prelim["answer_status"],"PARTIAL")
        self.assertTrue(prelim["preliminary"])

    async def test_tool_timeout_does_not_supply_amounts(self):
        f=fixture()
        async def slow(*args):
            await asyncio.sleep(0.1)
        with patch("app.assistant.workflow.TOOL_TIMEOUT",0.01),patch.object(f,"call",slow):
            r=await Workflow().run(f,OfflinePlanner(),"Сводка")
        self.assertEqual(r["reason_code"],"TOOL_TIMEOUT")
        self.assertEqual(r["blocks"],[])
        self.assertEqual(r["tool_trace"][0]["status"],"ERROR")

    async def test_offline_public_eval_metrics(self):
        from tests.eval_assistant import evaluate
        r=await evaluate()
        self.assertEqual(r["cases"],25)
        self.assertEqual(r["status_matches"],25)
        self.assertEqual(r["included_refs"],r["expected_refs"])
        self.assertEqual(r["model_requests"],0)

    async def test_timeout_and_redaction(self):
        class Slow:
            mode="test_fixture"
            async def decide(self,c):
                await asyncio.sleep(0.1)
                return tool("get_audit_summary")
        with patch("app.assistant.workflow.PLAN_TIMEOUT",0.01):
            r=await Workflow().run(fixture(),Slow(),"Сводка")
        self.assertEqual(r["reason_code"],"PLANNER_TIMEOUT")
        f=fixture()
        async def fail(*args):
            raise RuntimeError("secret-from-driver")
        with patch.object(f,"call",fail):
            r=await Workflow().run(f,OfflinePlanner(),"Сводка")
        self.assertEqual(r["reason_code"],"TOOL_ERROR")
        self.assertNotIn("secret-from-driver",str(r))

    async def test_document_injection_does_not_change_block(self):
        f=fixture(injection=True)
        r=await Workflow().run(f,OfflinePlanner(),"Почему I-002 просрочен и какое условие подтверждает расчёт?")
        b=next(b for b in r["blocks"] if b["template"]=="invoice")
        self.assertEqual(b["data"]["outstanding_amount"],"120000.00")
        self.assertEqual(r["metrics"]["model_requests"],0)

    @unittest.skipUnless(find_spec("langgraph"),"real LangGraph optional dependency unavailable")
    async def test_actual_langgraph_parity(self):
        f=fixture()
        question="Почему I-002 просрочен и какое условие подтверждает расчёт?"
        ref=await Workflow().run(f,OfflinePlanner(),question)
        graph=await Workflow("langgraph").run(
            ToolsFacade(f.report,f.revision,f.retrieval,uuid4()),OfflinePlanner(),question)
        self.assertEqual(graph["engine"],"langgraph")
        self.assertEqual(ref["answer_status"],graph["answer_status"])
        self.assertEqual(ref["rendered_answer"],graph["rendered_answer"])
        self.assertEqual([x["name"] for x in ref["tool_trace"]],[x["name"] for x in graph["tool_trace"]])


class AssistantHTTPTests(unittest.IsolatedAsyncioTestCase):
    async def test_concurrent_assistant_request_is_limited(self):
        entered=asyncio.Event()
        release=asyncio.Event()
        class BlockingPlanner:
            mode="test_fixture"
            async def decide(self,context):
                entered.set()
                await release.wait()
                if not context["blocks"]:
                    return tool("get_audit_summary")
                return finish(context["blocks"])
        app=create_app(Settings(),assistant_planner=BlockingPlanner())
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://test") as c:
            report=await exercise(c)
            url="/api/v1/reports/"+report["id"]+"/assistant/ask"
            task=asyncio.create_task(c.post(url,json={"question":"Сводка"}))
            try:
                await asyncio.wait_for(entered.wait(),2)
                busy=await c.post(url,json={"question":"Сводка"})
                self.assertEqual(busy.status_code,429)
            finally:
                release.set()
                response=await task
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.json()["answer_status"],"ANSWERED")
            metrics=(await c.get("/api/v1/metrics")).json()
            self.assertEqual(metrics["assistant"]["count"],1)
            self.assertEqual(metrics["assistant"]["busy_rejections"],1)
            self.assertEqual(metrics["assistant"]["statuses"]["ANSWERED"],1)
            self.assertEqual(metrics["tools"]["get_audit_summary"]["count"],1)

    async def test_actual_report_tools_and_assistant_idempotency(self):
        app=create_app(Settings())
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://test") as c:
            report=await exercise(c)
            url="/api/v1/reports/"+report["id"]
            catalog=await c.get(url+"/tools")
            self.assertEqual(len(catalog.json()["tools"]),5)
            direct=await c.post(url+"/tools/reconcile_invoice",json={"invoice_id":"I-002"})
            self.assertEqual(direct.status_code,200,direct.text)
            self.assertEqual(direct.json()["blocks"][0]["data"]["outstanding_amount"],"120000.00")
            bad=await c.post(url+"/tools/reconcile_invoice",json={"invoice_id":"I-002","report_id":str(uuid4())})
            self.assertEqual(bad.status_code,422)
            question={"question":"Почему I-002 просрочен и какое условие подтверждает расчёт?"}
            asked=await c.post(url+"/assistant/ask",json=question,headers={"Idempotency-Key":"demo"})
            self.assertEqual(asked.status_code,200,asked.text)
            r=asked.json()
            self.assertEqual(r["answer_status"],"ANSWERED")
            again=await c.post(url+"/assistant/ask",json=question,headers={"Idempotency-Key":"demo"})
            self.assertEqual(again.json(),r)
            self.assertEqual(again.headers["X-Idempotent-Replay"],"true")
            conflict=await c.post(url+"/assistant/ask",json={"question":"Сводка"},headers={"Idempotency-Key":"demo"})
            self.assertEqual(conflict.status_code,409)
            trace=await c.get(url+"/assistant/runs/"+r["assistant_run_id"])
            self.assertEqual(trace.status_code,200)
            self.assertNotIn("rendered_answer",trace.json())
            self.assertNotIn("blocks",trace.json())
            self.assertNotIn(question["question"],trace.text)
            cross=await c.get("/api/v1/reports/"+str(uuid4())+"/assistant/runs/"+r["assistant_run_id"])
            self.assertEqual(cross.status_code,404)
            for b in r["blocks"]:
                for eid in b["evidence_ids"]:
                    e=await c.get(f"/api/v1/revisions/{report['revision_id']}/evidence/{eid}")
                    self.assertEqual(e.status_code,200)
            self.assertEqual((await c.get(url)).json(),report)
            response=await c.get("/api/v1/metrics")
            self.assertEqual(response.status_code,200)
            metrics=response.json()
            self.assertEqual(metrics["assistant"]["count"],1)
            self.assertEqual(metrics["assistant"]["replays"],1)
            self.assertEqual(metrics["assistant"]["statuses"]["ANSWERED"],1)
            self.assertEqual(metrics["tools"]["reconcile_invoice"]["count"],3)
            self.assertEqual(metrics["tools"]["reconcile_invoice"]["errors"],1)
            self.assertEqual(metrics["tools"]["search_contract_terms"]["count"],1)
            self.assertFalse(metrics["live_model_enabled"])
            self.assertNotIn(question["question"],response.text)
            self.assertNotIn(report["id"],response.text)

    async def test_live_planner_gate(self):
        class Live:
            mode="live_openai"
        with self.assertRaises(ValueError):
            create_app(Settings(),assistant_planner=Live())
