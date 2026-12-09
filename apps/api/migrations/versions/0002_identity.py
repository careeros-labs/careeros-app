"""Sign-in identities, sessions and magic-link tokens.

Looking up a session, signing in and using a magic link all happen before we know who the user is.
They go through SECURITY DEFINER functions, so the app role never needs a policy that shows other
users' rows. Everything after sign-in uses normal row-level security.
"""

from alembic import op

revision = "0002"
down_revision = "0001"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE auth_identities (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  user_id uuid NOT NULL REFERENCES users,
  provider text NOT NULL CHECK (provider IN ('google', 'email', 'microsoft', 'passkey')),
  subject text NOT NULL,
  email_at_link text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  last_used_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (provider, subject)
);
CREATE INDEX auth_identities_user_id_idx ON auth_identities (user_id);

CREATE TABLE sessions (
  id bytea PRIMARY KEY,                       -- sha256 of the random cookie value, never the value
  user_id uuid NOT NULL REFERENCES users,
  workspace_id uuid NOT NULL REFERENCES workspaces,
  created_at timestamptz NOT NULL DEFAULT now(),
  last_seen_at timestamptz NOT NULL DEFAULT now(),
  idle_expires_at timestamptz NOT NULL,
  absolute_expires_at timestamptz NOT NULL,
  reauth_at timestamptz NOT NULL DEFAULT now(),
  user_agent text,
  ip_prefix text,
  revoked_at timestamptz
);
CREATE INDEX sessions_user_id_idx ON sessions (user_id);

CREATE TABLE magic_link_tokens (
  token_hash bytea PRIMARY KEY,
  email text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  expires_at timestamptz NOT NULL,
  used_at timestamptz
);
CREATE INDEX magic_link_tokens_email_idx ON magic_link_tokens (email, created_at);

ALTER TABLE auth_identities ENABLE ROW LEVEL SECURITY;
ALTER TABLE auth_identities FORCE ROW LEVEL SECURITY;
ALTER TABLE sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE sessions FORCE ROW LEVEL SECURITY;
ALTER TABLE magic_link_tokens ENABLE ROW LEVEL SECURITY;
ALTER TABLE magic_link_tokens FORCE ROW LEVEL SECURITY;

CREATE POLICY auth_identities_self ON auth_identities
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));
CREATE POLICY sessions_self ON sessions
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));
-- Only the functions below touch tokens; the app role sees none.
CREATE POLICY magic_link_tokens_none ON magic_link_tokens USING (false) WITH CHECK (false);

-- The sign-in functions below run as careeros_auth, a role nobody can log in as. It may touch only
-- the tables sign-in needs, and FORCE RLS binds it too, so it gets its own pass-through policies.
CREATE POLICY auth_all ON users TO careeros_auth USING (true) WITH CHECK (true);
CREATE POLICY auth_all ON workspaces TO careeros_auth USING (true) WITH CHECK (true);
CREATE POLICY auth_all ON memberships TO careeros_auth USING (true) WITH CHECK (true);
CREATE POLICY auth_all ON auth_identities TO careeros_auth USING (true) WITH CHECK (true);
CREATE POLICY auth_all ON sessions TO careeros_auth USING (true) WITH CHECK (true);
CREATE POLICY auth_all ON magic_link_tokens TO careeros_auth USING (true) WITH CHECK (true);
GRANT SELECT, INSERT ON users, workspaces, memberships TO careeros_auth;
GRANT SELECT, INSERT, UPDATE ON auth_identities, sessions, magic_link_tokens TO careeros_auth;

GRANT SELECT ON auth_identities TO careeros_app;
GRANT SELECT, INSERT ON sessions TO careeros_app;
GRANT UPDATE (revoked_at, last_seen_at) ON sessions TO careeros_app;

-- Find or create the user for an outside identity; returns the user and their personal workspace.
CREATE FUNCTION identity_sign_in(p_provider text, p_subject text, p_email text)
RETURNS TABLE (user_id uuid, workspace_id uuid)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
  v_user uuid;
  v_ws uuid;
  v_email text := lower(trim(p_email));
