"""Consents: who got which data, when and under which notice. First use: signing up.

A new person confirms they are 18 or older and accepts the terms and the privacy notice. Each
answer is one row with grantee = 'careeros' and the notice version they saw. The app may only add
rows and read its own; it can never change or delete one.

users.age_confirmed_18 stays out of the app's reach: it is set only by user_confirm_age_18(), which
runs as careeros_auth, can only set the flag (never clear it) and only for the signed-in person.
"""

from alembic import op

revision = "0013"
down_revision = "0012"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE consents (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  grantee text NOT NULL CHECK (length(grantee) BETWEEN 1 AND 200),
  data_kind text NOT NULL CHECK (length(data_kind) BETWEEN 1 AND 100),
  purpose text NOT NULL CHECK (length(purpose) BETWEEN 1 AND 100),
  scope text CHECK (length(scope) <= 200),
  notice_version text CHECK (length(notice_version) BETWEEN 1 AND 100),
  language text NOT NULL DEFAULT 'en' CHECK (language ~ '^[a-z]{2}(-[A-Z]{2})?$'),
  channel text NOT NULL CHECK (channel IN ('web', 'mcp', 'email')),
  manual boolean NOT NULL DEFAULT false,
  granted_at timestamptz NOT NULL DEFAULT now(),
  revoked_at timestamptz
);
CREATE INDEX consents_user_idx ON consents (user_id, purpose, notice_version);
CREATE INDEX consents_workspace_idx ON consents (workspace_id);

ALTER TABLE consents ENABLE ROW LEVEL SECURITY;
ALTER TABLE consents FORCE ROW LEVEL SECURITY;
-- A person's own consents count in every workspace they open; nobody writes one for someone else.
CREATE POLICY consents_self ON consents
  USING (user_id = (SELECT app_user_id()))
  WITH CHECK (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()));

GRANT SELECT, INSERT ON consents TO careeros_app;

GRANT UPDATE (age_confirmed_18) ON users TO careeros_auth;

CREATE FUNCTION user_confirm_age_18()
RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS $$
  UPDATE users SET age_confirmed_18 = true WHERE id = app_user_id()
$$;

REVOKE ALL ON FUNCTION user_confirm_age_18() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION user_confirm_age_18() TO careeros_app;
-- Postgres requires the new owner to hold CREATE on the schema; it keeps it only for the hand-over.
GRANT CREATE ON SCHEMA public TO careeros_auth;
ALTER FUNCTION user_confirm_age_18() OWNER TO careeros_auth;
REVOKE CREATE ON SCHEMA public FROM careeros_auth;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
