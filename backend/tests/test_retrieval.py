"""Real lexical/search checks and explicitly synthetic vector-provider tests."""
import asyncio
from dataclasses import replace
from hashlib import sha256
import json
import unittest
from uuid import uuid4

import httpx

from app.application.revisions import new_revision, ServiceError
from app.ingestion.parser import prepare_import
from app.main import create_app
from app.config import Settings
from app.retrieval.chunks import chunks_for, page_chunks, MAX_CHARS
from app.retrieval.embeddings import DIMENSIONS, EmbeddingBatch, OpenAIEmbeddingProvider, validated_vector
from app.retrieval.lexical import terms
from app.retrieval.service import RetrievalService
from app.retrieval.store import MemoryVectorStore
from tests.fixture_loader import PUBLIC
from tests.test_import_api import inputs, confirmed, make_dataset, multipart


class FakeEmbeddingProvider:
    """Feature hash only; never a language model or quality benchmark."""
    mode = "test_fixture"
    model = "token-hash-v1"
    dimensions = DIMENSIONS

    def __init__(self, fail_at=None):
        self.calls=0
        self.fail_at=fail_at

    async def embed(self,texts):
        self.calls+=1
        if self.fail_at==self.calls:
            raise RuntimeError("test failure")
        vectors=[]
        for text in texts:
            v=[0.0]*DIMENSIONS
            for t in terms(text) or ["empty"]:
                v[int.from_bytes(sha256(t.encode()).digest()[:4],"big")%DIMENSIONS]+=1
            vectors.append(tuple(v))
        return EmbeddingBatch(tuple(vectors),None)


def revision(pdfs=True, injection=False):
    return new_revision(uuid4(),1,prepare_import(uuid4(),*inputs(pdfs=pdfs,injection=injection)))


class ChunkTests(unittest.TestCase):
    def test_long_page_offsets_overlap_stability(self):
        r,d,e=uuid4(),uuid4(),uuid4()
        text=("Текст договора и порядок оплаты. " * 140).strip()
        a=list(page_chunks(r,d,e,2,text))
        self.assertEqual(a,list(page_chunks(r,d,e,2,text)))
        self.assertGreater(len(a),1)
        self.assertEqual(a[0].start,0)
        self.assertEqual(a[-1].end,len(text))
        for n,c in enumerate(a):
            self.assertEqual(c.text,text[c.start:c.end])
            self.assertEqual(c.text_sha,sha256(c.text.encode()).hexdigest())
            self.assertEqual(c.page,2)
            self.assertLessEqual(len(c.text),MAX_CHARS)
            if n:
                self.assertGreater(a[n-1].end,c.start)
                self.assertGreater(c.start,a[n-1].start)
        self.assertNotEqual(a[0].id,next(page_chunks(r,d,uuid4(),2,text)).id)

    def test_no_whitespace_or_trailing_space(self):
        text="x"*2401+" " * 32
        chunks=list(page_chunks(uuid4(),uuid4(),uuid4(),1,text))
        self.assertLessEqual(len(chunks),4)
        self.assertTrue(all(c.text==text[c.start:c.end] for c in chunks))
        self.assertEqual(chunks[-1].end,2401)
        self.assertEqual(list(page_chunks(uuid4(),uuid4(),uuid4(),1," " * 3000)),[])

    def test_scope_ids_unique_and_table_not_chunked(self):
        r=revision()
        docs={d.id for d in r.source.documents}
        chunks=chunks_for(r,docs)
        self.assertEqual(len(chunks),8)
        self.assertEqual(len({c.id for c in chunks}),8)
        e={x.id:x for x in r.source.evidence}
        for c in chunks:
            origin=e[str(c.evidence_id)]
            self.assertEqual(origin.kind,"PDF")
            self.assertEqual(origin.text[c.start:c.end],c.text)
        fresh=chunks_for(revision(),docs)
        self.assertEqual(fresh,())


