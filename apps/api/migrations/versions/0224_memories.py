"""What CareerOS remembers (CO-AI-05): short rules the agent learned from the person's edits, each
with where it came from. The person reads, edits and deletes them; with learning off nothing new
is kept. Profile facts are not copied here: they live in Profile only. A person's own rows only,
also in a shared workspace (person_only, as in 0118).
"""

from alembic import op

revision = "0224"
down_revision = "0191"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE memories (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  text text NOT NULL CHECK (char_length(text) BETWEEN 1 AND 500),
  source text NOT NULL CHECK (char_length(source) BETWEEN 1 AND 200),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX memories_person_idx ON memories (workspace_id, user_id, created_at);
ALTER TABLE memories ENABLE ROW LEVEL SECURITY;
ALTER TABLE memories FORCE ROW LEVEL SECURITY;
CREATE POLICY memories_own ON memories
  USING (workspace_id = (SELECT app_workspace_id()) AND user_id = (SELECT app_user_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()) AND user_id = (SELECT app_user_id()));
CREATE POLICY person_only ON memories AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));
GRANT SELECT, INSERT, DELETE ON memories TO careeros_app;
GRANT UPDATE (text, updated_at) ON memories TO careeros_app;

CREATE TABLE memory_settings (
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  learn_from_edits boolean NOT NULL DEFAULT true,
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (workspace_id, user_id)
);
ALTER TABLE memory_settings ENABLE ROW LEVEL SECURITY;
ALTER TABLE memory_settings FORCE ROW LEVEL SECURITY;
CREATE POLICY memory_settings_own ON memory_settings
  USING (workspace_id = (SELECT app_workspace_id()) AND user_id = (SELECT app_user_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()) AND user_id = (SELECT app_user_id()));
CREATE POLICY person_only ON memory_settings AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));
GRANT SELECT, INSERT ON memory_settings TO careeros_app;
GRANT UPDATE (learn_from_edits, updated_at) ON memory_settings TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
