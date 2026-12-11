"""CO-EVAL-06: a person's answer on a gap row, "Learn later" or "Not for me". One row per skill,
not per job, so the same gap carries the answer on every posting. Clearing deletes the row.
The action log (action_events) takes the new type gap.action.
"""

from alembic import op

revision = "0214"
down_revision = "0187"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE skill_plans (
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  skill text NOT NULL CHECK (length(skill) BETWEEN 1 AND 80),
  plan text NOT NULL CHECK (plan IN ('learn_later', 'not_for_me')),
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (user_id, skill)
);

ALTER TABLE skill_plans ENABLE ROW LEVEL SECURITY;
ALTER TABLE skill_plans FORCE ROW LEVEL SECURITY;
CREATE POLICY skill_plans_self ON skill_plans
  USING (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()));
CREATE POLICY person_only ON skill_plans AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id()))
  WITH CHECK (user_id = (SELECT app_user_id()));

GRANT SELECT, INSERT, DELETE ON skill_plans TO careeros_app;
GRANT UPDATE (plan, updated_at) ON skill_plans TO careeros_app;

-- The answer is an action on the gap report (CO-EVAL-06), so the log takes a new type.
ALTER TABLE action_events DROP CONSTRAINT action_events_type_check;
ALTER TABLE action_events ADD CONSTRAINT action_events_type_check
  CHECK (type IN ('job.impression', 'job.open', 'job.save', 'job.pass',
                  'app.applied', 'app.reply', 'interview.scheduled', 'gap.action'));
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
