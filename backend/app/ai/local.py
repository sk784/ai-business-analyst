"""Opt-in local inference: fixed loopback endpoints; no cloud or paid fallback."""
from collections import OrderedDict
import json
from typing import Sequence

import httpx

from app.application.revisions import ServiceError
from app.assistant.planner import ID, finish, tool
from app.retrieval.embeddings import EmbeddingBatch, validated_vector, validated_batch

CHAT_MODEL = "aba-qwen3-1.7b"
EMBED_MODEL = "aba-qwen3-embedding-0.6b"
EMBED_DIM = 1024
CHAT_URL = "http://127.0.0.1:8085/v1/chat/completions"
EMBED_URL = "http://127.0.0.1:8086/v1/embeddings"


class Loopback:
    def __init__(self, transport=None):
        if transport is not None and type(transport) is not httpx.MockTransport:
            raise ValueError("Only loopback or MockTransport is permitted")
        self.transport = transport

    async def post(self, url, payload):
        if url not in (CHAT_URL, EMBED_URL):
            raise ValueError("Not an authorized local endpoint")
        body = json.dumps(payload, ensure_ascii=False).encode()
        if len(body) > 48_000:
            raise ServiceError("MODEL_CONTEXT_LIMIT", "Слишком большой контекст локальной модели", 422)
        try:
            async with httpx.AsyncClient(trust_env=False, follow_redirects=False,
                                         timeout=httpx.Timeout(140, connect=2),
                                         transport=self.transport) as client:
                async with client.stream("POST", url, content=body,
                                         headers={"Content-Type": "application/json"}) as response:
                    response.raise_for_status()
                    data = bytearray()
                    async for chunk in response.aiter_bytes():
                        data.extend(chunk)
                        if len(data) > 512_000:
                            raise ValueError("Response too large")
                    return json.loads(data)
        except httpx.HTTPError:
            raise ServiceError("MODEL_LOCAL_UNAVAILABLE", "Локальная модель недоступна", 503) from None
        except (ValueError, TypeError):
            raise ServiceError("MODEL_RESPONSE_INVALID", "Некорректный ответ локальной модели", 503) from None


def usage(data, key):
    val = (data.get("usage") or {}).get(key)
    return val if type(val) is int and val >= 0 else None


class LocalEmbeddingProvider:
    mode = "local_llamacpp"
    model = EMBED_MODEL + ":06507c7b42688469"
    dimensions = EMBED_DIM

    def __init__(self, transport=None):
        self.http = Loopback(transport)

    async def embed_query(self, texts):
        return await self._embed(texts, query=True)

    async def embed(self, texts: Sequence[str]):
        return await self._embed(texts)

    async def _embed(self, texts, query=False):
        if not 1 <= len(texts) <= 16 or any(not t.strip() or len(t) > 1200 for t in texts):
            raise ServiceError("EMBEDDING_LIMIT", "Недопустимый размер пакета", 422)
        inputs = ["Instruct: Given a search query, retrieve relevant document passages that answer the query\nQuery: " + t
                  if query else t for t in texts]
        # Each input separately: no truncation and no shared batch context exhaustion.
        vectors = []
        tokens = 0
        known = True
        for t in inputs:
            d = await self.http.post(EMBED_URL, {"model": EMBED_MODEL, "input": [t]})
            try:
                if d["model"] != EMBED_MODEL or len(d["data"]) != 1 or type(d["data"][0]["index"]) is not int or d["data"][0]["index"] != 0:
                    raise ValueError("model or cardinality")
                vectors.append(validated_vector(d["data"][0]["embedding"], EMBED_DIM))
                n = usage(d, "prompt_tokens")
                known &= n is not None
                tokens += n or 0
            except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
                raise ServiceError("MODEL_RESPONSE_INVALID", "Некорректный ответ embeddings", 503) from None
        return validated_batch(EmbeddingBatch(tuple(vectors), tokens if known else None), len(texts), EMBED_DIM)


