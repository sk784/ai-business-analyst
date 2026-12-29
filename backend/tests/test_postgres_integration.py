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
