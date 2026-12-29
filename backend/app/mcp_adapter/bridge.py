"""Read-only MCP bridge to exactly one preselected report on loopback FastAPI."""
import asyncio
import json
from datetime import date
from typing import Annotated, Literal
from uuid import UUID

import httpx
from pydantic import Field, ValidationError

from app.assistant.contracts import ARGUMENTS, StrictModel, Template, ToolName

MAX_RESPONSE_BYTES = 96_000
MAX_BLOCKS = 12
CALL_TIMEOUT = 10

UUIDText = Annotated[str, Field(pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")]


class Block(StrictModel):
    block_id: UUIDText
    template: Template
    data: dict
    evidence_ids: list[UUIDText] = Field(max_length=40)
    incomplete: bool
    evidence_truncated: bool


class ToolEnvelope(StrictModel):
    report_id: UUIDText
    revision_id: UUIDText
    as_of: str = Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
    currency: Literal["RUB"]
    rule_version: str = Field(min_length=1,max_length=64)
    completeness_declared: bool
    preliminary: bool
    tool: ToolName
    blocks: list[Block] = Field(min_length=1,max_length=MAX_BLOCKS)


EXPECTED_TEMPLATES = {
    "get_audit_summary":{"summary"},
    "reconcile_invoice":{"invoice"},
    "get_overdue":{"overdue"},
    "list_findings":{"findings"},
    "search_contract_terms":{"contract_term","source_quote"},
}
SAFE_MESSAGES = {
    "TOOL_NOT_ALLOWED":"Инструмент не разрешён.",
    "INVALID_TOOL_ARGS":"Некорректные аргументы инструмента.",
    "MCP_BUSY":"Уже выполняется вызов инструмента.",
    "BACKEND_TIMEOUT":"Локальный backend не ответил вовремя.",
    "BACKEND_UNAVAILABLE":"Локальный backend недоступен.",
    "BACKEND_INVALID_RESPONSE":"Некорректный ответ локального backend.",
    "BACKEND_RESPONSE_LIMIT":"Ответ инструмента превышает допустимый размер.",
    "BACKEND_SCOPE_MISMATCH":"Ответ относится к другому отчёту или ревизии.",
    "REPORT_NOT_FOUND":"Отчёт или объект в нём не найден.",
    "INVOICE_NOT_FOUND":"Счёт отсутствует в отчёте.",
    "SUPPLIER_NOT_FOUND":"Поставщик отсутствует в реестре.",
    "CONTRACT_NOT_FOUND":"Договор отсутствует в отчёте.",
    "NO_CONTRACT_SOURCE":"Подходящий источник не найден.",
    "TOOL_SCOPE_CONFLICT":"Фильтры не совпадают.",
    "EVIDENCE_SCOPE_INVALID":"Источник не принадлежит ревизии.",
    "REPORT_SCOPE_INVALID":"Несогласованный контекст отчёта.",
    "REPORT_CONTEXT_INVALID":"Несогласованный сохранённый отчёт.",
    "QUERY_EMPTY":"Пустой поисковый запрос.",
    "SEARCH_LIMIT":"Недопустимые параметры поиска.",
    "SEARCH_SCOPE_TOO_LARGE":"Уточните договор или документ.",
    "BACKEND_REJECTED":"Backend отклонил запрос.",
    "BACKEND_BUSY":"Backend занят."
}
BACKEND_CODES = {
    "INVALID_TOOL_ARGS","INVOICE_NOT_FOUND","SUPPLIER_NOT_FOUND","CONTRACT_NOT_FOUND",
    "NO_CONTRACT_SOURCE","TOOL_SCOPE_CONFLICT","EVIDENCE_SCOPE_INVALID","REPORT_SCOPE_INVALID",
    "REPORT_CONTEXT_INVALID","QUERY_EMPTY","SEARCH_LIMIT","SEARCH_SCOPE_TOO_LARGE",
}


class BridgeError(Exception):
    def __init__(self,code):
        self.code=code
        super().__init__(SAFE_MESSAGES[code])


def reject_nonfinite(_):
    raise ValueError("Non-finite JSON")


def output_schema():
    return ToolEnvelope.model_json_schema()


class ReportBridge:
    def __init__(self,report_id:UUID,port:int=8000,*,transport=None):
        if not isinstance(report_id,UUID) or type(port) is not int or not 1<=port<=65535:
            raise ValueError("Invalid report binding or port")
        self.report_id=report_id
        # Only the operator chooses the port; tool callers never provide a URL, host or report ID.
        self._base_url=f"http://127.0.0.1:{port}"
        self._transport=transport
        self._client=None
        self._active=asyncio.Lock()
        self._binding=None

    async def __aenter__(self):
        self._client=httpx.AsyncClient(base_url=self._base_url,
            timeout=httpx.Timeout(CALL_TIMEOUT,connect=3.0),trust_env=False,
            follow_redirects=False,transport=self._transport,
            headers={"Accept":"application/json"})
        return self

    async def __aexit__(self,*exc):
        if self._client is not None:
            await self._client.aclose()
            self._client=None

    async def _request(self,name,args):
        if self._client is None:
            raise BridgeError("BACKEND_UNAVAILABLE")
        # Validated fixed name and operator UUID; no arbitrary path or method.
        path=f"/api/v1/reports/{self.report_id}/tools/{name}"
        try:
            async with asyncio.timeout(CALL_TIMEOUT):
                async with self._client.stream("POST",path,json=args) as response:
                    if 300<=response.status_code<400:
                        raise BridgeError("BACKEND_INVALID_RESPONSE")
                    media=response.headers.get("content-type","").split(";")[0].strip().lower()
                    if media!="application/json":
                        if response.status_code>=500:
                            raise BridgeError("BACKEND_UNAVAILABLE")
                        raise BridgeError("BACKEND_INVALID_RESPONSE")
                    chunks=[]
                    size=0
                    async for part in response.aiter_bytes():
                        size+=len(part)
                        if size>MAX_RESPONSE_BYTES:
                            raise BridgeError("BACKEND_RESPONSE_LIMIT")
                        chunks.append(part)
                    try:
                        body=json.loads(b"".join(chunks),parse_constant=reject_nonfinite)
                    except (ValueError,UnicodeError):
                        raise BridgeError("BACKEND_INVALID_RESPONSE") from None
                    if not isinstance(body,dict):
                        raise BridgeError("BACKEND_INVALID_RESPONSE")
                    if response.status_code!=200:
                        code=(body.get("error") or {}).get("code") if isinstance(body.get("error"),dict) else None
                        if isinstance(code,str) and code in BACKEND_CODES:
                            raise BridgeError(code)
                        if response.status_code==404:
                            raise BridgeError("REPORT_NOT_FOUND")
                        if response.status_code==429:
                            raise BridgeError("BACKEND_BUSY")
                        if response.status_code>=500:
                            raise BridgeError("BACKEND_UNAVAILABLE")
                        raise BridgeError("BACKEND_REJECTED")
        except (TimeoutError,httpx.TimeoutException):
            raise BridgeError("BACKEND_TIMEOUT") from None
        except httpx.RequestError:
            raise BridgeError("BACKEND_UNAVAILABLE") from None
        try:
            envelope=ToolEnvelope.model_validate(body)
            date.fromisoformat(envelope.as_of)
            if len({b.block_id for b in envelope.blocks})!=len(envelope.blocks):
                raise ValueError("duplicate block")
            if any(b.template not in EXPECTED_TEMPLATES[name] for b in envelope.blocks):
                raise ValueError("invalid template")
            if name!="search_contract_terms" and len(envelope.blocks)!=1:
                raise ValueError("invalid block count")
        except (ValidationError,ValueError,TypeError):
            raise BridgeError("BACKEND_INVALID_RESPONSE") from None
        if envelope.report_id!=str(self.report_id) or envelope.tool!=name:
            raise BridgeError("BACKEND_SCOPE_MISMATCH")
        binding=(envelope.revision_id,envelope.as_of,envelope.rule_version,
                 envelope.completeness_declared,envelope.preliminary)
        if self._binding is not None and self._binding!=binding:
            raise BridgeError("BACKEND_SCOPE_MISMATCH")
        # Immutable report binding checked on every response.
        self._binding=binding
        return envelope.model_dump(mode="json")

    async def call(self,name,arguments):
        schema=ARGUMENTS.get(name)
        if schema is None:
            raise BridgeError("TOOL_NOT_ALLOWED")
        try:
            args=schema.model_validate(arguments).model_dump(mode="json")
        except ValidationError:
            raise BridgeError("INVALID_TOOL_ARGS") from None
        if self._active.locked():
            raise BridgeError("MCP_BUSY")
        async with self._active:
            return await self._request(name,args)
