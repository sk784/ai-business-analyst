"""Actual PostgreSQL accounting + explicitly local HTTP model fixtures; zero paid calls."""
import asyncio
from dataclasses import replace
from importlib.util import find_spec
import json
import os
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx

from app.ai.budget import PostgresBudget, amount
from app.ai.simulation import SimulatedModelClient, SimulatedPlanner, OUTPUT_CAP
from app.application.revisions import ServiceError
from app.config import Settings
from app.db.postgres import PostgresRepository
from app.main import create_app
from tests.test_import_api import exercise, assert_golden


def payload():
    return {"model":"fixture-chat","messages":[{"role":"user","content":"synthetic"}]}


def chat(decision, inputs=100, outputs=25):
    return {"choices":[{"finish_reason":"stop","message":{"content":json.dumps(decision)}}],
            "usage":{"prompt_tokens":inputs,"completion_tokens":outputs,"total_tokens":inputs+outputs}}


class FreeModeTests(unittest.IsolatedAsyncioTestCase):
    async def test_default_closed_ignores_api_key(self):
        with patch.dict(os.environ,{"OPENAI_API_KEY":"synthetic-not-a-real-key","LIVE_LLM":"true"}):
            app=create_app(Settings())
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://test") as c:
            config=(await c.get("/api/v1/config")).json()
            budget=(await c.get("/api/v1/ai/budget")).json()
        self.assertFalse(config["live_llm_available"])
        self.assertFalse(config["live_spend_authorized"])
        self.assertEqual(config["budget_mode"],"closed")
        self.assertTrue(budget["blocked"])
        self.assertEqual(budget["actual_spend_usd"],"0.00")
        self.assertEqual(budget["simulated_limit_usd"],"0.000000000")

    async def test_transport_never_accepts_real_http(self):
        ledger=PostgresBudget(PostgresRepository(Settings()),uuid4())
        for transport in (None,httpx.AsyncHTTPTransport()):
            with self.assertRaises(ValueError):
                SimulatedModelClient(ledger,transport)
            if transport is not None:
                await transport.aclose()
        client=SimulatedModelClient(ledger,httpx.MockTransport(lambda r: httpx.Response(500)))
        with self.assertRaises(ValueError):
            create_app(Settings(),assistant_planner=SimulatedPlanner(client))


