"""Vendor records: the vendors a user works with, one per name, with notes and an avoid flag.

Logging an RTR adds its vendor here. vendor_key is the name folded the same way as
rtr_records.vendor_key, which is how a vendor's scorecard finds its RTRs.
"""

from alembic import op

revision = "0025"
down_revision = "0024"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE vendor_records (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  name text NOT NULL CHECK (length(name) BETWEEN 1 AND 200),
  vendor_key text NOT NULL,
  kind text CHECK (kind IN ('prime_vendor', 'staffing_agency', 'implementation_partner',
                            'consulting_firm')),
  notes text CHECK (length(notes) <= 4000),
  avoid boolean NOT NULL DEFAULT false,
  avoid_reason text CHECK (length(avoid_reason) <= 500),
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX vendor_records_key ON vendor_records (workspace_id, vendor_key);
-- The scorecard groups a workspace's RTRs by vendor. rtr_records is new in this release (0024), so
-- it is empty here and a plain index blocks nothing.
-- squawk-ignore require-concurrent-index-creation
CREATE INDEX rtr_records_vendor_idx ON rtr_records (workspace_id, vendor_key);

ALTER TABLE vendor_records ENABLE ROW LEVEL SECURITY;
ALTER TABLE vendor_records FORCE ROW LEVEL SECURITY;
CREATE POLICY vendor_records_ws ON vendor_records
  USING (workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()));

GRANT SELECT, INSERT ON vendor_records TO careeros_app;
GRANT UPDATE (kind, notes, avoid, avoid_reason) ON vendor_records TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
