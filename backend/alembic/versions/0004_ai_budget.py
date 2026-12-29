"""Durable simulation-only AI budget, run claims and per-request accounting."""
from alembic import op

revision = "0004_ai_budget"
down_revision = "0003_retrieval"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE ai_budget_accounts (
        id UUID PRIMARY KEY,
        mode TEXT NOT NULL CHECK(mode='simulation'),
        limit_nanos BIGINT NOT NULL CHECK(limit_nanos BETWEEN 0 AND 1000000000000),
        blocked BOOLEAN NOT NULL DEFAULT FALSE,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )""")
    op.execute("""CREATE TABLE ai_budget_runs (
        account_id UUID NOT NULL REFERENCES ai_budget_accounts(id),
        run_id UUID NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        PRIMARY KEY(account_id,run_id)
    )""")
    op.execute("""CREATE TABLE ai_budget_calls (
        account_id UUID NOT NULL,
        run_id UUID NOT NULL,
        request_id UUID NOT NULL,
        kind TEXT NOT NULL CHECK(kind IN ('planner','embedding')),
        input_cap INTEGER NOT NULL CHECK(input_cap BETWEEN 1 AND 1000000),
        output_cap INTEGER NOT NULL CHECK(output_cap BETWEEN 0 AND 1000000),
        input_rate BIGINT NOT NULL CHECK(input_rate BETWEEN 1 AND 1000000),
        output_rate BIGINT NOT NULL CHECK(output_rate BETWEEN 0 AND 1000000),
        reserved_nanos BIGINT NOT NULL CHECK(reserved_nanos > 0),
        status TEXT NOT NULL CHECK(status IN ('RESERVED','SETTLED','UNCERTAIN','OVERRUN')),
        input_tokens INTEGER CHECK(input_tokens BETWEEN 0 AND 10000000),
        output_tokens INTEGER CHECK(output_tokens BETWEEN 0 AND 10000000),
        actual_nanos BIGINT CHECK(actual_nanos>=0),
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        finished_at TIMESTAMPTZ,
        PRIMARY KEY(account_id,request_id),
        FOREIGN KEY(account_id,run_id) REFERENCES ai_budget_runs(account_id,run_id),
        CHECK(reserved_nanos=input_cap*input_rate+output_cap*output_rate),
        CHECK((status IN ('RESERVED','UNCERTAIN') AND actual_nanos IS NULL
               AND input_tokens IS NULL AND output_tokens IS NULL)
           OR (status IN ('SETTLED','OVERRUN') AND actual_nanos IS NOT NULL
               AND input_tokens IS NOT NULL AND output_tokens IS NOT NULL
               AND actual_nanos=input_tokens*input_rate+output_tokens*output_rate)),
        CHECK((status='RESERVED')=(finished_at IS NULL))
    )""")
    op.execute("CREATE INDEX ai_budget_calls_run ON ai_budget_calls(account_id,run_id)")


def downgrade():
    op.execute("DROP TABLE ai_budget_calls")
    op.execute("DROP TABLE ai_budget_runs")
    op.execute("DROP TABLE ai_budget_accounts")
