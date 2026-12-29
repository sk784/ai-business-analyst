"""Real MCP SDK subprocess + real HTTP backend; separate boundary unit tests."""
import asyncio
from copy import deepcopy
from datetime import timedelta
import importlib.util
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx

from app.mcp_adapter.bridge import BridgeError, ReportBridge, MAX_RESPONSE_BYTES
from app.observability.metrics import MetricsRegistry, SAMPLE_WINDOW
from tests.test_import_api import exercise, GOLD

SDK=importlib.util.find_spec("mcp") is not None


def envelope(rid,rev=None,name="get_audit_summary"):
    return {"report_id":str(rid),"revision_id":str(rev or uuid4()),"as_of":"2026-12-28",
        "currency":"RUB","rule_version":"v1.0","completeness_declared":True,"preliminary":False,
        "tool":name,"blocks":[{"block_id":str(uuid4()),"template":"summary","data":GOLD["summary"],
                              "evidence_ids":[],"incomplete":False,"evidence_truncated":False}]}


class BridgeTests(unittest.IsolatedAsyncioTestCase):
    async def test_fixed_url_and_validation_before_network(self):
        rid=uuid4()
        requests=[]
        body=envelope(rid)
        def handler(req):
            requests.append(req)
            return httpx.Response(200,json=body)
        async with ReportBridge(rid,4321,transport=httpx.MockTransport(handler)) as bridge:
            for name,args,code in (
                ("get_audit_summary",{"report_id":str(uuid4())},"INVALID_TOOL_ARGS"),
                ("get_audit_summary",{"url":"http://example.invalid"},"INVALID_TOOL_ARGS"),
                ("reconcile_invoice",{"invoice_id":123},"INVALID_TOOL_ARGS"),
                ("list_findings",{"limit":True},"INVALID_TOOL_ARGS"),
                ("execute_sql",{"sql":"DELETE"},"TOOL_NOT_ALLOWED"),
            ):
                with self.subTest(name=name),self.assertRaises(BridgeError) as err:
                    await bridge.call(name,args)
                self.assertEqual(err.exception.code,code)
            self.assertEqual(requests,[])
            result=await bridge.call("get_audit_summary",{})
            self.assertEqual(result["blocks"][0]["data"],GOLD["summary"])
        self.assertEqual(len(requests),1)
        self.assertEqual(str(requests[0].url),f"http://127.0.0.1:4321/api/v1/reports/{rid}/tools/get_audit_summary")
        self.assertEqual(requests[0].method,"POST")
        self.assertEqual(json.loads(requests[0].content),{})

    async def test_response_scope_and_revision_pin(self):
        rid,rev=uuid4(),uuid4()
        body=envelope(rid,rev)
        async with ReportBridge(rid,transport=httpx.MockTransport(lambda r:httpx.Response(200,json=body))) as b:
            await b.call("get_audit_summary",{})
            for key,value in (
                ("revision_id",str(uuid4())),("report_id",str(uuid4())),
                ("as_of","2026-12-29"),("rule_version","changed"),
                ("completeness_declared",False),("preliminary",True)
            ):
                old=body[key]; body[key]=value
                with self.assertRaises(BridgeError) as err:
                    await b.call("get_audit_summary",{})
                self.assertEqual(err.exception.code,"BACKEND_SCOPE_MISMATCH")
                body[key]=old
            self.assertEqual((await b.call("get_audit_summary",{}))["revision_id"],str(rev))

    async def test_bad_envelope_and_tool_mismatch(self):
        rid=uuid4()
        base=envelope(rid)
        variants=[]
        x=deepcopy(base);x["tool"]="get_overdue";variants.append((x,"BACKEND_SCOPE_MISMATCH"))
        x=deepcopy(base);x["as_of"]="2026-02-31";variants.append((x,"BACKEND_INVALID_RESPONSE"))
        x=deepcopy(base);x["blocks"][0]["template"]="invoice";variants.append((x,"BACKEND_INVALID_RESPONSE"))
        x=deepcopy(base);x["blocks"]*=2;variants.append((x,"BACKEND_INVALID_RESPONSE"))
        x=deepcopy(base);x["blocks"][0]["evidence_ids"]=["fiction"];variants.append((x,"BACKEND_INVALID_RESPONSE"))
        x=deepcopy(base);x["currency"]="USD";variants.append((x,"BACKEND_INVALID_RESPONSE"))
        for body,code in variants:
            async with ReportBridge(rid,transport=httpx.MockTransport(lambda _:httpx.Response(200,json=body))) as b:
                with self.assertRaises(BridgeError) as err:
                    await b.call("get_audit_summary",{})
                self.assertEqual(err.exception.code,code)

    async def test_redirect_size_and_error_redaction(self):
        rid=uuid4(); requests=[]
        cases=[
            (httpx.Response(302,headers={"Location":"http://example.invalid"}),"BACKEND_INVALID_RESPONSE"),
            (httpx.Response(200,headers={"Content-Type":"application/json"},content=b" "* (MAX_RESPONSE_BYTES+1)),"BACKEND_RESPONSE_LIMIT"),
            (httpx.Response(200,headers={"Content-Type":"application/json"},content=b"not json SECRET"),"BACKEND_INVALID_RESPONSE"),
            (httpx.Response(500,json={"error":{"code":"SECRET","message":"SENSITIVE"}}),"BACKEND_UNAVAILABLE"),
            (httpx.Response(404,json={"error":{"code":"INVOICE_NOT_FOUND","message":"SENSITIVE"}}),"INVOICE_NOT_FOUND"),
            (httpx.Response(404,json={"error":{"code":"NOT_FOUND","message":"SENSITIVE"}}),"REPORT_NOT_FOUND"),
        ]
        for response,code in cases:
            def handler(req):
                requests.append(str(req.url));return response
            async with ReportBridge(rid,transport=httpx.MockTransport(handler)) as b:
                with self.assertRaises(BridgeError) as err:
                    await b.call("get_audit_summary",{})
                self.assertEqual(err.exception.code,code)
                self.assertNotIn("SECRET",str(err.exception))
                self.assertNotIn("SENSITIVE",str(err.exception))
        self.assertEqual(len(requests),len(cases))
        self.assertTrue(all(x.startswith("http://127.0.0.1:") for x in requests))

    async def test_busy_timeout_no_retry(self):
        rid=uuid4();entered=asyncio.Event();release=asyncio.Event();count=0
        async def handler(req):
            nonlocal count
            count+=1;entered.set()
            await release.wait()
            return httpx.Response(200,json=envelope(rid))
        async with ReportBridge(rid,transport=httpx.MockTransport(handler)) as b:
            task=asyncio.create_task(b.call("get_audit_summary",{}))
            try:
                await asyncio.wait_for(entered.wait(),1)
                with self.assertRaises(BridgeError) as err:
                    await b.call("get_audit_summary",{})
                self.assertEqual(err.exception.code,"MCP_BUSY")
            finally:
                release.set()
                await task
        self.assertEqual(count,1)
        release.clear()
        async with ReportBridge(rid,transport=httpx.MockTransport(handler)) as b:
            with patch("app.mcp_adapter.bridge.CALL_TIMEOUT",0.01):
                with self.assertRaises(BridgeError) as err:
                    await b.call("get_audit_summary",{})
                self.assertEqual(err.exception.code,"BACKEND_TIMEOUT")
        self.assertEqual(count,2)


