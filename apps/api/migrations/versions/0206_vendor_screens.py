"""Vendor screener answers (CO-TRUST-02): the person's Yes / No / Later for a vendor's first mail.

re-point at landing: down_revision is this tree's head (0187); the lander sets main's head.
The key is the vendor's registrable mail domain ("apexsystems.example"). Private to the person.
"""

from alembic import op

revision = "0206"
down_revision = "0187"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE vendor_screens (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  vendor_key text NOT NULL CHECK (length(vendor_key) BETWEEN 3 AND 120),
  answer text NOT NULL CHECK (answer IN ('yes', 'no', 'later')),
  answered_at timestamptz NOT NULL DEFAULT now(),
  muted_until timestamptz,
  ask_again_at timestamptz,
  UNIQUE (workspace_id, user_id, vendor_key)
);

ALTER TABLE vendor_screens ENABLE ROW LEVEL SECURITY;
ALTER TABLE vendor_screens FORCE ROW LEVEL SECURITY;
CREATE POLICY vendor_screens_self ON vendor_screens
  USING (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()));
CREATE POLICY person_only ON vendor_screens AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id()))
  WITH CHECK (user_id = (SELECT app_user_id()));

GRANT SELECT, INSERT ON vendor_screens TO careeros_app;
GRANT UPDATE (answer, answered_at, muted_until, ask_again_at) ON vendor_screens TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
