"""Opt-in real PostgreSQL tests against an already migrated disposable database."""
from dataclasses import replace
import asyncio
from importlib.util import find_spec
import os
import unittest
from uuid import UUID, uuid4

import httpx
from app.config import Settings
from app.main import create_app
from app.db.postgres import PostgresRepository
from app.application.revisions import ServiceError
from app.ingestion.parser import prepare_import
from tests.test_import_api import exercise, assert_golden, inputs, multipart, make_dataset


@unittest.skipUnless(os.getenv("RUN_POSTGRES_INTEGRATION") == "1", "requires migrated PostgreSQL")
class PostgresTests(unittest.IsolatedAsyncioTestCase):
    async def test_full_workflow_restart_and_atomic_rollback(self):
        settings=replace(Settings.from_env(),db_required=True)
        repo=PostgresRepository(settings)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(settings)),base_url="http://test") as c:
            ready=await c.get("/health/ready")
            self.assertEqual(ready.status_code,200,ready.text)
            report=await exercise(c)
            assert_golden(self,report["result"])
            # The same report-backed read-only facade must work over real persisted rows.
            answer=await c.post("/api/v1/reports/"+report["id"]+"/assistant/ask",
                json={"question":"Почему I-002 просрочен и какое условие подтверждает расчёт?"})
            self.assertEqual(answer.status_code,200,answer.text)
            self.assertEqual(answer.json()["answer_status"],"ANSWERED")
            self.assertIn("120000.00",answer.json()["rendered_answer"])
            # Fresh adapter/connection, not an in-memory repository.
            self.assertEqual((await repo.get_report(UUID(report["id"]))).result,report["result"])
            d=await repo.create_dataset("rollback-"+str(uuid4()))
            s=prepare_import(uuid4(),*inputs())
            invoice=replace(s.snapshot.invoices[0],evidence_ids=(str(uuid4()),))
            broken=replace(s,snapshot=replace(s.snapshot,invoices=(invoice,*s.snapshot.invoices[1:])))
            with self.assertRaises(ServiceError):
                await repo.import_revision(d.id,broken,False,None)
            self.assertEqual(await repo.list_revisions(d.id),[])

    async def test_concurrent_import(self):
        settings=replace(Settings.from_env(),db_required=True)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(settings)),base_url="http://test") as c:
            url=await make_dataset(c)
            responses=await asyncio.gather(c.post(url,files=multipart()),c.post(url,files=multipart()))
            self.assertEqual(sorted(r.status_code for r in responses),[200,201])
            self.assertEqual(responses[0].json()["id"],responses[1].json()["id"])

    async def test_pgvector_scope_and_reload(self):
        from tests.test_retrieval import FakeEmbeddingProvider
        from app.retrieval.store import PostgresVectorStore, MemoryVectorStore
        from app.retrieval.service import RetrievalService
        settings=replace(Settings.from_env(),db_required=True)
        repo=PostgresRepository(settings)
        d=await repo.create_dataset("vector-"+str(uuid4()))
        revision,_=await repo.import_revision(d.id,prepare_import(uuid4(),*inputs()),False,None)
        doc=next(x for x in revision.source.documents if x.contract_hint=="C-002")
        provider=FakeEmbeddingProvider()
        pg=RetrievalService(PostgresVectorStore(repo),provider)
        indexed=await pg.index_document(revision,doc.id)
        self.assertEqual(indexed["new_chunks"],2)
        # New repository + connection verifies persisted vector cache, not Python memory.
        fresh=RetrievalService(PostgresVectorStore(PostgresRepository(settings)),FakeEmbeddingProvider())
        self.assertEqual((await fresh.index_document(revision,doc.id))["new_chunks"],0)
        result=await fresh.search(revision,"Срок оплаты C-002",mode="semantic")
        self.assertEqual(result["ranking"],"pgvector_exact_cosine")
        self.assertEqual(result["embedding_mode"],"test_fixture")
        self.assertTrue(result["hits"])
        self.assertTrue(all(h["document_id"]==str(doc.id) for h in result["hits"]))
        # Compare pgvector's actual ordering/scores with independent Python cosine.
        mem=RetrievalService(MemoryVectorStore(),FakeEmbeddingProvider())
        await mem.index_document(revision,doc.id)
        expected=await mem.search(revision,"Срок оплаты C-002",mode="semantic")
        self.assertEqual([h["chunk_id"] for h in result["hits"]],[h["chunk_id"] for h in expected["hits"]])
        for a,b in zip(result["hits"],expected["hits"]):
            self.assertAlmostEqual(a["score"],b["score"],places=5)
        d2=await repo.create_dataset("vector-other-"+str(uuid4()))
        other,_=await repo.import_revision(d2.id,prepare_import(uuid4(),*inputs()),False,None)
        with self.assertRaises(ServiceError) as err:
            await fresh.search(other,"Срок оплаты C-002",mode="semantic")
        self.assertEqual(err.exception.code,"INDEX_REQUIRED")

    async def test_pgvector_mixed_dimensions_and_constraints(self):
        from tests.test_retrieval import FakeEmbeddingProvider
        from app.retrieval.embeddings import EmbeddingBatch
        from app.retrieval.store import PostgresVectorStore
        from app.retrieval.service import RetrievalService
        class Fixture1024:
            mode = "test_fixture"
            model = "fixture-1024"
            dimensions = 1024
            async def embed(self, texts):
                return EmbeddingBatch(tuple(tuple([1.0] + [0.0]*1023) for _ in texts), None)
        repo = PostgresRepository(replace(Settings.from_env(), db_required=True))
        d = await repo.create_dataset("mixed-vectors-" + str(uuid4()))
        rev, _ = await repo.import_revision(d.id, prepare_import(uuid4(), *inputs()), False, None)
        doc = next(x for x in rev.source.documents if x.contract_hint == "C-002")
        a = RetrievalService(PostgresVectorStore(repo), FakeEmbeddingProvider())
        b = RetrievalService(PostgresVectorStore(repo, 1024), Fixture1024())
        for service in (a,b):
            self.assertEqual((await service.index_document(rev,doc.id))["new_chunks"], 2)
            self.assertEqual(len((await service.search(rev,"Срок C-002", mode="semantic"))["hits"]), 2)
        async with repo.connection() as c:
            rows = await c.fetch("SELECT dimensions, vector_dims(embedding) AS actual FROM chunk_embeddings WHERE revision_id=$1", rev.id)
            self.assertEqual(sorted((r["dimensions"],r["actual"]) for r in rows), [(1024,1024)]*2+[(1536,1536)]*2)
            # SQL constraint rejects dimension metadata inconsistent with actual vector.
            import asyncpg
            with self.assertRaises(asyncpg.CheckViolationError):
                await c.execute("UPDATE chunk_embeddings SET dimensions=1536 WHERE revision_id=$1 AND dimensions=1024", rev.id)

    @unittest.skipUnless(find_spec("langgraph"),"requires actual LangGraph")
    async def test_real_postgres_with_langgraph(self):
        settings=replace(Settings.from_env(),db_required=True,assistant_engine="langgraph")
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(settings)),base_url="http://test") as c:
            self.assertEqual((await c.get("/health/ready")).status_code,200)
            config=(await c.get("/api/v1/config")).json()
            self.assertEqual(config["storage"],"postgresql")
            self.assertEqual(config["assistant_engine"],"langgraph")
            self.assertFalse(config["live_llm_available"])
            report=await exercise(c)
            assert_golden(self,report["result"])
        # A fresh application has no prior process-local state; reload report from SQL.
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(settings)),base_url="http://test") as c:
            url="/api/v1/reports/"+report["id"]
            self.assertEqual((await c.get(url)).json(),report)
            question={"question":"Почему I-002 просрочен и какое условие подтверждает расчёт?"}
            response=await c.post(url+"/assistant/ask",json=question,headers={"Idempotency-Key":"graph-pg"})
            self.assertEqual(response.status_code,200,response.text)
            answer=response.json()
            self.assertEqual(answer["engine"],"langgraph")
            self.assertEqual(answer["answer_status"],"ANSWERED")
            self.assertIn("120000.00",answer["rendered_answer"])
            self.assertEqual(answer["metrics"]["model_requests"],0)
            self.assertEqual([t["name"] for t in answer["tool_trace"]],["reconcile_invoice","search_contract_terms"])
            self.assertTrue(answer["blocks"])
            for b in answer["blocks"]:
                for eid in b["evidence_ids"]:
                    evidence=await c.get(f"/api/v1/revisions/{report['revision_id']}/evidence/{eid}")
                    self.assertEqual(evidence.status_code,200,evidence.text)
            replay=await c.post(url+"/assistant/ask",json=question,headers={"Idempotency-Key":"graph-pg"})
            self.assertEqual(replay.json(),answer)
            self.assertEqual(replay.headers["X-Idempotent-Replay"],"true")
            trace=await c.get(url+"/assistant/runs/"+answer["assistant_run_id"])
            self.assertEqual(trace.status_code,200)
            self.assertNotIn(question["question"],trace.text)
