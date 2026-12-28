"""Enable pgvector; business tables arrive with the import/revision milestone."""
from alembic import op

revision = "0001_enable_vector"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")


def downgrade():
    # Do not remove a possibly shared extension, especially with dependents.
    pass
