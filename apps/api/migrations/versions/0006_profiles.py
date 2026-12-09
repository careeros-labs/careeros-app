"""Profiles (one per target role), their facts with full history, and uploaded resumes.

A fact never changes in place: a new value is a new row that points to the one it replaces, so we
always know what a resume or a form was built from.
"""

from alembic import op

revision = "0006"
down_revision = "0005"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE profiles (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  name text NOT NULL CHECK (length(name) BETWEEN 1 AND 100),
  is_default boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX profiles_workspace_idx ON profiles (workspace_id);
CREATE UNIQUE INDEX profiles_one_default ON profiles (workspace_id) WHERE is_default;

CREATE TABLE profile_facts (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  profile_id uuid NOT NULL REFERENCES profiles ON DELETE CASCADE,
  key text NOT NULL CHECK (key ~ '^[a-z][a-z0-9_.]{0,63}$'),
  value jsonb NOT NULL,
  source text NOT NULL CHECK (source IN ('user', 'resume', 'import', 'ai')),
  confirmed_at timestamptz,
  version int NOT NULL CHECK (version > 0),
  prev_id uuid REFERENCES profile_facts,
  changed_by uuid REFERENCES users ON DELETE SET NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (profile_id, key, version)
);
CREATE INDEX profile_facts_workspace_idx ON profile_facts (workspace_id);

CREATE TABLE resumes (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  filename text NOT NULL CHECK (length(filename) BETWEEN 1 AND 200),
  content_type text NOT NULL,
  size_bytes int NOT NULL CHECK (size_bytes > 0),
  sha256 bytea NOT NULL,
  body bytea NOT NULL,
  text text NOT NULL,
  line_count int NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (workspace_id, sha256)
);

ALTER TABLE profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE profiles FORCE ROW LEVEL SECURITY;
ALTER TABLE profile_facts ENABLE ROW LEVEL SECURITY;
ALTER TABLE profile_facts FORCE ROW LEVEL SECURITY;
ALTER TABLE resumes ENABLE ROW LEVEL SECURITY;
ALTER TABLE resumes FORCE ROW LEVEL SECURITY;
CREATE POLICY profiles_ws ON profiles
  USING (workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()));
CREATE POLICY profile_facts_ws ON profile_facts
  USING (workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()));
CREATE POLICY resumes_ws ON resumes
  USING (workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()));

GRANT SELECT, INSERT ON profiles, profile_facts, resumes TO careeros_app;
GRANT UPDATE (name, is_default) ON profiles TO careeros_app;
GRANT DELETE ON resumes TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
