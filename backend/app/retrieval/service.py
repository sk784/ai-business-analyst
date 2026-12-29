"""Use cases: derive source chunks, optional index, bounded scoped search."""
import asyncio
import time

from app.application.revisions import ServiceError, missing
from app.ingestion.models import Role
from .chunks import CHUNKER_VERSION, chunks_for
from .embeddings import DIMENSIONS, MAX_BATCH, validated_batch
from .lexical import rank_lexical
from .hybrid import rank_hybrid, CANDIDATES
from .scope import resolve_scope

MAX_INDEX_CHUNKS = 128
MAX_SEARCH_CHUNKS = 2000
MAX_CONTEXT_CHARS = 6000


class RetrievalService:
    def __init__(self, vector_store, provider=None):
        self.store = vector_store
        self.provider = provider
        # Single process / one worker; serialize indexing to avoid duplicate calls.
        self._index_lock = asyncio.Lock()
        self._provider_slots = asyncio.Semaphore(2)
        self._cpu_slots = asyncio.Semaphore(2)

    @property
    def embedding_mode(self):
        return self.provider.mode if self.provider else "disabled"

    def _provider(self):
        if self.provider is None:
            raise ServiceError("EMBEDDINGS_DISABLED","Семантическая модель не подключена; доступен lexical поиск",503)
        if self.provider.dimensions != getattr(self.store, "dimensions", DIMENSIONS) or self.provider.dimensions not in (1024, 1536) or not self.provider.model or len(self.provider.model)>160:
            raise ServiceError("EMBEDDING_CONFIG","Несовместимая модель embeddings",503)
        return self.provider

    @property
    def model_key(self):
        # Prevent a deterministic fixture or provider from occupying a live model's cache.
        p = self._provider()
        return f"{p.mode}:{p.model}:{CHUNKER_VERSION}:{p.dimensions}"

    async def _cpu(self, fn, *args):
        import anyio
        async with self._cpu_slots:
            return await anyio.to_thread.run_sync(fn,*args,abandon_on_cancel=False)

    async def _embed(self, texts, query=False):
        async with self._provider_slots:
            try:
                p = self._provider()
                fn = getattr(p, "embed_query", p.embed) if query else p.embed
                batch = await fn(texts)
                return validated_batch(batch,len(texts),p.dimensions)
            except ServiceError:
                raise
            except Exception:
                raise ServiceError("EMBEDDING_PROVIDER_ERROR","Не удалось получить embeddings",503) from None

    async def index_document(self, rev, document_id):
        t=time.monotonic()
        if not any(d.id==document_id and d.role==Role.CONTRACT for d in rev.source.documents):
            raise missing()
        chunks=await self._cpu(chunks_for,rev,{document_id})
        if not chunks:
            raise ServiceError("NO_TEXT","Документ не содержит доступного текста",422)
        if len(chunks)>MAX_INDEX_CHUNKS:
            raise ServiceError("INDEX_LIMIT","Слишком много фрагментов документа для одной индексации",422)
        key=self.model_key
        async with self._index_lock:
            existing=await self.store.existing(rev.id,key,{c.id for c in chunks})
            missing_chunks=[c for c in chunks if c.id not in existing]
            # De-duplicate identical text within this operation. The physical provenance stays distinct.
            unique={c.text_sha:c.text for c in missing_chunks}
            texts=list(unique.items())
            vectors={}
            calls=0
            known_tokens=0
            usage_complete=True
            for offset in range(0,len(texts),(1 if self.embedding_mode == "local_llamacpp" else MAX_BATCH)):
                size = 1 if self.embedding_mode == "local_llamacpp" else MAX_BATCH
                batch_items=texts[offset:offset+size]
                batch=await self._embed([text for _,text in batch_items])
                calls+=1
                if batch.prompt_tokens is None:
                    usage_complete=False
                else:
                    known_tokens+=batch.prompt_tokens
                vectors.update({h:v for (h,_),v in zip(batch_items,batch.vectors)})
            if missing_chunks:
                # Persist the complete missing set only after all batches succeeded.
                await self.store.save(rev.id,key,[(c,vectors[c.text_sha]) for c in missing_chunks])
        return {"document_id":str(document_id),"revision_id":str(rev.id),"mode":self.embedding_mode,
                "model":self.provider.model,"chunker_version":CHUNKER_VERSION,"dimensions":self.provider.dimensions,
                "chunks":len(chunks),"new_chunks":len(missing_chunks),"cached_chunks":len(existing),
                "provider_calls":calls,"prompt_tokens":known_tokens if usage_complete else None,
                "elapsed_ms":round((time.monotonic()-t)*1000,2)}

    async def search(self, rev, query, *, contract_id=None, supplier_id=None, document_id=None,
                     k=5, mode="lexical"):
        t=time.monotonic()
        if not query.strip():
            raise ServiceError("QUERY_EMPTY","Пустой поисковый запрос",422)
        if mode not in {"lexical","semantic","hybrid"} or not 1<=k<=5 or len(query)>500:
            raise ServiceError("SEARCH_LIMIT","Недопустимые параметры поиска",422)
        if mode in ("semantic","hybrid"):
            self._provider()
        scope=resolve_scope(rev,query,contract_id,supplier_id,document_id)
        chunks=await self._cpu(chunks_for,rev,set(scope.documents))
        if len(chunks)>MAX_SEARCH_CHUNKS:
            raise ServiceError("SEARCH_SCOPE_TOO_LARGE","Уточните договор или документ",422)
        docs={d.id:d for d in rev.source.documents}
        result={"revision_id":str(rev.id),"revision_version":rev.version,
                "mode":mode,"embedding_mode":self.embedding_mode if mode in ("semantic","hybrid") else "not_used",
                "ranking":"bm25_prefix" if mode=="lexical" else ("rrf_bm25_cosine" if mode=="hybrid" else self.store.mode),
                "chunker_version":CHUNKER_VERSION,"candidate_documents":len(scope.documents),
                "candidate_chunks":len(chunks),"status":"NO_MATCH","reason":scope.reason,
                "hits":[],"provider_calls":0,"prompt_tokens":0,
                "elapsed_ms":None}
        ranked=[]
        if chunks and mode=="lexical":
            # CPU-only ranking on bounded in-memory fragments.
            ranked=await self._cpu(rank_lexical,chunks,query,k)
        elif chunks:
            ids={c.id for c in chunks}
            key=self.model_key
            if await self.store.existing(rev.id,key,ids)!=ids:
                raise ServiceError("INDEX_REQUIRED","Сначала проиндексируйте все документы выбранной области",409)
            batch=await self._embed([query],query=True)
            result["provider_calls"]=1
            result["prompt_tokens"]=batch.prompt_tokens
            by_id={c.id:c for c in chunks}
            semantic=await self.store.rank(rev.id,key,ids,batch.vectors[0],CANDIDATES if mode=="hybrid" else k)
            if mode=="hybrid":
                ranked=await self._cpu(rank_hybrid,chunks,query,semantic,k)
            else:
                ranked=[(by_id[cid],score) for cid,score in semantic]
        chars=0
        for ch,score in ranked:
            if chars+len(ch.text)>MAX_CONTEXT_CHARS:
                break
            chars+=len(ch.text)
            doc=docs[ch.document_id]
            result["hits"].append({
                "chunk_id":str(ch.id),"evidence_id":str(ch.evidence_id),
                "document_id":str(ch.document_id),"file_name":doc.name,"source_sha256":doc.sha256,
                "contract_hint":doc.contract_hint,"document_binding":scope.documents[ch.document_id],
                "verified_contract_id":scope.verified_contract_ids.get(ch.document_id),
                "page":ch.page,"ordinal":ch.ordinal,"start":ch.start,"end":ch.end,
                "text":ch.text,"text_sha256":ch.text_sha,
                "score":round(score,8)})
        if result["hits"]:
            result["status"]="FOUND"
            result["reason"]=None
        elif not result["reason"]:
            result["reason"]="NO_RELEVANT_TEXT"
        result["elapsed_ms"]=round((time.monotonic()-t)*1000,2)
        return result
