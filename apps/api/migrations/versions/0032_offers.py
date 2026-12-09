"""Offer cards: one offer a user is weighing, with the converter assumptions of the day it came.

assumptions_snapshot is that copy, so a later change to the defaults never silently changes an old
comparison. Notes are sealed with the owner's data key (platform/crypto.py). Dollars only for now.
"""

from alembic import op

revision = "0032"
down_revision = "0031"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE offers (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  application_id uuid REFERENCES applications ON DELETE SET NULL,
  rtr_id uuid REFERENCES rtr_records ON DELETE SET NULL,
  vendor_chain text[] NOT NULL DEFAULT '{}' CHECK (cardinality(vendor_chain) <= 6),
  end_client text CHECK (length(end_client) <= 200),
  rate_amount numeric(12, 2) NOT NULL CHECK (rate_amount > 0),
  rate_currency char(3) NOT NULL DEFAULT 'USD' CHECK (rate_currency = 'USD'),
  tax_term text NOT NULL CHECK (tax_term IN ('c2c', '1099', 'w2', 'salary')),
  net_days int CHECK (net_days BETWEEN 0 AND 180),
  pay_when_paid boolean NOT NULL DEFAULT false,
  start_date date,
  duration_months int CHECK (duration_months BETWEEN 1 AND 60),
  reply_by date,
  status text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'declined')),
  notes_enc bytea,
  assumptions_snapshot jsonb NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX offers_created_idx ON offers (workspace_id, created_at DESC, id DESC);

ALTER TABLE offers ENABLE ROW LEVEL SECURITY;
ALTER TABLE offers FORCE ROW LEVEL SECURITY;
CREATE POLICY offers_ws ON offers
  USING (workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()));

GRANT SELECT, INSERT, DELETE ON offers TO careeros_app;
GRANT UPDATE (vendor_chain, end_client, rate_amount, tax_term, net_days, pay_when_paid, start_date,
              duration_months, reply_by, status, notes_enc) ON offers TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
