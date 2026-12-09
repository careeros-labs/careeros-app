"""Invoices for C2C and 1099 contracts: what was billed, when it was sent and paid.

The due date (sent_on + the invoice's or the contract's net days), the status and the days late are
worked out when read, never stored, so they are always right for today. Dollars only for now.
"""

from alembic import op

revision = "0035"
down_revision = "0034"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE invoices (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  contract_id uuid NOT NULL,
  number text NOT NULL CHECK (length(number) BETWEEN 1 AND 50),
  period_start date NOT NULL,
  period_end date NOT NULL,
  hours numeric(7, 2) CHECK (hours > 0),
  amount numeric(12, 2) NOT NULL CHECK (amount > 0),
  currency char(3) NOT NULL DEFAULT 'USD' CHECK (currency = 'USD'),
  sent_on date,
  net_days int CHECK (net_days BETWEEN 0 AND 180),
  paid_on date,
  paid_amount numeric(12, 2) CHECK (paid_amount > 0),
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK (period_end >= period_start),
  CHECK ((paid_on IS NULL) = (paid_amount IS NULL)),
  FOREIGN KEY (contract_id, workspace_id) REFERENCES contracts (id, workspace_id)
    ON DELETE CASCADE
);
CREATE UNIQUE INDEX invoices_number_key ON invoices (workspace_id, contract_id, lower(number));
CREATE INDEX invoices_created_idx ON invoices (workspace_id, created_at DESC, id DESC);

ALTER TABLE invoices ENABLE ROW LEVEL SECURITY;
ALTER TABLE invoices FORCE ROW LEVEL SECURITY;
CREATE POLICY invoices_ws ON invoices
  USING (workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()));

GRANT SELECT, INSERT, DELETE ON invoices TO careeros_app;
GRANT UPDATE (number, hours, amount, sent_on, net_days, paid_on, paid_amount)
  ON invoices TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
