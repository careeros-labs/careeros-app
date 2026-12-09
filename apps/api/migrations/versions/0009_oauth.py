"""OAuth for the browser extension: authorization codes, grants and tokens.

Only SHA-256 hashes of codes and tokens are stored. A grant is one "connected app" sign-in; every
token hangs off it, so revoking the grant (sign out, or an old refresh token used again) ends all of
them at once. The token endpoint and bearer checks run before we know who the user is, so they go
through SECURITY DEFINER functions owned by careeros_auth, like the session sign-in in 0002.
"""

from alembic import op

revision = "0009"
down_revision = "0008"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

-- Listed later on Settings -> Connected apps (client, scopes, last used, revoke).
CREATE TABLE oauth_grants (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  client_id text NOT NULL,
  scopes text[] NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  last_used_at timestamptz NOT NULL DEFAULT now(),
  revoked_at timestamptz
);
CREATE INDEX oauth_grants_user_idx ON oauth_grants (user_id);

CREATE TABLE oauth_codes (
  code_hash bytea PRIMARY KEY,               -- sha256 of the code; the code is only in the redirect
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  client_id text NOT NULL,
  redirect_uri text NOT NULL,
  code_challenge text NOT NULL,              -- PKCE S256 challenge
  scopes text[] NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  expires_at timestamptz NOT NULL,
  used_at timestamptz,
  grant_id uuid REFERENCES oauth_grants ON DELETE CASCADE
);
CREATE INDEX oauth_codes_user_idx ON oauth_codes (user_id);

CREATE TABLE oauth_tokens (
  token_hash bytea PRIMARY KEY,              -- sha256 of the token, never the token
  grant_id uuid NOT NULL REFERENCES oauth_grants ON DELETE CASCADE,
  kind text NOT NULL CHECK (kind IN ('access', 'refresh')),
  created_at timestamptz NOT NULL DEFAULT now(),
  expires_at timestamptz NOT NULL,
  used_at timestamptz                        -- a refresh token is spent once swapped for a new one
);
CREATE INDEX oauth_tokens_grant_idx ON oauth_tokens (grant_id);

ALTER TABLE oauth_grants ENABLE ROW LEVEL SECURITY;
ALTER TABLE oauth_grants FORCE ROW LEVEL SECURITY;
ALTER TABLE oauth_codes ENABLE ROW LEVEL SECURITY;
ALTER TABLE oauth_codes FORCE ROW LEVEL SECURITY;
ALTER TABLE oauth_tokens ENABLE ROW LEVEL SECURITY;
ALTER TABLE oauth_tokens FORCE ROW LEVEL SECURITY;

-- The signed-in user creates a code on the consent page; the app can never read codes or tokens.
CREATE POLICY oauth_codes_self ON oauth_codes
  USING (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()));
GRANT INSERT ON oauth_codes TO careeros_app;

CREATE POLICY auth_all ON oauth_grants TO careeros_auth USING (true) WITH CHECK (true);
CREATE POLICY auth_all ON oauth_codes TO careeros_auth USING (true) WITH CHECK (true);
CREATE POLICY auth_all ON oauth_tokens TO careeros_auth USING (true) WITH CHECK (true);
GRANT SELECT, INSERT, UPDATE ON oauth_grants, oauth_codes, oauth_tokens TO careeros_auth;

-- Use a code once. A second use means it was probably stolen: revoke what the first use gave out
-- (RFC 6749 section 4.1.2). Returns no row when the code is unknown, used or expired.
CREATE FUNCTION oauth_code_use(p_hash bytea)
RETURNS TABLE (workspace_id uuid, user_id uuid, client_id text, redirect_uri text,
               code_challenge text, scopes text[])
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
  RETURN QUERY
    UPDATE oauth_codes c SET used_at = now()
     WHERE c.code_hash = p_hash AND c.used_at IS NULL AND c.expires_at > now()
    RETURNING c.workspace_id, c.user_id, c.client_id, c.redirect_uri, c.code_challenge, c.scopes;
  IF NOT FOUND THEN
    UPDATE oauth_grants g SET revoked_at = now() FROM oauth_codes c
     WHERE c.code_hash = p_hash AND g.id = c.grant_id AND g.revoked_at IS NULL;
  END IF;
END $$;

-- Start a grant from a code used in this same transaction (used_at = now()), with its first
-- access and refresh tokens. Returns NULL for any other code.
CREATE FUNCTION oauth_grant_start(p_code bytea, p_access bytea, p_refresh bytea,
                                  p_access_ttl interval, p_refresh_ttl interval)
RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
  v_grant uuid;
