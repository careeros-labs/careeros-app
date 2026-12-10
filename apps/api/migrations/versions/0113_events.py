"""Events the person adds to the events radar (L2, R-417): a hiring event, job fair or meetup
they want to go to. Found events (from mail and job posts) are worked out when read, not stored.
"""

from alembic import op

revision = "0113"
down_revision = "0112"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE events (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  title text NOT NULL CHECK (length(title) BETWEEN 1 AND 200),
  on_day date NOT NULL,
  place text CHECK (length(place) <= 200),
  online boolean NOT NULL DEFAULT false,
  url text CHECK (length(url) <= 300),
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX events_user_idx ON events (workspace_id, user_id, on_day);

ALTER TABLE events ENABLE ROW LEVEL SECURITY;
ALTER TABLE events FORCE ROW LEVEL SECURITY;
CREATE POLICY events_self ON events
  USING (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()));

GRANT SELECT, INSERT, DELETE ON events TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
