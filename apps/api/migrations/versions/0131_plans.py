"""Plans: one row per person with the weekly targets, today's time budget and tasks, and when the
"be findable" reminder was last done or snoozed.

Today's tasks belong to `day` (the person's own date); a new day starts with none. The row is the
person's own, so the policy checks the user as well as the workspace.

Was 0037 on the d2 branch; renumbered to follow main (down_revision 0127).
"""

from alembic import op

revision = "0131"
down_revision = "0127"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE plans (
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  applications_target int CHECK (applications_target BETWEEN 0 AND 100),
  messages_target int CHECK (messages_target BETWEEN 0 AND 50),
  day date,
  day_minutes int CHECK (day_minutes IN (15, 30, 60, 120)),
  day_tasks jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(day_tasks) = 'array'),
  findable_done_at timestamptz,
  findable_snoozed_until timestamptz,
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (workspace_id, user_id)
);
CREATE INDEX plans_user_idx ON plans (user_id);

ALTER TABLE plans ENABLE ROW LEVEL SECURITY;
ALTER TABLE plans FORCE ROW LEVEL SECURITY;
CREATE POLICY plans_own ON plans
  USING (workspace_id = (SELECT app_workspace_id()) AND user_id = (SELECT app_user_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()) AND user_id = (SELECT app_user_id()));

GRANT SELECT, INSERT ON plans TO careeros_app;
GRANT UPDATE (applications_target, messages_target, day, day_minutes, day_tasks, findable_done_at,
              findable_snoozed_until, updated_at) ON plans TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
