"""Rate counters: how many calls one key made in the current fixed window.

Shared by every API process, so a limit holds however many processes run. A key is an HMAC of the
limit's name and the IP address, person or client it counts (made by the app), so the table never
holds a plain IP address or email.

Only rate_hit() touches the table. It runs as careeros_limits, a role nobody can log in as; the
app may call it but may not read, change or empty the counters. Counting stops at the limit, so
the stored count is never above it. Ended windows are deleted a few at a time by later calls.
"""

from alembic import op

revision = "0014"
down_revision = "0013"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE rate_counters (
  key bytea NOT NULL CHECK (length(key) = 32),
  window_start timestamptz NOT NULL,
  ends_at timestamptz NOT NULL,
  hits int NOT NULL CHECK (hits > 0),
  PRIMARY KEY (key, window_start)
);
CREATE INDEX rate_counters_ends_idx ON rate_counters (ends_at);

ALTER TABLE rate_counters ENABLE ROW LEVEL SECURITY;
ALTER TABLE rate_counters FORCE ROW LEVEL SECURITY;
CREATE POLICY rate_counters_limits ON rate_counters TO careeros_limits
  USING (true) WITH CHECK (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON rate_counters TO careeros_limits;

-- Counts one call for p_key in the current window of p_window seconds (windows start on whole
-- multiples of p_window). allowed = false once p_max calls were counted; retry_after = seconds
-- until the window ends.
CREATE FUNCTION rate_hit(p_key bytea, p_max int, p_window int,
                         OUT allowed boolean, OUT retry_after int)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
  w timestamptz;
  e timestamptz;
BEGIN
  IF p_max < 1 OR p_window NOT BETWEEN 1 AND 86400 THEN
    RAISE EXCEPTION 'rate_hit: limit or window out of range' USING ERRCODE = '22023';
  END IF;
  w := date_bin(make_interval(secs => p_window), now(), timestamptz '2000-01-01 00:00:00+00');
  e := w + make_interval(secs => p_window);
  INSERT INTO rate_counters AS c (key, window_start, ends_at, hits) VALUES (p_key, w, e, 1)
  ON CONFLICT (key, window_start) DO UPDATE SET hits = c.hits + 1 WHERE c.hits < p_max
  RETURNING true INTO allowed;
  allowed := coalesce(allowed, false);
  retry_after := greatest(1, ceil(extract(epoch FROM e - now())))::int;
  -- SKIP LOCKED: cleaning never makes a call wait for another one.
  DELETE FROM rate_counters
   WHERE (key, window_start) IN (SELECT r.key, r.window_start FROM rate_counters r
                                  WHERE r.ends_at < now() LIMIT 20 FOR UPDATE SKIP LOCKED);
END $$;

REVOKE ALL ON FUNCTION rate_hit(bytea, int, int) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION rate_hit(bytea, int, int) TO careeros_app;
-- Postgres requires the new owner to hold CREATE on the schema; it keeps it only for the hand-over.
GRANT CREATE ON SCHEMA public TO careeros_limits;
ALTER FUNCTION rate_hit(bytea, int, int) OWNER TO careeros_limits;
REVOKE CREATE ON SCHEMA public FROM careeros_limits;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
