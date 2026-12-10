"""Times a person can take calls: weekly windows (weekday + start and end) and one-off dated
windows, as wall-clock times in the person's own time zone, so a summer-time change keeps 9:00 at
9:00. Each row carries the zone; saving replaces the whole set. Scheduling replies offer only
these. A person's own rows only, also in a shared workspace (person_only, as in 0118).
"""

from alembic import op

revision = "0128"
down_revision = "0127"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE availability_windows (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  time_zone text NOT NULL CHECK (length(time_zone) BETWEEN 1 AND 64),
  weekday smallint CHECK (weekday BETWEEN 0 AND 6),
  on_date date,
  starts time NOT NULL,
  ends time NOT NULL,
  CHECK ((weekday IS NULL) <> (on_date IS NULL)),
  CHECK (starts < ends)
);
CREATE INDEX availability_windows_person_idx ON availability_windows (workspace_id, user_id);

ALTER TABLE availability_windows ENABLE ROW LEVEL SECURITY;
ALTER TABLE availability_windows FORCE ROW LEVEL SECURITY;
CREATE POLICY availability_windows_self ON availability_windows
  USING (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()));
CREATE POLICY person_only ON availability_windows AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));

GRANT SELECT, INSERT, DELETE ON availability_windows TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