class SearchTests(unittest.IsolatedAsyncioTestCase):
    async def test_exact_scope_and_ambiguous_ids(self):
        r=revision()
        s=RetrievalService(MemoryVectorStore())
        for args in [
            {"query":"Оплата C-999"},
            {"query":"Оплата C-002","supplier_id":"S-001"},
            {"query":"Оплата C-001 и C-002"},
            {"query":"Оплата I-999"},
            {"query":"Оплата","document_id":uuid4()},
            {"query":"Оплата C-002","contract_id":"C-001"},
        ]:
            result=await s.search(r,**args)
            self.assertEqual(result["status"],"NO_MATCH",args)
            self.assertEqual(result["candidate_documents"],0,args)
        result=await s.search(r,"Срок оплаты I-002")
        self.assertEqual(result["hits"][0]["contract_hint"],"C-002")
        self.assertTrue(all(h["document_binding"]=="REVIEW_CANDIDATE" for h in result["hits"]))
        self.assertEqual(r.version,1)
        off=await s.search(r,"космический двигатель C-002")
        self.assertEqual(off["status"],"NO_MATCH")

    async def test_manual_binding_supersedes_filename(self):
        # Verified source takes priority even if its filename hint is wrong.
        r=confirmed(prepare_import(uuid4(),*inputs()))
        before=next(d for d in r.source.documents if d.contract_hint=="C-002")
        docs=tuple(replace(d,contract_hint="C-001") if d.id==before.id else d for d in r.source.documents)
        r=replace(r,source=replace(r.source,documents=docs))
        s=RetrievalService(MemoryVectorStore())
        found=await s.search(r,"Срок оплаты C-002")
        self.assertTrue(found["hits"])
        self.assertTrue(all(h["document_id"]==str(before.id) and h["document_binding"]=="VERIFIED" and h["verified_contract_id"]=="C-002" for h in found["hits"]))
        other=await s.search(r,"Срок оплаты C-001")
        self.assertNotIn(str(before.id),[h["document_id"] for h in other["hits"]])

    async def test_public_development_eval(self):
        from tests.eval_retrieval import evaluate
        result=await evaluate()
        self.assertEqual(result["raw"]["recall@5"]["required"],11)
        self.assertGreaterEqual(result["raw"]["recall@5"]["hits"],7)
        self.assertEqual(result["term_query"]["recall@5"]["hits"],11)
        self.assertEqual(result["unknown_contract"],{"status":"NO_MATCH","hits":0})

    async def test_missing_pdf_and_prompt_injection_data(self):
        s=RetrievalService(MemoryVectorStore())
        missing=await s.search(revision(pdfs=False),"Срок оплаты C-002")
        self.assertEqual(missing["status"],"NO_MATCH")
        r=revision(injection=True)
        found=await s.search(r,"Срок оплаты C-002")
        self.assertTrue(found["hits"])
        self.assertEqual(r.version,1)
        self.assertTrue(all(c.identity_status.value=="UNKNOWN" for c in r.source.snapshot.contracts))
        self.assertEqual(found["provider_calls"],0)

    async def test_top_k_bound_and_quote_references(self):
        r=confirmed(prepare_import(uuid4(),*inputs()))
        s=RetrievalService(MemoryVectorStore())
        found=await s.search(r,"Срок оплаты",k=3)
        self.assertEqual(len(found["hits"]),3)
        self.assertLessEqual(sum(len(h["text"]) for h in found["hits"]),6000)
        by_id={e.id:e for e in r.source.evidence}
        for h in found["hits"]:
            ev=by_id[h["evidence_id"]]
            self.assertEqual(ev.text[h["start"]:h["end"]],h["text"])
            self.assertEqual(h["text_sha256"],sha256(h["text"].encode()).hexdigest())

    async def test_mock_index_idempotent_scope_and_model(self):
        r=revision()
        d=next(d for d in r.source.documents if d.contract_hint=="C-002")
        provider=FakeEmbeddingProvider()
        store=MemoryVectorStore()
        s=RetrievalService(store,provider)
        with self.assertRaises(ServiceError) as err:
            await s.search(r,"Срок оплаты C-002",mode="semantic")
        self.assertEqual(err.exception.code,"INDEX_REQUIRED")
        self.assertEqual(provider.calls,0)
        idx=await asyncio.gather(s.index_document(r,d.id),s.index_document(r,d.id))
        self.assertEqual(sorted(x["new_chunks"] for x in idx),[0,2])
        self.assertEqual(provider.calls,1)
        result=await s.search(r,"Срок оплаты C-002",mode="semantic")
        self.assertEqual(result["embedding_mode"],"test_fixture")
        self.assertEqual(result["ranking"],"memory_exact_cosine")
        self.assertTrue(result["hits"])
        self.assertTrue(all(h["document_id"]==str(d.id) for h in result["hits"]))
        self.assertEqual(r.version,1)
        # A different model space must not consume cached embeddings.
        other=FakeEmbeddingProvider()
        other.model="other"
        with self.assertRaises(ServiceError) as err:
            await RetrievalService(store,other).search(r,"Срок оплаты C-002",mode="semantic")
        self.assertEqual(err.exception.code,"INDEX_REQUIRED")
        # No silent widening to the other revision, even with identical source bytes.
        with self.assertRaises(ServiceError) as err:
            await s.search(revision(),"Срок оплаты C-002",mode="semantic")
        self.assertEqual(err.exception.code,"INDEX_REQUIRED")

    async def test_provider_failure_does_not_save_partial_batch(self):
        r=revision()
        d=next(d for d in r.source.documents if d.contract_hint=="C-002")
        # Long synthetic page forces multiple embedding batches.
        long_text=" ".join(f"раздел{i:04d} "+"условие оплаты "*60 for i in range(35))
        evidence=tuple(replace(e,text=long_text) if e.document_id==d.id and e.page==1 else e
                       for e in r.source.evidence)
        r=replace(r,source=replace(r.source,evidence=evidence))
        chunks=chunks_for(r,{d.id})
        self.assertGreater(len({c.text_sha for c in chunks}),16)
        # First full batch succeeds; the second fails, no partial index is committed.
        provider=FakeEmbeddingProvider(fail_at=2)
        store=MemoryVectorStore()
        s=RetrievalService(store,provider)
        with self.assertRaises(ServiceError):
            await s.index_document(r,d.id)
        self.assertEqual(provider.calls,2)
        self.assertEqual(await store.existing(r.id,s.model_key,{c.id for c in chunks}),set())

    async def test_disabled_semantic_and_index(self):
        r=revision()
        s=RetrievalService(MemoryVectorStore())
        with self.assertRaises(ServiceError) as err:
            await s.search(r,"Срок оплаты C-002",mode="semantic")
        self.assertEqual(err.exception.status,503)
        d=next(d for d in r.source.documents if d.contract_hint=="C-002")
        with self.assertRaises(ServiceError) as err:
            await s.index_document(r,d.id)
        self.assertEqual(err.exception.code,"EMBEDDINGS_DISABLED")


