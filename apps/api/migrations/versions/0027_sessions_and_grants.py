"""Signed-in devices: list and end extension sign-ins, and give each one a fixed lifetime.

The app still cannot read or change oauth_grants itself. Two new functions, owned by careeros_auth,
work only on the signed-in person's own grants (app.user_id, set per transaction). A new
oauth_refresh version takes the longest a grant may live: an older grant is refused and revoked,
whatever its refresh token says (each rotation would otherwise keep it alive for ever).

The 0009 and 0015 oauth_refresh versions stay, but the app may no longer run them: they would skip
the lifetime. Nothing in the app calls them since this change.
"""

from alembic import op

revision = "0027"
down_revision = "0019"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

-- careeros_auth creates the new functions itself, so it holds CREATE on the schema for this part.
GRANT CREATE ON SCHEMA public TO careeros_auth;
SET LOCAL ROLE careeros_auth;

-- The signed-in person's live extension sign-ins in this workspace: not revoked, younger than
-- p_max_age, and holding an access or refresh token that still works.
CREATE FUNCTION oauth_grants_list(p_max_age interval)
RETURNS TABLE (id uuid, client_id text, scopes text[], created_at timestamptz,
               last_used_at timestamptz)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT g.id, g.client_id, g.scopes, g.created_at, g.last_used_at FROM oauth_grants g
   WHERE g.user_id = app_user_id() AND g.workspace_id = app_workspace_id()
     AND g.revoked_at IS NULL AND g.created_at > now() - p_max_age
     AND EXISTS (SELECT 1 FROM oauth_tokens t
                  WHERE t.grant_id = g.id AND t.expires_at > now()
                    AND (t.kind = 'access' OR t.used_at IS NULL))
   ORDER BY g.last_used_at DESC
$$;

-- Ends one of the signed-in person's sign-ins in this workspace (p_id), or every one of the
-- person's (p_id NULL). Their tokens stop working with them. Returns how many were ended.
CREATE FUNCTION oauth_grants_revoke(p_id uuid)
RETURNS integer
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS $$
  WITH ended AS (
    UPDATE oauth_grants g SET revoked_at = now()
     WHERE g.user_id = app_user_id() AND g.revoked_at IS NULL
       AND (p_id IS NULL OR (g.id = p_id AND g.workspace_id = app_workspace_id()))
    RETURNING 1
  )
  SELECT count(*)::integer FROM ended
$$;

-- As in 0015, plus p_max_age: a grant older than that is refused and revoked.
CREATE FUNCTION oauth_refresh(p_old bytea, p_client_id text, p_access bytea, p_refresh bytea,
                              p_access_ttl interval, p_refresh_ttl interval, p_jkt text,
                              p_max_age interval)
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
  IF t.used_at IS NOT NULL OR g.created_at <= now() - p_max_age THEN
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

REVOKE ALL ON FUNCTION oauth_grants_list(interval), oauth_grants_revoke(uuid),
  oauth_refresh(bytea, text, bytea, bytea, interval, interval, text, interval) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION oauth_grants_list(interval), oauth_grants_revoke(uuid),
  oauth_refresh(bytea, text, bytea, bytea, interval, interval, text, interval) TO careeros_app;
-- The older versions do not check the lifetime, so the app may no longer run them.
REVOKE EXECUTE ON FUNCTION oauth_refresh(bytea, text, bytea, bytea, interval, interval),
  oauth_refresh(bytea, text, bytea, bytea, interval, interval, text) FROM careeros_app;

SET LOCAL ROLE careeros_owner;
REVOKE CREATE ON SCHEMA public FROM careeros_auth;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
