"""The money clock (CO-USR-07): a savings range, or exact numbers sealed with the person's own
key, or off. Private to the person; the runway is worked out on read, never stored.
"""

from alembic import op

revision = "0188"
down_revision = "0193"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE money_profile (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  runway_mode text NOT NULL DEFAULT 'range' CHECK (runway_mode IN ('exact', 'range', 'off')),
  range_bucket text CHECK (range_bucket IN ('lt1', '1to3', '3to6', '6plus')),
  savings_enc bytea,
  monthly_spend_enc bytea,
  confirmed_at timestamptz NOT NULL DEFAULT now(),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (workspace_id, user_id)
);

ALTER TABLE money_profile ENABLE ROW LEVEL SECURITY;
ALTER TABLE money_profile FORCE ROW LEVEL SECURITY;
CREATE POLICY money_profile_self ON money_profile
  USING (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()));
CREATE POLICY person_only ON money_profile AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id()))
  WITH CHECK (user_id = (SELECT app_user_id()));

GRANT SELECT, INSERT ON money_profile TO careeros_app;
GRANT UPDATE (runway_mode, range_bucket, savings_enc, monthly_spend_enc, confirmed_at, updated_at)
  ON money_profile TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
