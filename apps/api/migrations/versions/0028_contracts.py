"""Contracts: the engagement an accepted offer became, with its dates, rate history and status.

One contract per offer (a unique offer_id), so accepting twice makes one. stage_before and
undo_until let the user undo an accept for 30 minutes: the contract row is removed and the
application goes back to stage_before through the tracker, as a new event.
"""

from alembic import op

revision = "0028"
down_revision = "0026"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE contracts (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  offer_id uuid UNIQUE REFERENCES offers ON DELETE SET NULL,
  application_id uuid REFERENCES applications ON DELETE SET NULL,
  client text CHECK (length(client) <= 200),
  vendor_chain text[] NOT NULL DEFAULT '{}' CHECK (cardinality(vendor_chain) <= 6),
  rate_history jsonb NOT NULL,
  start_date date,
  end_date date,
  status text NOT NULL DEFAULT 'active'
    CHECK (status IN ('active', 'ended', 'extended', 'cut_early', 'converted')),
  net_days int CHECK (net_days BETWEEN 0 AND 180),
  stage_before text,
  undo_until timestamptz NOT NULL DEFAULT now() + interval '30 minutes',
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK (end_date IS NULL OR start_date IS NULL OR end_date >= start_date)
);
CREATE INDEX contracts_created_idx ON contracts (workspace_id, created_at DESC, id DESC);

ALTER TABLE contracts ENABLE ROW LEVEL SECURITY;
ALTER TABLE contracts FORCE ROW LEVEL SECURITY;
CREATE POLICY contracts_ws ON contracts
  USING (workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()));

-- DELETE only for the undo, and the database itself allows it only inside the 30 minutes.
CREATE POLICY contracts_undo_only ON contracts AS RESTRICTIVE FOR DELETE TO careeros_app
  USING (undo_until > now());
GRANT SELECT, INSERT, DELETE ON contracts TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
