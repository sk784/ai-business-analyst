"""Shared bounded state machine; reference engine and optional actual LangGraph."""
from copy import deepcopy
from dataclasses import dataclass,field
import asyncio
import json
import time
from typing import TypedDict,Any

from pydantic import ValidationError

from app.application.revisions import ServiceError
from .contracts import DECISION,ToolCall,Finish,tool_catalog
from .planner import FORBIDDEN,LOSS
from .render import render_answer

MAX_TOOLS=4
MAX_PLANS=5
MAX_CORRECTIONS=1
MAX_CONTEXT_BYTES=48_000
PLAN_TIMEOUT=10
TOOL_TIMEOUT=10
RUN_TIMEOUT=45


@dataclass
class Session:
    facade: Any
    planner: Any
    question: str
    engine: str
    started: float=field(default_factory=time.monotonic)
    registry: dict=field(default_factory=dict)
    trace: list=field(default_factory=list)
    tool_calls: int=0
    model_turns: int=0
    corrections: int=0
    last_error: str|None=None
    had_tool_error: bool=False
    decision: Any=None
    answer: dict|None=None

    def view(self):
        return {"run_id":str(self.facade.run_id),"turn":self.model_turns,"question":self.question,"report":self.facade.metadata,
                "catalog":tool_catalog(),"blocks":[b.json() for b in self.registry.values()],
                "tools":deepcopy(self.trace),"last_error":self.last_error,
                "remaining_tools":MAX_TOOLS-self.tool_calls,
                "remaining_turns":MAX_PLANS-self.model_turns}

    def complete(self,status,reason,blocks=()):
        # Backend, not planner, determines minimum-safe status.
        if reason=="FORBIDDEN_ACTION":
            status,blocks="INSUFFICIENT_DATA",()
        elif LOSS.search(self.question) and status!="ERROR":
            status,reason="INSUFFICIENT_DATA","LOSS_NOT_ESTABLISHED"
        elif status=="ANSWERED" and (any(b.incomplete for b in blocks) or
                                    self.facade.metadata["preliminary"] or self.had_tool_error):
            status,reason="PARTIAL","NOT_ENOUGH_INFORMATION"
        elapsed=round((time.monotonic()-self.started)*1000,2)
        self.answer={"assistant_run_id":str(self.facade.run_id),**self.facade.metadata,
                     "answer_status":status,"reason_code":reason,
                     "rendered_answer":render_answer(status,reason,blocks,self.facade.metadata),
                     "blocks":[b.json() for b in blocks],
                     "limitations":list(self.facade.result["limitations"]),
                     "planner_mode":self.planner.mode,"engine":self.engine,
                     "metrics":{"duration_ms":elapsed,"planner_turns":self.model_turns,
                                "tool_calls":self.tool_calls,"corrections":self.corrections,
                                "model_requests":0 if self.planner.mode in ("offline_rules","test_fixture","budgeted_simulation") else None,
                                "input_tokens":None,"output_tokens":None,
                                "estimated_cost_usd":"0.00" if self.planner.mode in ("offline_rules","test_fixture","budgeted_simulation") else None},
                     "tool_trace":deepcopy(self.trace)}
        if self.planner.mode == "local_llamacpp":
            self.answer["metrics"].update(self.planner.metrics(self.facade.run_id))
        return "end"

    def correction(self,reason):
        if self.corrections<MAX_CORRECTIONS and self.model_turns<MAX_PLANS:
            self.corrections+=1
            self.last_error=reason
            return "plan"
        return self.complete("ERROR",reason)

    async def plan(self):
        if FORBIDDEN.search(self.question):
            return self.complete("INSUFFICIENT_DATA","FORBIDDEN_ACTION")
        if self.planner.mode == "local_llamacpp" and not self.trace:
            try:
                self.facade.question_scope(self.question)
            except ServiceError as exc:
                return self.complete("INSUFFICIENT_DATA",exc.code)
        if self.model_turns>=MAX_PLANS:
            return self.complete("ERROR","PLAN_LIMIT")
        self.model_turns+=1
        try:
            raw=await asyncio.wait_for(self.planner.decide(self.view()),145 if self.planner.mode == "local_llamacpp" else PLAN_TIMEOUT)
            # Do not allow arbitrary extra prose, numbers, evidence, report IDs or actions.
            self.decision=DECISION.validate_python(raw)
        except asyncio.TimeoutError:
            return self.complete("ERROR","PLANNER_TIMEOUT")
        except ValidationError:
            return self.correction("INVALID_DECISION")
        except ServiceError as exc:
            # Only bounded public reason codes from our budget/transport boundary.
            safe={"MODEL_BUDGET_EXCEEDED","MODEL_BUDGET_BLOCKED","MODEL_REQUEST_DUPLICATE",
                  "MODEL_USAGE_UNKNOWN","MODEL_USAGE_OVERRUN","MODEL_RESPONSE_INVALID",
                  "MODEL_CONTEXT_LIMIT","MODEL_LOCAL_UNAVAILABLE","DATABASE_UNAVAILABLE"}
            return self.complete("ERROR",exc.code if exc.code in safe else "PLANNER_ERROR")
        except Exception:
            return self.complete("ERROR","PLANNER_ERROR")
        return "tool" if isinstance(self.decision,ToolCall) else "validate"

    async def invoke_tool(self):
        call=self.decision
        if self.tool_calls>=MAX_TOOLS:
            return self.complete("ERROR","TOOL_LIMIT")
        self.tool_calls+=1
        t=time.monotonic()
        try:
            arguments=self.facade.constrain_question(self.question,call.name,call.arguments)
            blocks=await asyncio.wait_for(self.facade.call(call.name,arguments),TOOL_TIMEOUT)
            combined=[b.json() for b in (*self.registry.values(),*blocks)]
            if len(json.dumps(combined,ensure_ascii=False).encode())>MAX_CONTEXT_BYTES:
                raise ServiceError("TOOL_CONTEXT_LIMIT","Превышен лимит контекста",422)
            self.registry.update({b.block_id:b for b in blocks})
            status,code,count="OK",None,len(blocks)
            self.last_error=None
        except asyncio.TimeoutError:
            status,code,count="ERROR","TOOL_TIMEOUT",0
            self.last_error=code
        except ServiceError as exc:
            status,code,count="ERROR",exc.code,0
            self.last_error=code
        except Exception:
            status,code,count="ERROR","TOOL_ERROR",0
            self.last_error=code
        if code is not None:
            self.had_tool_error=True
        # No input argument, question, source contents, secret, or hidden reasoning.
        self.trace.append({"name":call.name,"status":status,"reason_code":code,
                           "block_count":count,"duration_ms":round((time.monotonic()-t)*1000,2)})
        if code in ("TOOL_TIMEOUT","TOOL_ERROR","EVIDENCE_SCOPE_INVALID","REPORT_SCOPE_INVALID","TOOL_CONTEXT_LIMIT"):
            return self.complete("PARTIAL" if self.registry else "ERROR",code,
                                 tuple(self.registry.values())[:12] if self.registry else ())
        return "plan"

    async def validate(self):
        plan=self.decision
        selected=[]
        used=set()
        for ref in plan.selections:
            b=self.registry.get(ref.block_id)
            if b is None or b.template!=ref.template or ref.block_id in used:
                return self.correction("INVALID_FACT_REF")
            used.add(ref.block_id)
            selected.append(b)
        if plan.status in ("ANSWERED","PARTIAL") and not selected:
            return self.correction("EMPTY_ANSWER")
        if plan.status=="ANSWERED" and plan.reason!="OK":
            return self.correction("INVALID_ANSWER_STATUS")
        # A clean rerender from trusted blocks. The plan cannot choose amounts or cite arbitrary sources.
        return self.complete(plan.status,plan.reason,selected)


