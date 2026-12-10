"""The person's approved split of effort by channel, kept as history: one row per approval, never
changed. The newest row is the plan in force; with none, the default split applies.
"""

from alembic import op

revision = "0093"
down_revision = "0092"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE channel_plans (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  shares jsonb NOT NULL CHECK (jsonb_typeof(shares) = 'object'),
  approved_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX channel_plans_user_idx ON channel_plans (workspace_id, user_id, approved_at DESC);

ALTER TABLE channel_plans ENABLE ROW LEVEL SECURITY;
ALTER TABLE channel_plans FORCE ROW LEVEL SECURITY;
CREATE POLICY channel_plans_self ON channel_plans
  USING (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()));

-- History: rows are only added.
GRANT SELECT, INSERT ON channel_plans TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
