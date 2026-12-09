"""The legal log: who did what, when and from where, with no content.

One row per action (sign-in, sign-out, consent, extension grant, export, unsubscribe): IDs, an
action name, a result, the request id and the caller's address sealed with the legal log's own
key (never a user's key, so shredding a person leaves the record readable). The columns take only
IDs and short names, so no email, name, token or text can be written into them.

It lives in its own schema, `legal`, with no foreign keys: deleting an account leaves its rows,
which are kept 365 days and then removed by legal.legal_log_sweep(). The app may only INSERT and
cannot set the time. Reading is only through legal.legal_log_export(), which the owner role may
run (the founders' export command) and which writes its own admin.read row first. Both functions
run as careeros_legal, a role nobody can log in as.

oauth_revoke_grant() revokes like oauth_revoke() and also says which grant it ended and whose it
was, for the revoke row.
"""

from alembic import op

revision = "0022"
down_revision = "0021"

SQL = r"""
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE SCHEMA legal;
CREATE TABLE legal.legal_log (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  at timestamptz NOT NULL DEFAULT now(),
  actor_kind text NOT NULL CHECK (actor_kind IN ('user', 'system', 'agent', 'support', 'staff')),
  actor_id uuid,
  workspace_id uuid,
  action text NOT NULL CHECK (action ~ '^[a-z_]{1,30}\.[a-z_]{1,30}$'),
  object_type text CHECK (object_type ~ '^[a-z_]{1,40}$'),
  object_id uuid,
  result text NOT NULL CHECK (result IN ('ok', 'denied', 'error')),
  -- 12-byte nonce + an address of at most 45 characters + 16-byte tag.
  ip_enc bytea CHECK (length(ip_enc) BETWEEN 29 AND 73),
  request_id text CHECK (request_id ~ '^req_[0-9a-f]{32}$')
);
CREATE INDEX legal_log_at_idx ON legal.legal_log (at);

ALTER TABLE legal.legal_log ENABLE ROW LEVEL SECURITY;
ALTER TABLE legal.legal_log FORCE ROW LEVEL SECURITY;
CREATE POLICY legal_log_write ON legal.legal_log FOR INSERT TO careeros_app WITH CHECK (true);
CREATE POLICY legal_log_keeper ON legal.legal_log TO careeros_legal USING (true) WITH CHECK (true);

GRANT USAGE ON SCHEMA legal TO careeros_app, careeros_queue, careeros_legal;
-- Every column but `at`: the time is always the database's own.
GRANT INSERT (id, actor_kind, actor_id, workspace_id, action, object_type, object_id, result,
              ip_enc, request_id) ON legal.legal_log TO careeros_app;
GRANT SELECT, INSERT, DELETE ON legal.legal_log TO careeros_legal;

-- Removes up to 1000 rows older than 365 days; returns how many. A fixed age, so a caller can
-- never remove a newer row.
CREATE FUNCTION legal.legal_log_sweep()
RETURNS int
LANGUAGE sql SECURITY DEFINER SET search_path = legal, pg_temp AS $$
  WITH gone AS (
    DELETE FROM legal.legal_log
     WHERE id IN (SELECT id FROM legal.legal_log WHERE at < now() - interval '365 days'
                   LIMIT 1000)
    RETURNING 1
  )
  SELECT count(*)::int FROM gone
$$;

-- The rows of [p_since, p_until), oldest first, after writing that this read happened.
CREATE FUNCTION legal.legal_log_export(p_since timestamptz, p_until timestamptz)
RETURNS SETOF legal.legal_log
LANGUAGE sql SECURITY DEFINER SET search_path = legal, pg_temp AS $$
  INSERT INTO legal.legal_log (actor_kind, action, object_type, result)
    VALUES ('staff', 'admin.read', 'legal_log', 'ok');
  SELECT * FROM legal.legal_log WHERE at >= p_since AND at < p_until ORDER BY at, id;
$$;

REVOKE ALL ON FUNCTION legal.legal_log_sweep(), legal.legal_log_export(timestamptz, timestamptz)
  FROM PUBLIC;
GRANT EXECUTE ON FUNCTION legal.legal_log_sweep() TO careeros_queue;
-- Postgres requires the new owner to hold CREATE on the schema; it keeps it only for the hand-over.
GRANT CREATE ON SCHEMA legal TO careeros_legal;
ALTER FUNCTION legal.legal_log_sweep() OWNER TO careeros_legal;
ALTER FUNCTION legal.legal_log_export(timestamptz, timestamptz) OWNER TO careeros_legal;
REVOKE CREATE ON SCHEMA legal FROM careeros_legal;
-- Granted by the new owner: a grant the old owner made to itself would pass to the new owner.
SET LOCAL ROLE careeros_legal;
GRANT EXECUTE ON FUNCTION legal.legal_log_export(timestamptz, timestamptz) TO careeros_owner;
SET LOCAL ROLE careeros_owner;

-- Like oauth_revoke(), and says which grant it ended and whose it was. Expand only: the old
-- function stays for code still running during a deploy.
CREATE FUNCTION oauth_revoke_grant(p_hash bytea)
RETURNS TABLE (grant_id uuid, user_id uuid, workspace_id uuid)
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS $$
  UPDATE oauth_grants g SET revoked_at = now() FROM oauth_tokens t
   WHERE t.token_hash = p_hash AND g.id = t.grant_id AND g.revoked_at IS NULL
  RETURNING g.id, g.user_id, g.workspace_id
$$;
REVOKE ALL ON FUNCTION oauth_revoke_grant(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION oauth_revoke_grant(bytea) TO careeros_app;
GRANT CREATE ON SCHEMA public TO careeros_auth;
ALTER FUNCTION oauth_revoke_grant(bytea) OWNER TO careeros_auth;
REVOKE CREATE ON SCHEMA public FROM careeros_auth;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