class ProviderContractTests(unittest.IsolatedAsyncioTestCase):
    async def test_mock_http_request_response_order_and_usage(self):
        def handler(req):
            self.assertEqual(str(req.url),"https://api.openai.com/v1/embeddings")
            self.assertEqual(req.headers["authorization"],"Bearer test-key")
            body=json.loads(req.content)
            self.assertEqual(body["dimensions"],DIMENSIONS)
            self.assertEqual(body["input"],["текст 1","текст 2"])
            return httpx.Response(200,json={"model":"text-embedding-3-small","data":[
                {"index":1,"embedding":[2.0]*DIMENSIONS},
                {"index":0,"embedding":[1.0]*DIMENSIONS}],"usage":{"prompt_tokens":7}})
        provider=OpenAIEmbeddingProvider("test-key",transport=httpx.MockTransport(handler))
        result=await provider.embed(["текст 1","текст 2"])
        self.assertEqual(result.vectors[0][0],1.0)
        self.assertEqual(result.vectors[1][0],2.0)
        self.assertEqual(result.prompt_tokens,7)

    async def test_reject_invalid_response_and_redact_http_fail(self):
        for payload in [
            {"model":"wrong","data":[]},
            {"model":"text-embedding-3-small","data":[{"index":0,"embedding":[0.0]*DIMENSIONS}]},
            {"model":"text-embedding-3-small","data":[{"index":0,"embedding":[1.0]}]},
            {"model":"text-embedding-3-small","data":[{"index":1,"embedding":[1.0]*DIMENSIONS}]},
        ]:
            p=OpenAIEmbeddingProvider("test-secret",transport=httpx.MockTransport(lambda r:httpx.Response(200,json=payload)))
            with self.assertRaises(ServiceError) as e:
                await p.embed(["text"])
            self.assertNotIn("test-secret",str(e.exception))
        p=OpenAIEmbeddingProvider("test-secret",transport=httpx.MockTransport(lambda r:httpx.Response(429,text="test-secret")))
        with self.assertRaises(ServiceError) as e:
            await p.embed(["text"])
        self.assertNotIn("test-secret",str(e.exception))

    def test_vector_invalid(self):
        for raw in ([1.0]*3,[0.0]*DIMENSIONS,[float("nan")]*DIMENSIONS,[float("inf")]*DIMENSIONS,[True]*DIMENSIONS):
            with self.assertRaises(ValueError):
                validated_vector(raw)


