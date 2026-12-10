"""MCP tokens may also carry actions:propose: the assistant may ask for a change that waits for
the person's OK (a pending action, 0167); it still cannot change anything itself.

mcp_token_create (0164) is replaced with the same body plus that one scope in its allowed list;
actions:propose alone is refused (the assistant needs a read scope to find what to ask about).
mcp_token_grant tells the propose tools which of the person's own tokens is calling, so each
request names the token that asked. Both are owned by careeros_auth with a pinned search_path and
EXECUTE for careeros_app only, as in 0164. Only careeros_auth may replace its own functions, so
they are made as careeros_auth (as in 0031).

No table changes and no data changes.
"""

from alembic import op

revision = "0172"
down_revision = "0167"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

GRANT CREATE ON SCHEMA public TO careeros_auth;
SET LOCAL ROLE careeros_auth;

CREATE OR REPLACE FUNCTION mcp_token_create(p_hash bytea, p_scopes text[], p_ttl interval)
RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
  v_grant uuid;
BEGIN
  IF app_user_id() IS NULL OR app_workspace_id() IS NULL THEN
    RAISE EXCEPTION 'mcp_token_create needs a signed-in person';
  END IF;
  IF cardinality(p_scopes) = 0 OR NOT p_scopes <@
     ARRAY['jobs:read', 'applications:read', 'interviews:read', 'today:read',
           'actions:propose'] THEN
    RAISE EXCEPTION 'mcp_token_create: read scopes and actions:propose only';
  END IF;
  IF 'actions:propose' = ANY(p_scopes) AND NOT (p_scopes &&
     ARRAY['jobs:read', 'applications:read', 'interviews:read', 'today:read']) THEN
    RAISE EXCEPTION 'mcp_token_create: actions:propose needs a read scope';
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

-- The grant of the signed-in person's own live MCP token with this hash; NULL otherwise.
CREATE FUNCTION mcp_token_grant(p_hash bytea)
RETURNS uuid
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT g.id FROM oauth_tokens t JOIN oauth_grants g ON g.id = t.grant_id
   WHERE t.token_hash = p_hash AND t.kind = 'access' AND t.expires_at > now()
     AND g.revoked_at IS NULL AND g.client_id = 'careeros-mcp'
     AND g.user_id = app_user_id() AND g.workspace_id = app_workspace_id()
$$;

REVOKE ALL ON FUNCTION mcp_token_create(bytea, text[], interval), mcp_token_grant(bytea)
  FROM PUBLIC;
GRANT EXECUTE ON FUNCTION mcp_token_create(bytea, text[], interval), mcp_token_grant(bytea)
  TO careeros_app;
ALTER FUNCTION mcp_token_create(bytea, text[], interval) OWNER TO careeros_auth;
ALTER FUNCTION mcp_token_grant(bytea) OWNER TO careeros_auth;

SET LOCAL ROLE careeros_owner;
REVOKE CREATE ON SCHEMA public FROM careeros_auth;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
