"""DPoP: bind an extension grant to the key the extension made (RFC 9449).

oauth_grants.jkt is the key's thumbprint; NULL = a plain Bearer grant, as before. The token
functions now take the proof's thumbprint and refuse a grant whose binding differs, without
spending the refresh token or revoking anything: someone without the key must not be able to sign
the owner out. dpop_jtis remembers each proof's id (hashed) for as long as the proof could be
accepted, so one proof works once.

Expand only: the 0009 functions keep their arguments, so code from before this change keeps
working while it is replaced, but they now treat every call as "no proof": they never refresh or
resolve a bound grant. New code calls the new versions (one more argument, or a new name where only
the result changes). Only careeros_auth may replace its own functions, so that part runs as
careeros_auth.
"""

from alembic import op

revision = "0015"
down_revision = "0014"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

ALTER TABLE oauth_grants ADD COLUMN jkt text;

CREATE TABLE dpop_jtis (
  jti_hash bytea PRIMARY KEY CHECK (length(jti_hash) = 32),  -- sha256 of thumbprint + jti
  expires_at timestamptz NOT NULL
);
CREATE INDEX dpop_jtis_expires_idx ON dpop_jtis (expires_at);

ALTER TABLE dpop_jtis ENABLE ROW LEVEL SECURITY;
ALTER TABLE dpop_jtis FORCE ROW LEVEL SECURITY;
CREATE POLICY auth_all ON dpop_jtis TO careeros_auth USING (true) WITH CHECK (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON dpop_jtis TO careeros_auth;

-- careeros_auth creates the new functions itself, so it holds CREATE on the schema for this part.
GRANT CREATE ON SCHEMA public TO careeros_auth;
SET LOCAL ROLE careeros_auth;

-- As in 0009, plus p_jkt: the thumbprint the grant is bound to (NULL = Bearer).
CREATE FUNCTION oauth_grant_start(p_code bytea, p_access bytea, p_refresh bytea,
                                  p_access_ttl interval, p_refresh_ttl interval, p_jkt text)
RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
  v_grant uuid;
BEGIN
  INSERT INTO oauth_grants (workspace_id, user_id, client_id, scopes, jkt)
    SELECT c.workspace_id, c.user_id, c.client_id, c.scopes, p_jkt FROM oauth_codes c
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

-- As in 0009, plus p_jkt: the thumbprint of the proof sent with this refresh (NULL = none). A
-- binding that differs is refused before reuse detection, and changes nothing.
CREATE FUNCTION oauth_refresh(p_old bytea, p_client_id text, p_access bytea, p_refresh bytea,
                              p_access_ttl interval, p_refresh_ttl interval, p_jkt text)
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
  IF g.jkt IS DISTINCT FROM p_jkt THEN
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

-- Who a live access token acts for, what it may do, and the key it is bound to (NULL = Bearer).
CREATE FUNCTION oauth_token_resolve_jkt(p_hash bytea)
RETURNS TABLE (user_id uuid, workspace_id uuid, scopes text[], jkt text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT g.user_id, g.workspace_id, g.scopes, g.jkt FROM oauth_tokens t
    JOIN oauth_grants g ON g.id = t.grant_id
   WHERE t.token_hash = p_hash AND t.kind = 'access' AND t.expires_at > now()
     AND g.revoked_at IS NULL
$$;

-- Records one proof id. false = seen before and still inside its time: a replay. Rows past
-- expires_at may be taken again and are deleted a few at a time by later calls.
CREATE FUNCTION dpop_jti_use(p_hash bytea, p_ttl interval)
RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
  v_new boolean;
BEGIN
  IF p_ttl NOT BETWEEN interval '1 second' AND interval '1 hour' THEN
    RAISE EXCEPTION 'dpop_jti_use: ttl out of range' USING ERRCODE = '22023';
  END IF;
  INSERT INTO dpop_jtis AS j (jti_hash, expires_at) VALUES (p_hash, now() + p_ttl)
  ON CONFLICT (jti_hash) DO UPDATE SET expires_at = excluded.expires_at
   WHERE j.expires_at <= now()
  RETURNING true INTO v_new;
  -- SKIP LOCKED: cleaning never makes a call wait for another one.
  DELETE FROM dpop_jtis
   WHERE jti_hash IN (SELECT d.jti_hash FROM dpop_jtis d
                       WHERE d.expires_at < now() LIMIT 20 FOR UPDATE SKIP LOCKED);
  RETURN coalesce(v_new, false);
END $$;

-- The 0009 versions, kept for code from before this change: always "no proof".
CREATE OR REPLACE FUNCTION oauth_grant_start(p_code bytea, p_access bytea, p_refresh bytea,
                                             p_access_ttl interval, p_refresh_ttl interval)
RETURNS uuid
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT oauth_grant_start(p_code, p_access, p_refresh, p_access_ttl, p_refresh_ttl, NULL)
$$;

CREATE OR REPLACE FUNCTION oauth_refresh(p_old bytea, p_client_id text, p_access bytea,
                                         p_refresh bytea, p_access_ttl interval,
                                         p_refresh_ttl interval)
RETURNS text[]
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT oauth_refresh(p_old, p_client_id, p_access, p_refresh, p_access_ttl, p_refresh_ttl, NULL)
$$;

CREATE OR REPLACE FUNCTION oauth_token_resolve(p_hash bytea)
RETURNS TABLE (user_id uuid, workspace_id uuid, scopes text[])
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT r.user_id, r.workspace_id, r.scopes FROM oauth_token_resolve_jkt(p_hash) r
   WHERE r.jkt IS NULL
$$;

REVOKE ALL ON FUNCTION oauth_grant_start(bytea, bytea, bytea, interval, interval, text),
  oauth_refresh(bytea, text, bytea, bytea, interval, interval, text),
  oauth_token_resolve_jkt(bytea), dpop_jti_use(bytea, interval) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION oauth_grant_start(bytea, bytea, bytea, interval, interval, text),
  oauth_refresh(bytea, text, bytea, bytea, interval, interval, text),
  oauth_token_resolve_jkt(bytea), dpop_jti_use(bytea, interval) TO careeros_app;

SET LOCAL ROLE careeros_owner;
REVOKE CREATE ON SCHEMA public FROM careeros_auth;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
