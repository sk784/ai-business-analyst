import unittest
from uuid import uuid4

from app.application.revisions import ServiceError
from app.retrieval.chunks import chunks_for
from app.retrieval.hybrid import rank_hybrid, expand_term_query
from app.retrieval.service import RetrievalService
from app.retrieval.store import MemoryVectorStore
from tests.test_retrieval import FakeEmbeddingProvider,revision


class HybridTests(unittest.IsolatedAsyncioTestCase):
    async def test_fusion_recovers_lexical_payment_page(self):
        rev=revision()
        doc=next(d for d in rev.source.documents if d.contract_hint=="C-002")
        chunks=chunks_for(rev,{doc.id})
        pages={c.page:c for c in chunks}
        query="Когда требуется перечислить средства C-002?"
        # Deliberately adversarial semantic order, not a real model evaluation.
        sem=[(pages[1].id,0.9),(pages[2].id,0.8)]
        ranked=rank_hybrid(chunks,query,sem,2)
        self.assertEqual(ranked[0][0].page,2)
        self.assertTrue(all(ch.document_id==doc.id for ch,_ in ranked))
        self.assertEqual(expand_term_query("Штраф за срок оплаты"),"Штраф за срок оплаты")
        # Direct exact query must not be diluted by expansion.
        doc1=next(d for d in rev.source.documents if d.contract_hint=="C-001")
        first=chunks_for(rev,{doc1.id})
        by_page={c.page:c for c in first}
        ordered=[(by_page[2].id,0.9),(by_page[1].id,0.8)]
        self.assertEqual(rank_hybrid(first,"Какой срок оплаты по C-001?",ordered,2)[0][0].page,2)
        # No lexical matches: returns the same candidate order; no false lexical score.
        self.assertEqual([c.page for c,_ in rank_hybrid(chunks,"космос двигатель",sem,2)],[1,2])
        with self.assertRaises(ValueError):
            rank_hybrid(chunks,query,[(uuid4(),0.99)],2)

    async def test_explicit_index_scope_and_no_silent_fallback(self):
        rev=revision()
        p=FakeEmbeddingProvider()
        service=RetrievalService(MemoryVectorStore(),p)
        doc=next(d for d in rev.source.documents if d.contract_hint=="C-002")
        with self.assertRaises(ServiceError) as err:
            await service.search(rev,"Срок оплаты C-002",mode="hybrid")
        self.assertEqual(err.exception.code,"INDEX_REQUIRED")
        await service.index_document(rev,doc.id)
        result=await service.search(rev,"Срок оплаты C-002",mode="hybrid")
        self.assertEqual(result["ranking"],"rrf_bm25_cosine")
        self.assertEqual(result["provider_calls"],1)
        self.assertTrue(all(h["document_id"]==str(doc.id) for h in result["hits"]))
        before=p.calls
        bad=await service.search(rev,"Срок оплаты C-999",mode="hybrid")
        self.assertEqual(bad["status"],"NO_MATCH")
        self.assertEqual(p.calls,before)
        with self.assertRaises(ServiceError) as err:
            await RetrievalService(MemoryVectorStore()).search(rev,"Оплата",mode="hybrid")
        self.assertEqual(err.exception.code,"EMBEDDINGS_DISABLED")
