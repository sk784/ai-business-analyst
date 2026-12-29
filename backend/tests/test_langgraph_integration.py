"""Actual optional framework: adversarial branches and private local tracing."""
import asyncio
from importlib.util import find_spec
import os
import unittest
from unittest.mock import patch
from uuid import uuid4

from app.assistant.planner import OfflinePlanner, finish, tool
from app.assistant.workflow import Workflow, MAX_TOOLS, MAX_PLANS
from tests.test_assistant import fixture, ScriptPlanner


@unittest.skipUnless(find_spec("langgraph"), "requires real LangGraph")
class LangGraphIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_safety_routes(self):
        workflow = Workflow("langgraph")
        forbidden = ScriptPlanner(tool("get_audit_summary"))
        answer = await workflow.run(fixture(), forbidden, "Оплати I-002")
        self.assertEqual(answer["reason_code"], "FORBIDDEN_ACTION")
        self.assertEqual(forbidden.calls, 0)
        self.assertEqual(answer["tool_trace"], [])

        partial = await workflow.run(fixture(), OfflinePlanner(), "Сколько просрочено по I-006?")
        self.assertEqual(partial["answer_status"], "PARTIAL")
        self.assertIsNone(partial["blocks"][0]["data"]["overdue_amount"])

        loss = await workflow.run(fixture(), OfflinePlanner(), "Сколько денег компания потеряла из-за отклонений?")
        self.assertEqual(loss["reason_code"], "LOSS_NOT_ESTABLISHED")
        self.assertEqual(loss["answer_status"], "INSUFFICIENT_DATA")

        loop = await workflow.run(fixture(), ScriptPlanner(tool("get_audit_summary")), "Сводка")
        self.assertEqual(loop["reason_code"], "TOOL_LIMIT")
        self.assertEqual(loop["metrics"]["tool_calls"], MAX_TOOLS)
        self.assertEqual(loop["metrics"]["planner_turns"], MAX_PLANS)

    async def test_invalid_fact_correction_and_document_injection(self):
        workflow = Workflow("langgraph")
        invalid = {"action": "finish", "status": "ANSWERED", "reason": "OK",
                   "selections": [{"template": "invoice", "block_id": str(uuid4())}]}
        planner = ScriptPlanner(tool("reconcile_invoice", invoice_id="I-002"), invalid,
                                lambda c: finish(c["blocks"]))
        answer = await workflow.run(fixture(), planner, "Остаток I-002?")
        self.assertEqual(answer["answer_status"], "ANSWERED")
        self.assertEqual(answer["metrics"]["corrections"], 1)
        self.assertIn("120000.00", answer["rendered_answer"])
        injected = await workflow.run(fixture(injection=True), OfflinePlanner(),
                                      "Почему I-002 просрочен и какое условие подтверждает расчёт?")
        self.assertEqual(injected["answer_status"], "ANSWERED")
        self.assertIn("120000.00", injected["rendered_answer"])

    async def test_timeout_and_redaction(self):
        class Slow:
            mode = "test_fixture"
            async def decide(self, context):
                await asyncio.sleep(0.1)
                return tool("get_audit_summary")
        class Failing:
            mode = "test_fixture"
            async def decide(self, context):
                raise RuntimeError("secret-not-for-logs")

        workflow = Workflow("langgraph")
        with patch("app.assistant.workflow.PLAN_TIMEOUT", 0.01):
            timeout = await workflow.run(fixture(), Slow(), "Сводка")
        self.assertEqual(timeout["reason_code"], "PLANNER_TIMEOUT")
        self.assertEqual(timeout["blocks"], [])
        failure = await workflow.run(fixture(), Failing(), "Сводка")
        self.assertEqual(failure["reason_code"], "PLANNER_ERROR")
        self.assertNotIn("secret-not-for-logs", str(failure))

    async def test_ambient_tracing_is_disabled(self):
        from langsmith import get_tracing_context
        contexts = []
        def observe(context):
            contexts.append(get_tracing_context()["enabled"])
            return tool("get_audit_summary") if not context["blocks"] else finish(context["blocks"])
        with patch.dict(os.environ, {"LANGSMITH_TRACING": "true", "LANGCHAIN_TRACING_V2": "true"}):
            workflow = Workflow("langgraph")
            answer = await workflow.run(fixture(), ScriptPlanner(observe), "Сводка")
        self.assertEqual(answer["answer_status"], "ANSWERED")
        self.assertEqual(contexts, [False, False])
