"""Saved searches: a name, the search filters, and an alert setting.

At most 20 searches with alerts per workspace, and at most one Fast-lane search, which is the only
kind of new-job alert allowed to push.
"""

from alembic import op

revision = "0007"
down_revision = "0006"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE saved_searches (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  name text NOT NULL CHECK (length(name) BETWEEN 1 AND 100),
  filters jsonb NOT NULL,
  frequency text NOT NULL DEFAULT 'daily' CHECK (frequency IN ('daily', 'weekly')),
  notify boolean NOT NULL DEFAULT false,
  fast_lane boolean NOT NULL DEFAULT false,
  last_sent_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK (notify OR NOT fast_lane)
);
CREATE INDEX saved_searches_workspace_idx ON saved_searches (workspace_id, created_at);
CREATE UNIQUE INDEX saved_searches_one_fast_lane ON saved_searches (workspace_id) WHERE fast_lane;

ALTER TABLE saved_searches ENABLE ROW LEVEL SECURITY;
ALTER TABLE saved_searches FORCE ROW LEVEL SECURITY;
CREATE POLICY saved_searches_ws ON saved_searches
  USING (workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()));

GRANT SELECT, INSERT, DELETE ON saved_searches TO careeros_app;
GRANT UPDATE (name, filters, frequency, notify, fast_lane) ON saved_searches TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