NODES={"plan":Session.plan,"tool":Session.invoke_tool,"validate":Session.validate}


async def reference_run(s):
    phase="plan"
    while phase!="end":
        phase=await NODES[phase](s)
    return s.answer


class GraphState(TypedDict):
    session: Any
    phase: str


def build_langgraph():
    """Real StateGraph with same node implementations, imported only when requested."""
    from langgraph.graph import StateGraph,START,END

    def wrap(name):
        async def node(state:GraphState):
            return {"session":state["session"],"phase":await NODES[name](state["session"])}
        return node
    graph=StateGraph(GraphState)
    for name in NODES:
        graph.add_node(name,wrap(name))
    graph.add_edge(START,"plan")
    for name in NODES:
        graph.add_conditional_edges(name,lambda state:state["phase"],
                                    {"plan":"plan","tool":"tool","validate":"validate","end":END})
    return graph.compile()


class Workflow:
    def __init__(self,engine="reference"):
        if engine not in ("reference","langgraph"):
            raise ValueError("unknown assistant engine")
        self.engine=engine
        # Explicitly fail if requested but the genuine dependency is missing.
        self.graph=build_langgraph() if engine=="langgraph" else None

    async def run(self,facade,planner,question):
        s=Session(facade,planner,question,self.engine)
        try:
            async with asyncio.timeout(360 if planner.mode == "local_llamacpp" else RUN_TIMEOUT):
                if self.graph is None:
                    return await reference_run(s)
                # LangGraph pulls in LangSmith. Do not let ambient environment flags
                # transmit questions, source text or facts to a tracing service.
                from langsmith import tracing_context
                with tracing_context(enabled=False):
                    state=await self.graph.ainvoke({"session":s,"phase":"plan"},{"recursion_limit":32})
                return state["session"].answer
        except asyncio.TimeoutError:
            s.complete("ERROR","RUN_TIMEOUT")
        except Exception:
            s.complete("ERROR","WORKFLOW_ERROR")
        return s.answer
