"""Allow versioned local 1024-dimensional embeddings alongside existing 1536 vectors."""
from alembic import op

revision = "0005_local_vectors"
down_revision = "0004_ai_budget"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE chunk_embeddings DROP CONSTRAINT chunk_embeddings_dimensions_check")
    op.execute("ALTER TABLE chunk_embeddings ALTER COLUMN embedding TYPE vector")
    op.execute("ALTER TABLE chunk_embeddings ADD CONSTRAINT chunk_embeddings_dimensions_check CHECK (dimensions IN (1024,1536) AND vector_dims(embedding)=dimensions)")


def downgrade():
    # Never silently delete local vectors to permit downgrade.
    op.execute("""DO $$ BEGIN IF EXISTS (SELECT 1 FROM chunk_embeddings WHERE dimensions<>1536)
        THEN RAISE EXCEPTION 'Remove local 1024-dimensional embeddings deliberately before downgrade'; END IF; END $$""")
    op.execute("ALTER TABLE chunk_embeddings DROP CONSTRAINT chunk_embeddings_dimensions_check")
    op.execute("ALTER TABLE chunk_embeddings ALTER COLUMN embedding TYPE vector(1536)")
    op.execute("ALTER TABLE chunk_embeddings ADD CONSTRAINT chunk_embeddings_dimensions_check CHECK (dimensions=1536)")