class MetricsTests(unittest.TestCase):
    def test_bounded_window_percentiles_and_fixed_labels(self):
        m=MetricsRegistry()
        self.assertIsNone(m.snapshot()["tools"]["get_audit_summary"]["p95_ms"])
        for n in range(1,201):
            m.record_tool("get_audit_summary",float(n),n%2==0)
        m.record_tool("private-token-or-doc",1,True)
        m.record_run("ANSWERED",4)
        m.record_run("ERROR",9)
        m.replay();m.busy()
        snap=m.snapshot()
        series=snap["tools"]["get_audit_summary"]
        self.assertEqual(series["count"],200)
        self.assertEqual(series["errors"],100)
        self.assertEqual(series["sample_count"],SAMPLE_WINDOW)
        self.assertEqual(series["p50_ms"],136)
        self.assertEqual(series["p95_ms"],194)
        self.assertEqual(snap["tools"]["unknown_tool"]["count"],1)
        self.assertNotIn("private-token-or-doc",str(snap))
        self.assertEqual(snap["assistant"]["statuses"]["ANSWERED"],1)
        self.assertEqual(snap["assistant"]["errors"],1)
        self.assertEqual(snap["assistant"]["replays"],1)
        self.assertEqual(snap["assistant"]["busy_rejections"],1)


