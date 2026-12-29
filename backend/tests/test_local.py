"""No network in these unit tests: mock transport verifies the local boundary."""
import unittest
import json

import httpx

from app.ai.local import LocalPlanner, LocalEmbeddingProvider, CHAT_MODEL, EMBED_MODEL
from app.application.revisions import ServiceError
from app.config import Settings
from app.main import create_app
from app.assistant.workflow import Workflow
from tests.test_assistant import fixture


def context():
    return {"run_id": "test", "question": "Остаток I-002?", "tools": [], "blocks": [], "last_error": None}


class LocalTests(unittest.IsolatedAsyncioTestCase):
    async def test_planner_real_protocol_and_metrics(self):
        requests = []
        def handler(r):
            requests.append(str(r.url))
            payload = json.loads(r.content)
            self.assertEqual(payload["model"], CHAT_MODEL)
            self.assertNotIn("Authorization", r.headers)
            number = 1 if len(requests) == 1 else 0
            return httpx.Response(200, json={"model": CHAT_MODEL, "choices": [{
                "finish_reason": "stop", "message": {"content": str(number)}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 1}})
        f = fixture()
        planner = LocalPlanner(httpx.MockTransport(handler))
        ans = await Workflow().run(f, planner, "Остаток I-002?")
        self.assertEqual(ans["answer_status"], "ANSWERED")
        self.assertIn("120000.00", ans["rendered_answer"])
        self.assertEqual(ans["metrics"]["model_requests"], 2)
        self.assertEqual(ans["metrics"]["input_tokens"], 20)
        self.assertEqual(ans["metrics"]["estimated_cost_usd"], "0.00")
        self.assertEqual(requests, ["http://127.0.0.1:8085/v1/chat/completions"] * 2)

    async def test_bad_choice_and_redirect_fail_closed(self):
        for response in [httpx.Response(302, headers={"Location": "https://evil.invalid"}),
                         httpx.Response(200, json={"model": CHAT_MODEL, "choices": [{
                             "finish_reason": "stop", "message": {"content": "99"}}]})]:
            with self.assertRaises(ServiceError):
                await LocalPlanner(httpx.MockTransport(lambda r: response)).decide(context())

    async def test_embedding_dimensions_and_query_instruction(self):
        def handler(r):
            self.assertEqual(str(r.url), "http://127.0.0.1:8086/v1/embeddings")
            self.assertIn("Instruct:", json.loads(r.content)["input"][0])
            return httpx.Response(200, json={"model": EMBED_MODEL, "data": [{"index": 0, "embedding": [0.1]*1024}],
                                              "usage": {"prompt_tokens": 3}})
        provider = LocalEmbeddingProvider(httpx.MockTransport(handler))
        self.assertEqual(len((await provider.embed_query(["тест"])).vectors[0]), 1024)
        with self.assertRaises(ServiceError):
            await LocalEmbeddingProvider(httpx.MockTransport(lambda r: httpx.Response(200, json={
                "model": EMBED_MODEL, "data": [{"index": 0, "embedding": [0.1]*1536}]}))).embed(["test"])

    async def test_explicit_opt_in(self):
        self.assertFalse(create_app(Settings()).state.assistant.local)
        with self.assertRaises(ValueError):
            create_app(Settings(), assistant_planner=LocalPlanner())
        app = create_app(Settings(local_planner=True, local_embeddings=True))
        self.assertTrue(app.state.assistant.local)
        self.assertEqual(app.state.retrieval.store.dimensions, 1024)
        self.assertFalse((await app.state.assistant.budget_summary())["live_spend_authorized"])
