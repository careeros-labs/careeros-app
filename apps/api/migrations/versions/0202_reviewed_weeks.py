"""The weekly rhythm (book CO-UX-13): which weeks the person opened the weekly review and pressed
Done. One row per person per week (week_start is the Monday on the person's clock). A paused
week is a row with paused = true: it never counts against. No streak is kept.
"""

from alembic import op

revision = "0202"
down_revision = "0187"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE reviewed_weeks (
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  week_start date NOT NULL CHECK (extract(isodow FROM week_start) = 1),
  paused boolean NOT NULL DEFAULT false,
  reviewed_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (user_id, week_start)
);
CREATE INDEX reviewed_weeks_workspace_idx ON reviewed_weeks (workspace_id);
ALTER TABLE reviewed_weeks ENABLE ROW LEVEL SECURITY;
ALTER TABLE reviewed_weeks FORCE ROW LEVEL SECURITY;
CREATE POLICY reviewed_weeks_own ON reviewed_weeks
  USING (workspace_id = (SELECT app_workspace_id()) AND user_id = (SELECT app_user_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()) AND user_id = (SELECT app_user_id()));
CREATE POLICY person_only ON reviewed_weeks AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));
GRANT SELECT, INSERT ON reviewed_weeks TO careeros_app;
GRANT UPDATE (paused, reviewed_at) ON reviewed_weeks TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
