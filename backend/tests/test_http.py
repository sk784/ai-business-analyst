"""HTTP contracts using the ASGI transport; no DB service is assumed."""
import unittest

import httpx

from app.config import Settings
from app.main import create_app


def client(settings=None, fake_probe=None):
    app = create_app(settings or Settings()) if fake_probe is None else create_app(settings, fake_probe)
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


class HealthTests(unittest.IsolatedAsyncioTestCase):
    async def test_offline_liveness_readiness_config(self):
        async with client() as c:
            self.assertEqual((await c.get("/health/live")).json(), {"status": "alive"})
            result = await c.get("/health/ready")
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.json()["database"], "not_configured")
            self.assertEqual(result.json()["mode"], "offline_core")
            cfg = (await c.get("/api/v1/config")).json()
            self.assertFalse(cfg["import_available"])
            self.assertFalse(cfg["reports_api_available"])
            self.assertEqual(cfg["ai_mode"], "not_implemented")
            self.assertNotIn("postgres_password", cfg)
            self.assertEqual((await c.get("/openapi.json")).status_code, 200)

    async def test_database_required_success_with_injected_probe(self):
        async def fake_probe(settings):
            self.assertTrue(settings.db_required)
        async with client(Settings(db_required=True), fake_probe) as c:
            result = await c.get("/health/ready")
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.json()["database"], "ready")

    async def test_database_failure_redacted(self):
        async def fake_probe(settings):
            raise RuntimeError("secret not for clients")
        async with client(Settings(db_required=True), fake_probe) as c:
            result = await c.get("/health/ready")
            self.assertEqual(result.status_code, 503)
            self.assertNotIn("secret", result.text)
            self.assertEqual((await c.get("/health/live")).status_code, 200)

    async def test_no_unimplemented_report_route(self):
        async with client() as c:
            self.assertEqual((await c.post("/api/v1/reports", json={})).status_code, 404)