class RetrievalHTTPTests(unittest.IsolatedAsyncioTestCase):
    def test_live_provider_cannot_be_accidentally_enabled(self):
        with self.assertRaises(ValueError):
            OpenAIEmbeddingProvider("test-key")
        mock_only=OpenAIEmbeddingProvider("test-key",transport=httpx.MockTransport(lambda r:httpx.Response(500)))
        with self.assertRaises(ValueError):
            create_app(Settings(),embedding_provider=mock_only)

    async def test_sources_and_disabled_api(self):
        app=create_app(Settings())
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://test") as c:
            url=await make_dataset(c)
            r=(await c.post(url,files=multipart())).json()
            rev="/api/v1/revisions/"+r["id"]
            search=rev+"/retrieval/search"
            result=await c.post(search,json={"query":"Срок оплаты C-002","k":2})
            self.assertEqual(result.status_code,200,result.text)
            found=result.json()
            self.assertEqual(found["mode"],"lexical")
            self.assertEqual(found["hits"][0]["page"],2)
            h=found["hits"][0]
            e=(await c.get(f"{rev}/evidence/{h['evidence_id']}")).json()
            self.assertEqual(e["text"][h["start"]:h["end"]],h["text"])
            self.assertEqual(e["document"]["sha256"],h["source_sha256"])
            self.assertEqual((await c.post(search,json={"query":"Оплата","k":6})).status_code,422)
            self.assertEqual((await c.post(search,json={"query":" "})).status_code,422)
            self.assertEqual((await c.post(search,json={"query":"Оплата","mode":"semantic"})).status_code,503)
            self.assertEqual((await c.post(rev+"/retrieval/index/"+h["document_id"])).status_code,503)
            self.assertEqual((await c.post(rev+"/contracts/C-002/propose")).status_code,503)
            self.assertEqual((await c.get(rev)).json()["version"],1)
            cfg=(await c.get("/api/v1/config")).json()
            self.assertTrue(cfg["lexical_search_available"])
            self.assertFalse(cfg["semantic_search_available"])
            self.assertFalse(cfg["proposal_available"])

    async def test_injected_vector_provider(self):
        app=create_app(Settings(),embedding_provider=FakeEmbeddingProvider())
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://test") as c:
            url=await make_dataset(c)
            r=(await c.post(url,files=multipart())).json()
            rev="/api/v1/revisions/"+r["id"]
            d=next(d for d in r["documents"] if d["contract_hint"]=="C-002")
            idx=await c.post(rev+"/retrieval/index/"+d["id"])
            self.assertEqual(idx.status_code,200,idx.text)
            result=await c.post(rev+"/retrieval/search",json={"query":"Срок оплаты C-002","mode":"semantic"})
            self.assertEqual(result.status_code,200,result.text)
            self.assertEqual(result.json()["embedding_mode"],"test_fixture")
            self.assertTrue(result.json()["hits"])
            self.assertTrue(all(h["document_id"]==d["id"] for h in result.json()["hits"]))
