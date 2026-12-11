"""CO-AUTO-01: a person's autonomy level (0 to 4) per task. A row exists only once the person set
one; otherwise the default in code (autopilot/levels.py) applies, as does the ceiling, which is
never stored. A new table: no data is changed.
"""

from alembic import op

revision = "0189"
down_revision = "0170"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE autonomy_levels (
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  task text NOT NULL CHECK (task ~ '^[a-z_]{1,60}$'),
  level smallint NOT NULL CHECK (level BETWEEN 0 AND 4),
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (user_id, task)
);
CREATE INDEX autonomy_levels_workspace_idx ON autonomy_levels (workspace_id);

ALTER TABLE autonomy_levels ENABLE ROW LEVEL SECURITY;
ALTER TABLE autonomy_levels FORCE ROW LEVEL SECURITY;
CREATE POLICY autonomy_levels_ws ON autonomy_levels
  USING (workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()));
CREATE POLICY person_only ON autonomy_levels AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));

GRANT SELECT, INSERT ON autonomy_levels TO careeros_app;
GRANT UPDATE (level, updated_at) ON autonomy_levels TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