# A small local model selects from an allowlisted menu. The application binds
# literal identifiers and builds read-only arguments, never parses generated code.
def choices(context):
    question = context["question"]
    ids = list(dict.fromkeys(x.upper() for x in ID.findall(question)))
    inv = next((x for x in ids if x.startswith("I-")), None)
    cid = next((x for x in ids if x.startswith("C-")), None)
    sid = next((x for x in ids if x.startswith("S-")), None)
    scope = {"supplier_id": sid} if sid else {}
    done = {x["name"] for x in context["tools"]}
    blocks = context["blocks"]
    result = [("finish" if blocks else "unsupported", finish(blocks) if blocks else
               finish([], "INSUFFICIENT_DATA", "UNSUPPORTED_QUESTION"))]
    if inv and "reconcile_invoice" not in done:
        result.append(("invoice " + inv, tool("reconcile_invoice", invoice_id=inv)))
    if not ids and "get_audit_summary" not in done:
        result.append(("overall totals", tool("get_audit_summary")))
    if not inv and not cid and "get_overdue" not in done:
        result.append(("overdue list", tool("get_overdue", **scope)))
    if "list_findings" not in done:
        filters = scope | ({"invoice_id": inv} if inv else {}) | ({"contract_id": cid} if cid else {})
        for label, kind in (("all anomalies", None), ("duplicate payments", "SUSPECTED_DUPLICATE_PAYMENT"),
                            ("unallocated payments", "UNMATCHED_PAYMENT"), ("excess payments", "EXCESS_PAYMENT")):
            result.append((label, tool("list_findings", **filters, **({"type": kind} if kind else {}))))
    if "search_contract_terms" not in done:
        result.append(("contract terms source", tool("search_contract_terms", query=question[:500],
                       **scope, **({"contract_id": cid} if cid else {}))))
    return result


class LocalPlanner:
    mode = "local_llamacpp"

    def __init__(self, transport=None):
        self.http = Loopback(transport)
        self.runs = OrderedDict()

    def metrics(self, rid):
        m = self.runs.get(str(rid), {"requests": 0, "input": 0, "output": 0, "known": True})
        return {"model_requests": m["requests"], "input_tokens": m["input"] if m["known"] else None,
                "output_tokens": m["output"] if m["known"] else None, "estimated_cost_usd": "0.00"}

    async def decide(self, context):
        rid = context["run_id"]
        m = self.runs.setdefault(rid, {"requests": 0, "input": 0, "output": 0, "known": True})
        while len(self.runs) > 100:
            self.runs.popitem(last=False)
        menu = choices(context)
        # A bounded agent may use at most two distinct tools locally. On tool
        # errors or exhausted allowance, explicitly stop without a fake fallback.
        if context["last_error"] or len(context["tools"]) >= 2:
            return finish(context["blocks"], "PARTIAL" if context["blocks"] else "INSUFFICIENT_DATA",
                          "NOT_ENOUGH_INFORMATION") if context["last_error"] else menu[0][1]
        prompt = ("Question: " + context["question"] + "\nDone: " +
                  ",".join(x["name"] for x in context["tools"]) + "\n" +
                  "\n".join(f"{i}: {label}" for i,(label,_) in enumerate(menu)))
        payload = {"model": CHAT_MODEL, "messages": [
                   {"role": "system", "content": "Choose the best next action number for the question. If already answered choose finish; unsupported choose 0. Return only the number."},
                   {"role": "user", "content": prompt}],
                   "temperature": 0, "max_tokens": 8, "stream": False,
                   "chat_template_kwargs": {"enable_thinking": False},
                   "response_format": {"type": "json_schema", "json_schema": {
                       "name": "choice", "strict": True,
                       "schema": {"type": "integer", "enum": list(range(len(menu)))}}}}
        m["requests"] += 1
        try:
            d = await self.http.post(CHAT_URL, payload)
            a, b = usage(d, "prompt_tokens"), usage(d, "completion_tokens")
            m["known"] &= a is not None and b is not None
            m["input"] += a or 0
            m["output"] += b or 0
        except BaseException:
            m["known"] = False
            raise
        try:
            if d["model"] != CHAT_MODEL or len(d["choices"]) != 1 or d["choices"][0]["finish_reason"] != "stop":
                raise ValueError("incomplete result")
            raw = json.loads(d["choices"][0]["message"]["content"])
            if type(raw) is not int or not 0 <= raw < len(menu):
                raise ValueError("invalid choice")
            return menu[raw][1]
        except (ValueError, KeyError, TypeError, AttributeError, IndexError):
            raise ServiceError("MODEL_RESPONSE_INVALID", "Некорректное решение локальной модели", 503) from None
