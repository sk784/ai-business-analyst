"""Derived page chunks and versioned exact cosine embeddings."""
from alembic import op

revision = "0003_retrieval"
down_revision = "0002_import_revisions"
branch_labels = None
depends_on = None

def upgrade():
    op.execute("""ALTER TABLE evidence_refs ADD CONSTRAINT evidence_document_scope
                  UNIQUE(revision_id,id,document_id)""")
    op.execute("""CREATE TABLE document_chunks (
        revision_id UUID NOT NULL, id UUID NOT NULL, document_id UUID NOT NULL,
        evidence_id UUID NOT NULL, page INTEGER NOT NULL CHECK(page>0),
        ordinal INTEGER NOT NULL CHECK(ordinal>0),
        start_offset INTEGER NOT NULL CHECK(start_offset>=0),
        end_offset INTEGER NOT NULL CHECK(end_offset>start_offset),
        text TEXT NOT NULL CHECK(length(text) BETWEEN 1 AND 1200),
        text_sha CHAR(64) NOT NULL, chunker_version TEXT NOT NULL,
        PRIMARY KEY(revision_id,id),
        UNIQUE(revision_id,document_id,page,ordinal,chunker_version),
        FOREIGN KEY(revision_id,evidence_id,document_id)
            REFERENCES evidence_refs(revision_id,id,document_id),
        CHECK(length(text)=end_offset-start_offset)
    )""")
    op.execute("""CREATE TABLE chunk_embeddings (
        revision_id UUID NOT NULL, chunk_id UUID NOT NULL,
        embedding_model TEXT NOT NULL, dimensions INTEGER NOT NULL CHECK(dimensions=1536),
        embedding VECTOR(1536) NOT NULL, indexed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        PRIMARY KEY(revision_id,chunk_id,embedding_model,dimensions),
        FOREIGN KEY(revision_id,chunk_id) REFERENCES document_chunks(revision_id,id)
    )""")
    op.execute("CREATE INDEX embedding_scope ON chunk_embeddings(revision_id,embedding_model,dimensions)")


def downgrade():
    op.execute("DROP TABLE chunk_embeddings")
    op.execute("DROP TABLE document_chunks")
    op.execute("ALTER TABLE evidence_refs DROP CONSTRAINT evidence_document_scope")
