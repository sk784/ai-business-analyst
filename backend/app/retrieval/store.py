"""Vector index adapters: revision-scoped exact cosine, no ANN index at MVP scale."""
import asyncio
import math

from .chunks import CHUNKER_VERSION
from .embeddings import DIMENSIONS, validated_vector


def cosine(a, b):
    value = sum(x*y for x,y in zip(a,b)) / math.sqrt(sum(x*x for x in a)*sum(y*y for y in b))
    return max(-1.0, min(1.0, value))


def vector_literal(v, dimensions=DIMENSIONS):
    # asyncpg sends a text parameter; PostgreSQL casts it to vector. No SQL concatenation.
    return "[" + ",".join(str(x) for x in validated_vector(v, dimensions)) + "]"


class MemoryVectorStore:
    mode = "memory_exact_cosine"

    def __init__(self, dimensions=DIMENSIONS):
        self.dimensions = dimensions
        self._vectors = {}
        self._lock = asyncio.Lock()

    async def existing(self, rid, model, ids):
        async with self._lock:
            return {i for i in ids if (rid,model,i) in self._vectors}

    async def save(self, rid, model, pairs):
        validated = {(rid,model,c.id):validated_vector(v, self.dimensions) for c,v in pairs if c.revision_id==rid}
        if len(validated) != len(pairs):
            raise ValueError("wrong revision or duplicate chunk")
        async with self._lock:
            for key,val in validated.items():
                self._vectors.setdefault(key,val)

    async def rank(self, rid, model, ids, query, k):
        query=validated_vector(query, self.dimensions)
        async with self._lock:
            scores=[(i,cosine(query,self._vectors[(rid,model,i)]))
                    for i in ids if (rid,model,i) in self._vectors]
        return sorted(scores,key=lambda x:(-x[1],str(x[0])))[:k]


class PostgresVectorStore:
    mode = "pgvector_exact_cosine"

    def __init__(self, repository, dimensions=DIMENSIONS):
        self.dimensions = dimensions
        self.repository = repository

    async def existing(self, rid, model, ids):
        if not ids:
            return set()
        async with self.repository.connection() as c:
            rows=await c.fetch("""SELECT chunk_id FROM chunk_embeddings
                WHERE revision_id=$1 AND embedding_model=$2 AND dimensions=$3
                AND chunk_id=ANY($4::uuid[])""",rid,model,self.dimensions,list(ids))
            return {r["chunk_id"] for r in rows}

    async def save(self,rid,model,pairs):
        if any(ch.revision_id!=rid for ch,_ in pairs):
            raise ValueError("wrong revision")
        # All vectors validated before a transaction is opened.
        values=[(rid,ch.id,model,self.dimensions,vector_literal(v, self.dimensions)) for ch,v in pairs]
        docs=[(rid,ch.id,ch.document_id,ch.evidence_id,ch.page,ch.ordinal,ch.start,ch.end,
               ch.text,ch.text_sha,CHUNKER_VERSION) for ch,_ in pairs]
        async with self.repository.connection() as c:
            async with c.transaction():
                await c.executemany("""INSERT INTO document_chunks
                    (revision_id,id,document_id,evidence_id,page,ordinal,start_offset,end_offset,text,text_sha,chunker_version)
                    VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11)
                    ON CONFLICT(revision_id,id) DO NOTHING""",docs)
                await c.executemany("""INSERT INTO chunk_embeddings
                    (revision_id,chunk_id,embedding_model,dimensions,embedding)
                    VALUES($1,$2,$3,$4,$5::text::vector)
                    ON CONFLICT(revision_id,chunk_id,embedding_model,dimensions) DO NOTHING""",values)

    async def rank(self,rid,model,ids,query,k):
        if not ids:
            return []
        async with self.repository.connection() as c:
            rows=await c.fetch("""SELECT chunk_id,1-(embedding <=> $5::text::vector) AS score
                FROM chunk_embeddings WHERE revision_id=$1 AND embedding_model=$2 AND dimensions=$3
                AND chunk_id=ANY($4::uuid[])
                ORDER BY embedding <=> $5::text::vector,chunk_id LIMIT $6""",
                rid,model,self.dimensions,list(ids),vector_literal(query, self.dimensions),k)
            return [(r["chunk_id"],max(-1.0,min(1.0,float(r["score"])))) for r in rows]
