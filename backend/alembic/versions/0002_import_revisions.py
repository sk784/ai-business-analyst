"""Immutable import revisions, physical row provenance and saved audit reports."""
from alembic import op

revision = "0002_import_revisions"
down_revision = "0001_enable_vector"
branch_labels = None
depends_on = None

DDL = (
    """CREATE TABLE datasets (
        id UUID PRIMARY KEY, name TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 120),
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )""",
    """CREATE TABLE dataset_revisions (
        id UUID PRIMARY KEY, dataset_id UUID NOT NULL REFERENCES datasets(id),
        rev_no INTEGER NOT NULL CHECK (rev_no > 0), version INTEGER NOT NULL CHECK (version > 0),
        state TEXT NOT NULL CHECK (state IN ('DRAFT','SEALED')),
        input_hash CHAR(64) NOT NULL, warnings JSONB NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(), UNIQUE(dataset_id, rev_no)
    )""",
    "CREATE INDEX revision_fingerprint ON dataset_revisions(dataset_id, input_hash)",
    """CREATE TABLE import_operations (
        dataset_id UUID NOT NULL REFERENCES datasets(id), key TEXT NOT NULL,
        fingerprint CHAR(64) NOT NULL, force_new BOOLEAN NOT NULL,
        revision_id UUID NOT NULL REFERENCES dataset_revisions(id),
        PRIMARY KEY(dataset_id,key)
    )""",
    """CREATE TABLE source_documents (
        revision_id UUID NOT NULL REFERENCES dataset_revisions(id), id UUID NOT NULL,
        role TEXT NOT NULL CHECK (role IN ('CONTRACT','INVOICES','PAYMENTS')),
        name TEXT NOT NULL, sha256 CHAR(64) NOT NULL, mime TEXT NOT NULL,
        content BYTEA NOT NULL, parse_state TEXT NOT NULL, contract_hint TEXT,
        PRIMARY KEY(revision_id,id), CHECK(octet_length(content) <= 10485760)
    )""",
    """CREATE UNIQUE INDEX one_register_per_role ON source_documents(revision_id,role)
        WHERE role IN ('INVOICES','PAYMENTS')""",
    """CREATE TABLE evidence_refs (
        revision_id UUID NOT NULL, id UUID NOT NULL, document_id UUID NOT NULL,
        kind TEXT NOT NULL CHECK(kind IN ('PDF','TABLE')), page INTEGER,
        sheet TEXT, record INTEGER, physical_row INTEGER, text TEXT, values_json JSONB NOT NULL,
        PRIMARY KEY(revision_id,id),
        FOREIGN KEY(revision_id, document_id) REFERENCES source_documents(revision_id,id),
        CHECK ((kind='PDF' AND page>0 AND physical_row IS NULL AND text IS NOT NULL)
            OR (kind='TABLE' AND physical_row>0 AND page IS NULL AND record>0))
    )""",
    """CREATE TABLE contracts (
        revision_id UUID NOT NULL REFERENCES dataset_revisions(id), contract_id TEXT NOT NULL,
        supplier_id TEXT NOT NULL, identity_status TEXT NOT NULL, term_type TEXT NOT NULL,
        term_status TEXT NOT NULL, calendar_days INTEGER, fixed_due_date DATE, trigger TEXT,
        evidence_id UUID, quote TEXT, PRIMARY KEY(revision_id,contract_id),
        FOREIGN KEY(revision_id,evidence_id) REFERENCES evidence_refs(revision_id,id),
        CHECK(calendar_days IS NULL OR calendar_days BETWEEN 0 AND 365)
    )""",
    """CREATE TABLE invoice_rows (
        revision_id UUID NOT NULL, evidence_id UUID NOT NULL,
        invoice_id TEXT NOT NULL, supplier_id TEXT NOT NULL, supplier_name TEXT NOT NULL,
        contract_id TEXT NOT NULL, invoice_date DATE NOT NULL, approval_status TEXT NOT NULL,
        approved_on DATE, amount NUMERIC(14,2) NOT NULL CHECK(amount>0),
        currency TEXT NOT NULL CHECK(currency='RUB'),
        PRIMARY KEY(revision_id,evidence_id),
        FOREIGN KEY(revision_id,evidence_id) REFERENCES evidence_refs(revision_id,id),
        FOREIGN KEY(revision_id,contract_id) REFERENCES contracts(revision_id,contract_id),
        CHECK((approval_status='APPROVED' AND approved_on>=invoice_date AND approved_on IS NOT NULL)
           OR (approval_status='UNCONFIRMED' AND approved_on IS NULL))
    )""",
    "CREATE INDEX invoice_business_id ON invoice_rows(revision_id,invoice_id)",
    """CREATE TABLE payment_rows (
        revision_id UUID NOT NULL, evidence_id UUID NOT NULL, payment_id TEXT NOT NULL,
        supplier_id TEXT, invoice_id TEXT, payment_date DATE NOT NULL,
        amount NUMERIC(14,2) NOT NULL CHECK(amount>0),
        currency TEXT NOT NULL CHECK(currency='RUB'), purpose TEXT NOT NULL,
        PRIMARY KEY(revision_id,evidence_id),
        FOREIGN KEY(revision_id,evidence_id) REFERENCES evidence_refs(revision_id,id)
    )""",
    "CREATE INDEX payment_business_id ON payment_rows(revision_id,payment_id)",
    """CREATE TABLE analysis_runs (
        id UUID PRIMARY KEY, revision_id UUID NOT NULL REFERENCES dataset_revisions(id),
        as_of DATE NOT NULL, completeness BOOLEAN NOT NULL, rule_version TEXT NOT NULL,
        result JSONB NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        UNIQUE(revision_id,as_of,completeness,rule_version)
    )""",
)


def upgrade():
    for statement in DDL:
        op.execute(statement)


def downgrade():
    for table in ("analysis_runs", "payment_rows", "invoice_rows", "contracts",
                  "evidence_refs", "source_documents", "import_operations",
                  "dataset_revisions", "datasets"):
        op.execute("DROP TABLE " + table)
