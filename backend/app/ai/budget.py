"""PostgreSQL simulation ledger. No API authorization or production pricing."""
from dataclasses import dataclass
from uuid import UUID, uuid4
from decimal import Decimal

from app.application.revisions import ServiceError

NANOS_PER_DOLLAR = 1_000_000_000
MAX_LIMIT = 1_000_000_000_000
MAX_CAP = 1_000_000
MAX_USAGE = 10_000_000
# Arbitrary engineering test rates, NOT actual OpenAI or other provider prices.
INPUT_RATE = 1000
OUTPUT_RATE = 2000


def amount(nanos):
    return format(Decimal(nanos) / NANOS_PER_DOLLAR, ".9f")


def valid_int(x, lower, upper):
    return type(x) is int and lower <= x <= upper


def denied(code, message, status=409):
    return ServiceError(code, message, status)


def valid_usage(input_tokens, output_tokens):
    return valid_int(input_tokens, 0, MAX_USAGE) and valid_int(output_tokens, 0, MAX_USAGE)


@dataclass(frozen=True)
class Reservation:
    request_id: UUID
    run_id: UUID
    reserved_nanos: int


class PostgresBudget:
    """All writers lock the same account row before reading/changing the ledger.

    A reservation is durable before the transport is called. Pending/uncertain
    rows consume their entire reservation forever until operator reconciliation
    (no reset, expiration or refund API at this stage).
    """
    def __init__(self, repository, account_id):
        if repository.mode != "postgresql" or not isinstance(account_id, UUID):
            raise ValueError("durable PostgreSQL simulation account required")
        self.repo = repository
        self.account_id = account_id

    @classmethod
    async def create_simulation(cls, repository, limit_nanos=0):
        if not valid_int(limit_nanos, 0, MAX_LIMIT):
            raise ValueError("invalid simulation limit")
        ledger = cls(repository, uuid4())
        async with repository.connection() as c:
            await c.execute("INSERT INTO ai_budget_accounts(id,mode,limit_nanos) VALUES($1,'simulation',$2)",
                            ledger.account_id, limit_nanos)
        return ledger

    async def _account(self, c, lock=False):
        row = await c.fetchrow("SELECT * FROM ai_budget_accounts WHERE id=$1" +
                               (" FOR UPDATE" if lock else ""), self.account_id)
        if row is None:
            raise denied("MODEL_BUDGET_MISSING", "Бюджет не настроен", 503)
        return row

    async def claim_run(self, run_id):
        # Durable HTTP idempotency claim separate from individual model calls.
        async with self.repo.connection() as c:
            async with c.transaction():
                await self._account(c, lock=True)
                row = await c.fetchval("""INSERT INTO ai_budget_runs(account_id,run_id)
                    VALUES($1,$2) ON CONFLICT DO NOTHING RETURNING run_id""", self.account_id, run_id)
                if row is None:
                    raise denied("MODEL_RUN_DUPLICATE", "Запрос уже зарегистрирован; повторный вызов модели запрещён")

    async def reserve(self, run_id, request_id, kind, input_cap, output_cap):
        if (kind not in ("planner", "embedding") or not valid_int(input_cap, 1, MAX_CAP)
                or not valid_int(output_cap, 0, MAX_CAP) or (kind == "embedding" and output_cap != 0)):
            raise ValueError("invalid reservation parameters")
        total = input_cap * INPUT_RATE + output_cap * OUTPUT_RATE
        async with self.repo.connection() as c:
            async with c.transaction():
                account = await self._account(c, lock=True)
                if await c.fetchval("SELECT EXISTS(SELECT 1 FROM ai_budget_calls WHERE account_id=$1 AND request_id=$2)",
                                    self.account_id, request_id):
                    raise denied("MODEL_REQUEST_DUPLICATE", "Повторный вызов модели запрещён")
                if not await c.fetchval("SELECT EXISTS(SELECT 1 FROM ai_budget_runs WHERE account_id=$1 AND run_id=$2)",
                                        self.account_id, run_id):
                    raise denied("MODEL_RUN_MISSING", "Нет зарегистрированного запроса")
                if account["blocked"]:
                    raise denied("MODEL_BUDGET_BLOCKED", "Бюджет заблокирован до сверки", 429)
                committed = await c.fetchval("""SELECT COALESCE(SUM(COALESCE(actual_nanos,reserved_nanos)),0)
                    FROM ai_budget_calls WHERE account_id=$1""", self.account_id)
                if committed + total > account["limit_nanos"]:
                    raise denied("MODEL_BUDGET_EXCEEDED", "Лимит бюджета исчерпан", 429)
                await c.execute("""INSERT INTO ai_budget_calls(
                    account_id,run_id,request_id,kind,input_cap,output_cap,input_rate,output_rate,reserved_nanos,status)
                    VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,'RESERVED')""",
                    self.account_id,run_id,request_id,kind,input_cap,output_cap,INPUT_RATE,OUTPUT_RATE,total)
        return Reservation(request_id, run_id, total)

    async def uncertain(self, reservation):
        async with self.repo.connection() as c:
            async with c.transaction():
                await self._account(c, lock=True)
                row = await c.fetchval("""UPDATE ai_budget_calls SET status='UNCERTAIN',finished_at=now()
                    WHERE account_id=$1 AND request_id=$2 AND run_id=$3 AND status='RESERVED'
                    RETURNING request_id""", self.account_id,reservation.request_id,reservation.run_id)
                if row is not None:
                    await c.execute("UPDATE ai_budget_accounts SET blocked=TRUE WHERE id=$1",self.account_id)

    async def settle(self, reservation, input_tokens, output_tokens):
        if not valid_usage(input_tokens, output_tokens):
            await self.uncertain(reservation)
            raise denied("MODEL_USAGE_UNKNOWN", "Неизвестная стоимость; резерв удержан", 503)
        over = False
        async with self.repo.connection() as c:
            async with c.transaction():
                account = await self._account(c, lock=True)
                row = await c.fetchrow("""SELECT * FROM ai_budget_calls WHERE account_id=$1
                    AND request_id=$2 AND run_id=$3""",self.account_id,reservation.request_id,reservation.run_id)
                if row is None or row["status"] != "RESERVED":
                    raise denied("MODEL_RESERVATION_CLOSED", "Резерв отсутствует или уже закрыт")
                actual = input_tokens*row["input_rate"] + output_tokens*row["output_rate"]
                over = input_tokens>row["input_cap"] or output_tokens>row["output_cap"] or actual>row["reserved_nanos"]
                status = "OVERRUN" if over else "SETTLED"
                await c.execute("""UPDATE ai_budget_calls SET status=$3,input_tokens=$4,output_tokens=$5,
                    actual_nanos=$6,finished_at=now() WHERE account_id=$1 AND request_id=$2""",
                    self.account_id,reservation.request_id,status,input_tokens,output_tokens,actual)
                if over:
                    await c.execute("UPDATE ai_budget_accounts SET blocked=TRUE WHERE id=$1",account["id"])
        if over:
            # Record observed consumption even if a provider violated our bound.
            raise denied("MODEL_USAGE_OVERRUN", "Расход превысил резерв; бюджет заблокирован", 503)

    async def summary(self, run_id=None):
        async with self.repo.connection() as c:
            async with c.transaction(isolation="repeatable_read", readonly=True):
                account = await self._account(c)
                row = await c.fetchrow("""SELECT COUNT(*) AS calls,
                    COUNT(*) FILTER(WHERE status='RESERVED') AS pending,
                    COUNT(*) FILTER(WHERE status='UNCERTAIN') AS uncertain,
                    COUNT(*) FILTER(WHERE status='OVERRUN') AS overruns,
                    COUNT(*) FILTER(WHERE status='SETTLED') AS settled,
                    COALESCE(SUM(input_tokens),0) AS input_tokens,
                    COALESCE(SUM(output_tokens),0) AS output_tokens,
                    COALESCE(SUM(actual_nanos),0) AS spent,
                    COALESCE(SUM(reserved_nanos) FILTER(WHERE actual_nanos IS NULL),0) AS held
                    FROM ai_budget_calls WHERE account_id=$1 AND ($2::uuid IS NULL OR run_id=$2)""",
                    self.account_id,run_id)
        result = {key: int(row[key]) for key in ("calls","pending","uncertain","overruns","settled","input_tokens","output_tokens")}
        result.update({"mode":"simulation","live_spend_authorized":False,"actual_spend_usd":"0.00","simulated_spent_usd":amount(row["spent"]),
                       "simulated_held_usd":amount(row["held"]),"blocked":account["blocked"],
                       "usage_complete":row["pending"]==0 and row["uncertain"]==0})
        if run_id is None:
            result.update({"simulated_limit_usd":amount(account["limit_nanos"]),
                           "simulated_available_usd":amount(max(0,account["limit_nanos"]-row["spent"]-row["held"]))})
        return result
