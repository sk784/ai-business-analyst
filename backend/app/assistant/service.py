"""Local bounded assistant run registry and idempotent HTTP requests."""
from collections import OrderedDict
from copy import deepcopy
import asyncio
from uuid import uuid4, uuid5

from app.application.revisions import ServiceError,missing
from .planner import OfflinePlanner
from .tools import ToolsFacade
from .workflow import Workflow
from app.observability.metrics import MetricsRegistry

MAX_RUNS=100


class AssistantService:
    def __init__(self,repository,retrieval,engine="reference",planner=None):
        from app.ai.simulation import SimulatedPlanner
        from app.db.postgres import PostgresRepository
        from app.ai.local import LocalPlanner
        self.local = type(planner) is LocalPlanner
        self.simulated = type(planner) is SimulatedPlanner
        if self.simulated:
            if type(repository) is not PostgresRepository or repository.settings != planner.ledger.repo.settings:
                raise ValueError("Simulation requires the same durable PostgreSQL database")
        elif planner is not None and not self.local and planner.mode!="test_fixture":
            raise ValueError("Live planner requires explicit owner authorization; disabled")
        self.repository=repository
        self.retrieval=retrieval
        self.planner=planner or OfflinePlanner()
        self.workflow=Workflow(engine)
        self.metrics=MetricsRegistry()
        self._lock=asyncio.Lock()
        # No unbounded history or raw questions in trace endpoints.
        self._runs=OrderedDict()
        self._keys={}

    async def tools(self,report_id,name,args):
        facade=await ToolsFacade.from_report(self.repository,self.retrieval,report_id,uuid4(),self.metrics)
        blocks=await facade.call(name,args)
        return {**facade.metadata,"tool":name,"blocks":[b.json() for b in blocks]}

    async def ask(self,report_id,question,key=None):
        question=question.strip()
        if not question or len(question)>1000:
            raise ServiceError("QUESTION_INVALID","Вопрос должен содержать от 1 до 1000 символов",422)
        if key is not None and (not key.strip() or len(key)>120):
            raise ServiceError("KEY_INVALID","Некорректный Idempotency-Key",422)
        if self.simulated and key is None:
            raise ServiceError("MODEL_IDEMPOTENCY_REQUIRED","Для тестового вызова модели нужен Idempotency-Key",422)
        if self._lock.locked():
            self.metrics.busy()
            raise ServiceError("ASSISTANT_BUSY","Один запрос ассистента уже выполняется",429)
        # On a single event loop the unlocked acquisition does not yield before taking the lock.
        async with self._lock:
            from hashlib import sha256
            fingerprint=sha256(question.encode()).hexdigest()
            scope=(report_id,key)
            if key is not None and scope in self._keys:
                run_id,old=self._keys[scope]
                if old!=fingerprint:
                    raise ServiceError("IDEMPOTENCY_CONFLICT","Ключ уже использован с другим вопросом",409)
                self.metrics.replay()
                return deepcopy(self._runs[run_id][1]),False
            run_id=uuid5(report_id,"budgeted-simulation:"+key) if self.simulated else uuid4()
            facade=await ToolsFacade.from_report(self.repository,self.retrieval,report_id,run_id,self.metrics)
            if self.simulated:
                # Persist the claim before any planning, even across workers/restarts.
                await self.planner.ledger.claim_run(run_id)
            response=await self.workflow.run(facade,self.planner,question)
            if self.simulated:
                sim=await self.planner.ledger.summary(run_id)
                response["metrics"]["simulation"]=sim
            self.metrics.record_run(response["answer_status"],response["metrics"]["duration_ms"])
            run_id=facade.run_id
            self._runs[run_id]=(report_id,deepcopy(response),scope if key is not None else None)
            if key is not None:
                self._keys[scope]=(run_id,fingerprint)
            while len(self._runs)>MAX_RUNS:
                _,(_,_,old_key)=self._runs.popitem(last=False)
                if old_key is not None:
                    self._keys.pop(old_key,None)
            return response,True

    async def budget_summary(self):
        if self.simulated:
            return await self.planner.ledger.summary()
        return {"mode":"closed","live_spend_authorized":False,"actual_spend_usd":"0.00",
                "simulated_limit_usd":"0.000000000","simulated_spent_usd":"0.000000000",
                "simulated_held_usd":"0.000000000","simulated_available_usd":"0.000000000",
                "calls":0,"blocked":True}

    async def trace(self,report_id,run_id):
        stored=self._runs.get(run_id)
        if stored is None or stored[0]!=report_id:
            raise missing()
        response=stored[1]
        return deepcopy({k:response[k] for k in ("assistant_run_id","report_id","revision_id","as_of",
                              "answer_status","reason_code","planner_mode","engine","metrics","tool_trace")})
