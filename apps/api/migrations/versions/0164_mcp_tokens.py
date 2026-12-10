"""Tokens a person makes in Settings so an AI assistant can read their CareerOS over MCP.

Each token is one oauth_grants row (client careeros-mcp) with one long-lived access token and no
refresh token, so the existing token check, revoke and account-deletion revoke cover it unchanged.
The app still cannot read the OAuth tables: these SECURITY DEFINER functions, owned by
careeros_auth like the others in 0009, act only on the signed-in person's own grants in their
current workspace. Read scopes only; the list is checked here as well as in the API.

No table changes and no data changes.
"""

from alembic import op

revision = "0164"
down_revision = "0163"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE FUNCTION mcp_token_create(p_hash bytea, p_scopes text[], p_ttl interval)
RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
  v_grant uuid;
BEGIN
  IF app_user_id() IS NULL OR app_workspace_id() IS NULL THEN
    RAISE EXCEPTION 'mcp_token_create needs a signed-in person';
  END IF;
  IF cardinality(p_scopes) = 0 OR NOT p_scopes <@
     ARRAY['jobs:read', 'applications:read', 'interviews:read', 'today:read'] THEN
    RAISE EXCEPTION 'mcp_token_create: read scopes only';
  END IF;
  IF p_ttl IS NULL OR p_ttl NOT BETWEEN interval '1 minute' AND interval '30 days' THEN
    RAISE EXCEPTION 'mcp_token_create: lifetime out of range';
  END IF;
  INSERT INTO oauth_grants (workspace_id, user_id, client_id, scopes)
    VALUES (app_workspace_id(), app_user_id(), 'careeros-mcp', p_scopes)
    RETURNING id INTO v_grant;
  INSERT INTO oauth_tokens (token_hash, grant_id, kind, expires_at)
    VALUES (p_hash, v_grant, 'access', now() + p_ttl);
  RETURN v_grant;
END $$;

-- Like oauth_token_resolve_jkt (0015), plus the client the token was given to, so each place
-- accepts only its own client's tokens.
CREATE FUNCTION oauth_token_resolve_client(p_hash bytea)
RETURNS TABLE (user_id uuid, workspace_id uuid, scopes text[], jkt text, client_id text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT g.user_id, g.workspace_id, g.scopes, g.jkt, g.client_id FROM oauth_tokens t
    JOIN oauth_grants g ON g.id = t.grant_id
   WHERE t.token_hash = p_hash AND t.kind = 'access' AND t.expires_at > now()
     AND g.revoked_at IS NULL
$$;

-- The person's live MCP tokens in this workspace (never the token or its hash).
CREATE FUNCTION mcp_tokens_list()
RETURNS TABLE (id uuid, scopes text[], created_at timestamptz, expires_at timestamptz)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT g.id, g.scopes, g.created_at, t.expires_at FROM oauth_grants g
    JOIN oauth_tokens t ON t.grant_id = g.id AND t.kind = 'access'
   WHERE g.user_id = app_user_id() AND g.workspace_id = app_workspace_id()
     AND g.client_id = 'careeros-mcp' AND g.revoked_at IS NULL AND t.expires_at > now()
   ORDER BY g.created_at, g.id
$$;

-- False when the grant is not the person's own live MCP token.
CREATE FUNCTION mcp_token_revoke(p_grant uuid)
RETURNS boolean
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS $$
  WITH ended AS (
    UPDATE oauth_grants SET revoked_at = now()
     WHERE id = p_grant AND user_id = app_user_id() AND workspace_id = app_workspace_id()
       AND client_id = 'careeros-mcp' AND revoked_at IS NULL
    RETURNING 1)
  SELECT EXISTS (SELECT 1 FROM ended)
$$;

REVOKE ALL ON FUNCTION mcp_token_create(bytea, text[], interval), mcp_tokens_list(),
  mcp_token_revoke(uuid), oauth_token_resolve_client(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION mcp_token_create(bytea, text[], interval), mcp_tokens_list(),
  mcp_token_revoke(uuid), oauth_token_resolve_client(bytea) TO careeros_app;
-- Postgres requires the new owner to hold CREATE on the schema; it keeps it only for the hand-over.
GRANT CREATE ON SCHEMA public TO careeros_auth;
ALTER FUNCTION mcp_token_create(bytea, text[], interval) OWNER TO careeros_auth;
ALTER FUNCTION mcp_tokens_list() OWNER TO careeros_auth;
ALTER FUNCTION mcp_token_revoke(uuid) OWNER TO careeros_auth;
ALTER FUNCTION oauth_token_resolve_client(bytea) OWNER TO careeros_auth;
REVOKE CREATE ON SCHEMA public FROM careeros_auth;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
