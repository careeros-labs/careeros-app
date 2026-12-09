"""Contract extensions (each one a row that never changes, so the history is kept) and the fields
a contract's life changes: end date, status, end reason and the rate history.
"""

from alembic import op

revision = "0034"
down_revision = "0033"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

ALTER TABLE contracts ADD COLUMN end_reason text CHECK (length(end_reason) <= 500);

CREATE TABLE contract_extensions (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  contract_id uuid NOT NULL REFERENCES contracts ON DELETE CASCADE,
  end_date date NOT NULL,
  rate_amount numeric(12, 2) CHECK (rate_amount > 0),
  from_date date,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX contract_extensions_contract_idx
  ON contract_extensions (workspace_id, contract_id, created_at);

ALTER TABLE contract_extensions ENABLE ROW LEVEL SECURITY;
ALTER TABLE contract_extensions FORCE ROW LEVEL SECURITY;
CREATE POLICY contract_extensions_ws ON contract_extensions
  USING (workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()));

GRANT SELECT, INSERT ON contract_extensions TO careeros_app;
GRANT UPDATE (end_date, status, end_reason, rate_history) ON contracts TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