BEGIN
  INSERT INTO oauth_grants (workspace_id, user_id, client_id, scopes)
    SELECT c.workspace_id, c.user_id, c.client_id, c.scopes FROM oauth_codes c
     WHERE c.code_hash = p_code AND c.used_at = now() AND c.grant_id IS NULL
    RETURNING id INTO v_grant;
  IF v_grant IS NULL THEN
    RETURN NULL;
  END IF;
  UPDATE oauth_codes SET grant_id = v_grant WHERE code_hash = p_code;
  INSERT INTO oauth_tokens (token_hash, grant_id, kind, expires_at) VALUES
    (p_access, v_grant, 'access', now() + p_access_ttl),
    (p_refresh, v_grant, 'refresh', now() + p_refresh_ttl);
  RETURN v_grant;
END $$;

-- Swap a refresh token for a new pair. An already-swapped refresh token coming back means someone
-- copied it: the whole grant is revoked (RFC 9700 refresh token reuse detection). NULL = refused.
CREATE FUNCTION oauth_refresh(p_old bytea, p_client_id text, p_access bytea, p_refresh bytea,
                              p_access_ttl interval, p_refresh_ttl interval)
RETURNS text[]
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
  t oauth_tokens%ROWTYPE;
  g oauth_grants%ROWTYPE;
BEGIN
  SELECT * INTO t FROM oauth_tokens WHERE token_hash = p_old AND kind = 'refresh' FOR UPDATE;
  IF NOT FOUND THEN
    RETURN NULL;
  END IF;
  SELECT * INTO g FROM oauth_grants WHERE id = t.grant_id FOR UPDATE;
  IF g.revoked_at IS NOT NULL OR g.client_id <> p_client_id THEN
    RETURN NULL;
  END IF;
  IF t.used_at IS NOT NULL THEN
    UPDATE oauth_grants SET revoked_at = now() WHERE id = g.id;
    RETURN NULL;
  END IF;
  IF t.expires_at <= now() THEN
    RETURN NULL;
  END IF;
  UPDATE oauth_tokens SET used_at = now() WHERE token_hash = p_old;
  UPDATE oauth_grants SET last_used_at = now() WHERE id = g.id;
  INSERT INTO oauth_tokens (token_hash, grant_id, kind, expires_at) VALUES
    (p_access, g.id, 'access', now() + p_access_ttl),
    (p_refresh, g.id, 'refresh', now() + p_refresh_ttl);
  RETURN g.scopes;
END $$;

-- Who a live access token acts for, and what it may do.
CREATE FUNCTION oauth_token_resolve(p_hash bytea)
RETURNS TABLE (user_id uuid, workspace_id uuid, scopes text[])
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT g.user_id, g.workspace_id, g.scopes FROM oauth_tokens t
    JOIN oauth_grants g ON g.id = t.grant_id
   WHERE t.token_hash = p_hash AND t.kind = 'access' AND t.expires_at > now()
     AND g.revoked_at IS NULL
$$;

-- Revoking either token ends the whole grant (RFC 7009 allows it; sign-out wants it).
CREATE FUNCTION oauth_revoke(p_hash bytea)
RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS $$
  UPDATE oauth_grants g SET revoked_at = now() FROM oauth_tokens t
   WHERE t.token_hash = p_hash AND g.id = t.grant_id AND g.revoked_at IS NULL
$$;

REVOKE ALL ON FUNCTION oauth_code_use(bytea),
  oauth_grant_start(bytea, bytea, bytea, interval, interval),
  oauth_refresh(bytea, text, bytea, bytea, interval, interval),
  oauth_token_resolve(bytea), oauth_revoke(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION oauth_code_use(bytea),
  oauth_grant_start(bytea, bytea, bytea, interval, interval),
  oauth_refresh(bytea, text, bytea, bytea, interval, interval),
  oauth_token_resolve(bytea), oauth_revoke(bytea) TO careeros_app;
-- Postgres requires the new owner to hold CREATE on the schema; it keeps it only for the hand-over.
GRANT CREATE ON SCHEMA public TO careeros_auth;
ALTER FUNCTION oauth_code_use(bytea) OWNER TO careeros_auth;
ALTER FUNCTION oauth_grant_start(bytea, bytea, bytea, interval, interval) OWNER TO careeros_auth;
ALTER FUNCTION oauth_refresh(bytea, text, bytea, bytea, interval, interval) OWNER TO careeros_auth;
ALTER FUNCTION oauth_token_resolve(bytea) OWNER TO careeros_auth;
ALTER FUNCTION oauth_revoke(bytea) OWNER TO careeros_auth;
REVOKE CREATE ON SCHEMA public FROM careeros_auth;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
