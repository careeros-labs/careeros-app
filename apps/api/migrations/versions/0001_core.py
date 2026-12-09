"""Core tenancy: workspaces, users, memberships, with row-level security on every table."""

from alembic import op

revision = "0001"
down_revision = None

# The two request-scoped settings, read once per query (initplan), empty -> NULL -> zero rows.
SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE FUNCTION app_user_id() RETURNS uuid LANGUAGE sql STABLE
  AS $$ SELECT NULLIF(current_setting('app.user_id', true), '')::uuid $$;
CREATE FUNCTION app_workspace_id() RETURNS uuid LANGUAGE sql STABLE
  AS $$ SELECT NULLIF(current_setting('app.workspace_id', true), '')::uuid $$;

CREATE TABLE workspaces (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  kind text NOT NULL CHECK (kind IN ('personal', 'team')),
  name text NOT NULL,
  region text NOT NULL DEFAULT 'us',
  created_at timestamptz NOT NULL DEFAULT now(),
  deleted_at timestamptz
);
CREATE TABLE users (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  email text NOT NULL,
  name text,
  role text NOT NULL DEFAULT 'student' CHECK (role IN ('student', 'support', 'admin')),
  country text CHECK (country ~ '^[A-Z]{2}$'),
  settings jsonb NOT NULL DEFAULT '{}',
  age_confirmed_18 boolean NOT NULL DEFAULT false,
  last_feed_visit_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  deleted_at timestamptz
);
CREATE TABLE memberships (
  workspace_id uuid NOT NULL REFERENCES workspaces,
  user_id uuid NOT NULL REFERENCES users,
  role text NOT NULL CHECK (role IN ('owner', 'member')),
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (workspace_id, user_id)
);
CREATE INDEX memberships_user_id_idx ON memberships (user_id);
-- "Ravi@Example.com" and "ravi@example.com" are one account.
CREATE UNIQUE INDEX users_email_key ON users (lower(email));

ALTER TABLE workspaces ENABLE ROW LEVEL SECURITY;
ALTER TABLE workspaces FORCE ROW LEVEL SECURITY;
ALTER TABLE users ENABLE ROW LEVEL SECURITY;
ALTER TABLE users FORCE ROW LEVEL SECURITY;
ALTER TABLE memberships ENABLE ROW LEVEL SECURITY;
ALTER TABLE memberships FORCE ROW LEVEL SECURITY;

-- A user sees their own row; their memberships; the workspaces they belong to or are working in.
CREATE POLICY users_self ON users
  USING (id = (SELECT app_user_id())) WITH CHECK (id = (SELECT app_user_id()));
CREATE POLICY memberships_scope ON memberships
  USING (user_id = (SELECT app_user_id()) OR workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()));
CREATE POLICY workspaces_scope ON workspaces
  USING (
    id = (SELECT app_workspace_id())
    OR EXISTS (SELECT 1 FROM memberships m
               WHERE m.workspace_id = workspaces.id AND m.user_id = (SELECT app_user_id()))
  )
  WITH CHECK (id = (SELECT app_workspace_id()));

-- Least privilege: the app reads; it may change only harmless profile columns. Role, email and
-- memberships change only through owner-run functions (sign-in, invites), never by a direct UPDATE.
GRANT SELECT ON workspaces, users, memberships TO careeros_app;
GRANT UPDATE (name, country, settings, last_feed_visit_at) ON users TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