@unittest.skipUnless(os.getenv("RUN_POSTGRES_INTEGRATION")=="1","requires migrated disposable PostgreSQL")
class BudgetIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.settings=replace(Settings.from_env(),db_required=True,assistant_engine="langgraph")
        self.repo=PostgresRepository(self.settings)

    async def account(self, limit=100_000_000):
        return await PostgresBudget.create_simulation(self.repo,limit)

    async def test_concurrent_reservations_across_connections(self):
        ledger=await self.account(600_000)
        run=uuid4()
        await ledger.claim_run(run)
        async def reserve():
            fresh=PostgresBudget(PostgresRepository(self.settings),ledger.account_id)
            try:
                return await fresh.reserve(run,uuid4(),"planner",100,100)
            except ServiceError as exc:
                return exc.code
        outcomes=await asyncio.gather(*(reserve() for _ in range(6)))
        accepted=[r for r in outcomes if not isinstance(r,str)]
        self.assertEqual(len(accepted),2)
        self.assertEqual(outcomes.count("MODEL_BUDGET_EXCEEDED"),4)
        state=await ledger.summary()
        self.assertEqual(state["simulated_held_usd"],amount(600_000))
        self.assertEqual(state["simulated_available_usd"],amount(0))
        await ledger.settle(accepted[0],50,25)
        self.assertEqual((await ledger.summary())["simulated_spent_usd"],amount(100_000))
        self.assertEqual((await ledger.summary())["simulated_available_usd"],amount(200_000))
        with self.assertRaises(ServiceError) as err:
            await ledger.settle(accepted[0],1,1)
        self.assertEqual(err.exception.code,"MODEL_RESERVATION_CLOSED")

    async def test_zero_budget_and_repeated_call_never_reach_transport(self):
        hits=[]
        def handler(request):
            hits.append(request.url)
            return httpx.Response(200,json=chat({"action":"finish"}))
        zero=await self.account(0)
        run=uuid4()
        await zero.claim_run(run)
        with self.assertRaises(ServiceError) as err:
            await SimulatedModelClient(zero,httpx.MockTransport(handler)).request(run,uuid4(),"planner",payload(),OUTPUT_CAP)
        self.assertEqual(err.exception.code,"MODEL_BUDGET_EXCEEDED")
        self.assertEqual(hits,[])
        ledger=await self.account()
        await ledger.claim_run(run)
        request_id=uuid4()
        await SimulatedModelClient(ledger,httpx.MockTransport(handler)).request(run,request_id,"planner",payload(),OUTPUT_CAP)
        fresh=PostgresBudget(PostgresRepository(self.settings),ledger.account_id)
        with self.assertRaises(ServiceError) as err:
            await SimulatedModelClient(fresh,httpx.MockTransport(handler)).request(run,request_id,"planner",payload(),OUTPUT_CAP)
        self.assertEqual(err.exception.code,"MODEL_REQUEST_DUPLICATE")
        self.assertEqual(len(hits),1)
        self.assertEqual((await fresh.summary())["calls"],1)
        with self.assertRaises(ServiceError) as err:
            await fresh.claim_run(run)
        self.assertEqual(err.exception.code,"MODEL_RUN_DUPLICATE")

    async def test_independent_accounts_and_orphan_reservation_retained(self):
        first=await self.account(300_000)
        second=await self.account(300_000)
        run,request=uuid4(),uuid4()
        await first.claim_run(run)
        await second.claim_run(run)
        await first.reserve(run,request,"planner",100,100)
        # No settlement: simulate disappearance of worker. Restart cannot release it.
        fresh=PostgresBudget(PostgresRepository(self.settings),first.account_id)
        self.assertEqual((await fresh.summary())["pending"],1)
        with self.assertRaises(ServiceError) as err:
            await fresh.reserve(run,uuid4(),"planner",1,0)
        self.assertEqual(err.exception.code,"MODEL_BUDGET_EXCEEDED")
        await second.reserve(run,request,"planner",100,100)
        self.assertEqual((await second.summary())["calls"],1)

    async def test_unknown_usage_and_failure_retains_reservation_and_blocks(self):
        for response in (httpx.Response(503),httpx.Response(200,json={"choices":[]}),
                         httpx.Response(200,json={"usage":{"prompt_tokens":True,"completion_tokens":1}})):
            ledger=await self.account()
            run=uuid4()
            await ledger.claim_run(run)
            hits=[]
            def handler(request):
                hits.append(request.url)
                return response
            client=SimulatedModelClient(ledger,httpx.MockTransport(handler))
            with self.assertRaises(ServiceError) as err:
                await client.request(run,uuid4(),"planner",payload(),OUTPUT_CAP)
            self.assertEqual(err.exception.code,"MODEL_USAGE_UNKNOWN")
            fresh=PostgresBudget(PostgresRepository(self.settings),ledger.account_id)
            state=await fresh.summary()
            self.assertEqual(state["uncertain"],1)
            self.assertTrue(state["blocked"])
            self.assertFalse(state["usage_complete"])
            self.assertNotEqual(state["simulated_held_usd"],amount(0))
            with self.assertRaises(ServiceError) as err:
                await client.request(run,uuid4(),"planner",payload(),OUTPUT_CAP)
            self.assertEqual(err.exception.code,"MODEL_BUDGET_BLOCKED")
            self.assertEqual(len(hits),1)

    async def test_cancelled_transport_keeps_reservation(self):
        ledger=await self.account()
        run=uuid4()
        await ledger.claim_run(run)
        entered=asyncio.Event()
        async def handler(request):
            entered.set()
            await asyncio.sleep(60)
        client=SimulatedModelClient(ledger,httpx.MockTransport(handler))
        task=asyncio.create_task(client.request(run,uuid4(),"planner",payload(),OUTPUT_CAP))
        await asyncio.wait_for(entered.wait(),5)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        state=await ledger.summary()
        self.assertEqual(state["uncertain"],1)
        self.assertTrue(state["blocked"])

    async def test_provider_overrun_is_recorded_not_refunded(self):
        ledger=await self.account()
        run=uuid4()
        await ledger.claim_run(run)
        client=SimulatedModelClient(ledger,httpx.MockTransport(
            lambda req:httpx.Response(200,json=chat({},100,OUTPUT_CAP+1))))
        with self.assertRaises(ServiceError) as err:
            await client.request(run,uuid4(),"planner",payload(),OUTPUT_CAP)
        self.assertEqual(err.exception.code,"MODEL_USAGE_OVERRUN")
        state=await ledger.summary()
        self.assertEqual(state["overruns"],1)
        self.assertEqual(state["simulated_spent_usd"],amount(100*1000+(OUTPUT_CAP+1)*2000))
        self.assertEqual(state["simulated_held_usd"],amount(0))
        self.assertTrue(state["blocked"])

    async def test_embedding_fixture_charges_before_vector_validation(self):
        ledger=await self.account()
        run=uuid4()
        await ledger.claim_run(run)
        def handler(request):
            self.assertEqual(request.url.host,"model.invalid")
            self.assertEqual(request.url.path,"/v1/embeddings")
            return httpx.Response(200,json={"data":[{"index":0,"embedding":[1.0]+[0.0]*1535}],
                                           "usage":{"prompt_tokens":7,"total_tokens":7}})
        client=SimulatedModelClient(ledger,httpx.MockTransport(handler))
        batch=await client.embedding_batch(run,uuid4(),["synthetic text"])
        self.assertEqual(len(batch.vectors[0]),1536)
        self.assertEqual(batch.prompt_tokens,7)
        bad=SimulatedModelClient(ledger,httpx.MockTransport(lambda r:httpx.Response(200,json={
            "data":[{"index":0,"embedding":[1.0]}],"usage":{"prompt_tokens":5,"total_tokens":5}})))
        with self.assertRaises(ServiceError) as err:
            await bad.embedding_batch(run,uuid4(),["synthetic text"])
        self.assertEqual(err.exception.code,"MODEL_RESPONSE_INVALID")
        state=await ledger.summary()
        self.assertEqual(state["settled"],2)
        self.assertEqual(state["input_tokens"],12)
        self.assertEqual(state["simulated_spent_usd"],amount(12_000))

    @unittest.skipUnless(find_spec("langgraph"),"requires actual LangGraph")
    async def test_real_graph_with_durable_simulated_planner_and_http_replay(self):
        ledger=await self.account()
        sent=[]
        def handler(request):
            self.assertEqual(request.url.host,"model.invalid")
            self.assertNotIn("authorization",request.headers)
            body=json.loads(request.content)
            view=json.loads(body["messages"][-1]["content"])
            self.assertNotIn("run_id",view)
            self.assertNotIn("turn",view)
            sent.append(1)
            if len(sent)==1:
                decision={"action":"tool","name":"reconcile_invoice","arguments":{"invoice_id":"I-002"}}
            elif len(sent)==2:
                # An invalid fact reference still consumes reported fixture tokens.
                decision={"action":"finish","status":"ANSWERED","reason":"OK",
                          "selections":[{"template":"invoice","block_id":str(uuid4())}]}
            else:
                decision={"action":"finish","status":"ANSWERED","reason":"OK",
                          "selections":[{"template":b["template"],"block_id":b["block_id"]} for b in view["blocks"]]}
            return httpx.Response(200,json=chat(decision))
        transport=httpx.MockTransport(handler)
        planner=SimulatedPlanner(SimulatedModelClient(ledger,transport))
        app=create_app(self.settings,assistant_planner=planner)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://test") as c:
            report=await exercise(c)
            assert_golden(self,report["result"])
            url="/api/v1/reports/"+report["id"]+"/assistant/ask"
            question={"question":"Почему I-002 просрочен?"}
            self.assertEqual((await c.post(url,json=question)).status_code,422)
            headers={"Idempotency-Key":"simulation-replay"}
            response=await c.post(url,json=question,headers=headers)
            self.assertEqual(response.status_code,200,response.text)
            ans=response.json()
            self.assertEqual(ans["answer_status"],"ANSWERED",ans)
            self.assertIn("120000.00",ans["rendered_answer"])
            self.assertEqual(ans["metrics"]["corrections"],1)
            self.assertEqual(ans["metrics"]["model_requests"],0)
            self.assertEqual(ans["metrics"]["simulation"]["calls"],3)
            self.assertEqual(ans["metrics"]["simulation"]["input_tokens"],300)
            self.assertEqual(ans["metrics"]["simulation"]["simulated_spent_usd"],amount(450_000))
            self.assertEqual(ans["metrics"]["estimated_cost_usd"],"0.00")
            replay=await c.post(url,json=question,headers=headers)
            self.assertEqual(replay.json(),ans)
            self.assertEqual(replay.headers["X-Idempotent-Replay"],"true")
            blocked=await c.post(url,json={"question":"Оплати I-002"},headers={"Idempotency-Key":"forbidden"})
            self.assertEqual(blocked.json()["reason_code"],"FORBIDDEN_ACTION")
            self.assertEqual(blocked.json()["metrics"]["simulation"]["calls"],0)
            state=(await c.get("/api/v1/ai/budget")).json()
            self.assertEqual(state["calls"],3)
            self.assertNotIn(report["id"],json.dumps(state))
        fresh=PostgresBudget(PostgresRepository(self.settings),ledger.account_id)
        app=create_app(self.settings,assistant_planner=SimulatedPlanner(SimulatedModelClient(fresh,transport)))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://test") as c:
            result=await c.post(url,json=question,headers=headers)
            self.assertEqual(result.status_code,409,result.text)
            self.assertEqual(result.json()["error"]["code"],"MODEL_RUN_DUPLICATE")
        self.assertEqual(len(sent),3)
