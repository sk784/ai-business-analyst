"""Provider contract and a real HTTP implementation, not enabled in the default app."""
from dataclasses import dataclass
import math
from typing import Protocol, Sequence

import httpx

from app.application.revisions import ServiceError

DIMENSIONS = 1536
MODEL = "text-embedding-3-small"
MAX_BATCH = 16
MAX_INPUT_BYTES = 96_000


@dataclass(frozen=True, slots=True)
class EmbeddingBatch:
    vectors: tuple[tuple[float, ...], ...]
    prompt_tokens: int | None


class EmbeddingProvider(Protocol):
    model: str
    dimensions: int
    mode: str

    async def embed(self, texts: Sequence[str]) -> EmbeddingBatch: ...


def validated_vector(raw, dimensions=DIMENSIONS):
    if not isinstance(raw, (tuple, list)) or len(raw) != dimensions:
        raise ValueError("embedding dimension mismatch")
    if any(type(v) not in (int, float) for v in raw):
        raise ValueError("non-numeric embedding")
    vector = tuple(float(v) for v in raw)
    if not all(math.isfinite(v) and abs(v) <= 1e6 for v in vector):
        raise ValueError("invalid embedding value")
    if sum(v*v for v in vector) <= 1e-30:
        raise ValueError("zero or near-zero embedding")
    return vector


def validated_batch(batch: EmbeddingBatch, count: int, dimensions=DIMENSIONS):
    if len(batch.vectors) != count:
        raise ValueError("embedding batch cardinality mismatch")
    if batch.prompt_tokens is not None and (type(batch.prompt_tokens) is not int or batch.prompt_tokens < 0):
        raise ValueError("invalid usage")
    return EmbeddingBatch(tuple(validated_vector(v, dimensions) for v in batch.vectors), batch.prompt_tokens)


class OpenAIEmbeddingProvider:
    """Fixed endpoint/model protocol adapter, sealed to mock transport until owner authorization."""
    model = MODEL
    dimensions = DIMENSIONS
    mode = "live_openai"

    def __init__(self, api_key: str, *, transport=None):
        if type(transport) is not httpx.MockTransport:
            raise ValueError("Live embedding transport is disabled; only MockTransport permitted")
        if not api_key or not api_key.strip():
            raise ValueError("embedding API key required")
        self._key = api_key
        self._transport = transport

    async def embed(self, texts: Sequence[str]) -> EmbeddingBatch:
        if not 1 <= len(texts) <= MAX_BATCH or any(not t.strip() or len(t) > 1200 for t in texts):
            raise ServiceError("EMBEDDING_LIMIT", "Недопустимый размер пакета", 422)
        if sum(len(t.encode()) for t in texts) > MAX_INPUT_BYTES:
            raise ServiceError("EMBEDDING_LIMIT", "Недопустимый размер пакета", 422)
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(20, connect=5),
                                         transport=self._transport, trust_env=False,
                                         follow_redirects=False) as client:
                response = await client.post("https://api.openai.com/v1/embeddings",
                    headers={"Authorization": "Bearer " + self._key},
                    json={"model": self.model, "input": list(texts), "dimensions": DIMENSIONS,
                          "encoding_format": "float"})
                response.raise_for_status()
                data = response.json()
            if data["model"] != self.model or not isinstance(data["data"], list):
                raise ValueError("provider model mismatch")
            slots = {}
            for item in data["data"]:
                ix = item["index"]
                if type(ix) is not int or not 0 <= ix < len(texts) or ix in slots:
                    raise ValueError("invalid embedding index")
                slots[ix] = validated_vector(item["embedding"])
            if set(slots) != set(range(len(texts))):
                raise ValueError("missing embedding index")
            usage = (data.get("usage") or {}).get("prompt_tokens")
            return validated_batch(EmbeddingBatch(tuple(slots[i] for i in range(len(texts))), usage), len(texts))
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
            # No key, request body or provider response in the client error.
            raise ServiceError("EMBEDDING_PROVIDER_ERROR", "Не удалось получить embeddings", 503) from None
