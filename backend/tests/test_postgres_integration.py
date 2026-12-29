"""Opt-in real PostgreSQL tests against an already migrated disposable database."""
from dataclasses import replace
import asyncio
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