@unittest.skipUnless(SDK,"optional real MCP SDK unavailable")
class ProtocolTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_stdio_mcp_client_to_real_backend(self):
        from mcp import ClientSession
        from mcp.client.stdio import stdio_client, StdioServerParameters
        from app.assistant.contracts import ARGUMENTS
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0));port=sock.getsockname()[1]
        cwd=str(Path(__file__).resolve().parents[1])
        backend=subprocess.Popen([sys.executable,"-m","uvicorn","app.main:app",
            "--host","127.0.0.1","--port",str(port),"--log-level","warning"],
            cwd=cwd,env={**os.environ,"DB_REQUIRED":"false","ASSISTANT_ENGINE":"reference"},
            stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}",trust_env=False) as http:
                for _ in range(80):
                    try:
                        if (await http.get("/health/live")).status_code==200:
                            break
                    except httpx.RequestError:
                        pass
                    await asyncio.sleep(.1)
                else:
                    self.fail("backend startup failed")
                report=await exercise(http)
                rid=report["id"]
                before=(await http.get("/api/v1/metrics")).json()
                params=StdioServerParameters(command=sys.executable,
                    args=["-m","app.mcp_adapter.server","--report-id",rid,"--port",str(port)],cwd=cwd)
                async with asyncio.timeout(35):
                    async with stdio_client(params) as (read,write):
                        async with ClientSession(read,write,read_timeout_seconds=timedelta(seconds=15)) as session:
                            init=await session.initialize()
                            self.assertEqual(init.serverInfo.name,"ai-business-analyst")
                            discovered=(await session.list_tools()).tools
                            self.assertEqual({t.name for t in discovered},set(ARGUMENTS))
                            self.assertEqual(len(discovered),5)
                            for t in discovered:
                                self.assertTrue(t.annotations.readOnlyHint)
                                self.assertFalse(t.annotations.destructiveHint)
                                self.assertFalse(t.inputSchema.get("additionalProperties"))
                                self.assertNotIn("report_id",t.inputSchema.get("properties",{}))
                                self.assertEqual(t.outputSchema["type"],"object")
                            known=[
                                ("get_audit_summary",{},"summary","total_outstanding","245000.00"),
                                ("reconcile_invoice",{"invoice_id":"I-002"},"invoice","overdue_amount","120000.00"),
                                ("get_overdue",{},"overdue","total_overdue","120000.00"),
                                ("list_findings",{"type":"SUSPECTED_DUPLICATE_PAYMENT"},"findings","count",1),
                                ("search_contract_terms",{"query":"10 календарных дней","contract_id":"C-002"},"contract_term","calendar_days",10),
                                ("reconcile_invoice",{"invoice_id":"I-006"},"invoice","overdue_amount",None),
                            ]
                            all_refs=set()
                            for name,args,template,key,value in known:
                                result=await session.call_tool(name,args)
                                self.assertFalse(result.isError,(name,result.content))
                                obj=result.structuredContent
                                self.assertEqual(obj["report_id"],rid)
                                self.assertEqual(obj["revision_id"],report["revision_id"])
                                self.assertEqual(obj["as_of"],report["as_of"])
                                matching=next(b for b in obj["blocks"] if b["template"]==template)
                                self.assertEqual(matching["data"][key],value)
                                for b in obj["blocks"]:
                                    all_refs.update(b["evidence_ids"])
                            self.assertGreaterEqual(len(all_refs),4)
                            for name,args,code in (
                                ("get_audit_summary",{"report_id":str(uuid4())},"INVALID_TOOL_ARGS"),
                                ("pay_invoice",{"invoice_id":"I-002"},"TOOL_NOT_ALLOWED"),
                                ("reconcile_invoice",{"invoice_id":"I-999"},"INVOICE_NOT_FOUND"),
                                ("list_findings",{"limit":True},"INVALID_TOOL_ARGS"),
                            ):
                                error=await session.call_tool(name,args)
                                self.assertTrue(error.isError)
                                self.assertEqual(json.loads(error.content[0].text)["error"]["code"],code)
                            # The same session remains usable after tool errors.
                            again=await session.call_tool("get_audit_summary",{})
                            self.assertEqual(again.structuredContent["blocks"][0]["data"],GOLD["summary"])
                        for eid in all_refs:
                            self.assertEqual((await http.get(
                                f"/api/v1/revisions/{report['revision_id']}/evidence/{eid}")).status_code,200)
                    # A separate MCP process bound to a nonexistent report must not fall back.
                    params2=StdioServerParameters(command=sys.executable,args=["-m","app.mcp_adapter.server",
                        "--report-id",str(uuid4()),"--port",str(port)],cwd=cwd)
                    async with stdio_client(params2) as (read,write):
                        async with ClientSession(read,write,read_timeout_seconds=timedelta(seconds=15)) as session:
                            await session.initialize()
                            error=await session.call_tool("get_audit_summary",{})
                            self.assertTrue(error.isError)
                            self.assertEqual(json.loads(error.content[0].text)["error"]["code"],"REPORT_NOT_FOUND")
                after=(await http.get("/api/v1/metrics")).json()
                self.assertEqual(after["tools"]["get_audit_summary"]["count"]-before["tools"]["get_audit_summary"]["count"],2)
                self.assertEqual(after["tools"]["reconcile_invoice"]["count"]-before["tools"]["reconcile_invoice"]["count"],3)
                self.assertEqual(after["tools"]["reconcile_invoice"]["errors"]-before["tools"]["reconcile_invoice"]["errors"],1)
                self.assertEqual(after["assistant"]["count"],before["assistant"]["count"])
                self.assertNotIn(rid,str(after))
                # Exercise the actual CLI documented in README, not only a test-only client.
                cli=await asyncio.create_subprocess_exec(sys.executable,"-m","app.mcp_adapter.client",
                    "--report-id",rid,"--port",str(port),"--invoice-id","I-002",cwd=cwd,
                    stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.PIPE)
                try:
                    stdout,stderr=await asyncio.wait_for(cli.communicate(),25)
                except TimeoutError:
                    cli.kill()
                    await cli.wait()
                    raise
                self.assertEqual(cli.returncode,0,stderr.decode())
                self.assertIn(b'"overdue_amount": "120000.00"',stdout)
                self.assertEqual((await http.get(f"/api/v1/reports/{rid}")).json(),report)
                print("MCP initialize/list_tools/5 tools/structuredContent/unknown ID/forbidden tool/evidence/pinning: PASS")
        finally:
            backend.terminate()
            try:
                await asyncio.to_thread(backend.wait,5)
            except subprocess.TimeoutExpired:
                backend.kill()
                await asyncio.to_thread(backend.wait)