BEGIN
  SELECT i.user_id INTO v_user FROM auth_identities i
   WHERE i.provider = p_provider AND i.subject = p_subject;
  IF v_user IS NULL THEN
    SELECT u.id INTO v_user FROM users u WHERE lower(u.email) = v_email AND u.deleted_at IS NULL;
    IF v_user IS NULL THEN
      INSERT INTO users (email) VALUES (v_email) RETURNING id INTO v_user;
    END IF;
    INSERT INTO auth_identities (user_id, provider, subject, email_at_link)
      VALUES (v_user, p_provider, p_subject, v_email);
  ELSE
    UPDATE auth_identities SET last_used_at = now()
     WHERE provider = p_provider AND subject = p_subject;
  END IF;
  SELECT m.workspace_id INTO v_ws FROM memberships m JOIN workspaces w ON w.id = m.workspace_id
   WHERE m.user_id = v_user AND w.kind = 'personal' AND w.deleted_at IS NULL
   ORDER BY m.created_at LIMIT 1;
  IF v_ws IS NULL THEN  -- e.g. invited into a team first, or the old personal space was deleted
    INSERT INTO workspaces (kind, name) VALUES ('personal', v_email) RETURNING id INTO v_ws;
    INSERT INTO memberships (workspace_id, user_id, role) VALUES (v_ws, v_user, 'owner');
  END IF;
  RETURN QUERY SELECT v_user, v_ws;
END $$;

-- A live session: not revoked, not idle too long, not past its absolute end. Slides the idle end.
CREATE FUNCTION session_resolve(p_id bytea, p_idle interval)
RETURNS TABLE (user_id uuid, workspace_id uuid, reauth_at timestamptz)
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS $$
  UPDATE sessions s
     SET last_seen_at = now(), idle_expires_at = least(now() + p_idle, s.absolute_expires_at)
   WHERE s.id = p_id AND s.revoked_at IS NULL
     AND s.idle_expires_at > now() AND s.absolute_expires_at > now()
  RETURNING s.user_id, s.workspace_id, s.reauth_at
$$;

-- Store a new magic-link token unless the address already asked p_max times in the window.
CREATE FUNCTION magic_link_issue(p_hash bytea, p_email text, p_ttl interval, p_max int,
                                 p_window interval)
RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
  IF (SELECT count(*) FROM magic_link_tokens
       WHERE email = p_email AND created_at > now() - p_window) >= p_max THEN
    RETURN false;
  END IF;
  INSERT INTO magic_link_tokens (token_hash, email, expires_at)
    VALUES (p_hash, p_email, now() + p_ttl);
  RETURN true;
END $$;

-- Use a token once; returns its email, or NULL when unknown, used or expired.
CREATE FUNCTION magic_link_consume(p_hash bytea)
RETURNS text
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS $$
  UPDATE magic_link_tokens SET used_at = now()
   WHERE token_hash = p_hash AND used_at IS NULL AND expires_at > now()
  RETURNING email
$$;

REVOKE ALL ON FUNCTION identity_sign_in(text, text, text), session_resolve(bytea, interval),
  magic_link_issue(bytea, text, interval, int, interval), magic_link_consume(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION identity_sign_in(text, text, text), session_resolve(bytea, interval),
  magic_link_issue(bytea, text, interval, int, interval), magic_link_consume(bytea) TO careeros_app;
-- Postgres requires the new owner to hold CREATE on the schema; it keeps it only for the hand-over.
GRANT CREATE ON SCHEMA public TO careeros_auth;
ALTER FUNCTION identity_sign_in(text, text, text) OWNER TO careeros_auth;
ALTER FUNCTION session_resolve(bytea, interval) OWNER TO careeros_auth;
ALTER FUNCTION magic_link_issue(bytea, text, interval, int, interval) OWNER TO careeros_auth;
ALTER FUNCTION magic_link_consume(bytea) OWNER TO careeros_auth;
REVOKE CREATE ON SCHEMA public FROM careeros_auth;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
