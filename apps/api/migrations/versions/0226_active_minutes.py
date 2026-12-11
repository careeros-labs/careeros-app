"""NFR-12: the person's own time in CareerOS (careeros-architecture product/requirements.md NFR-12).
One row for each minute the person was active on a page, so a second ping in the same minute adds
nothing. Only the minute is kept, never what they did. A person's own rows only (person_only); rows
go with the account.
"""

from alembic import op

revision = "0226"
down_revision = "0206"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE active_minutes (
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  minute timestamptz NOT NULL CHECK (minute = date_trunc('minute', minute)),
  PRIMARY KEY (workspace_id, user_id, minute)
);
ALTER TABLE active_minutes ENABLE ROW LEVEL SECURITY;
ALTER TABLE active_minutes FORCE ROW LEVEL SECURITY;
CREATE POLICY active_minutes_own ON active_minutes
  USING (workspace_id = (SELECT app_workspace_id()) AND user_id = (SELECT app_user_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()) AND user_id = (SELECT app_user_id()));
CREATE POLICY person_only ON active_minutes AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));
GRANT SELECT, INSERT ON active_minutes TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
