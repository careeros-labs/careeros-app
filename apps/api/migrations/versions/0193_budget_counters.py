"""Budget counters: how much of an AI allowance one key used in the current day (H10).

Like rate_counters, but a call adds an amount (millionths of a dollar, a call, or a second), not
always 1. A key is an HMAC (made by the app), so the table holds no plain user id. Only
budget_take() touches the table; it runs as careeros_limits, a role nobody can log in as, so the
app can add to a counter but never read, lower or empty one. p_max NULL adds without refusing
(used to settle the real time of a free local-model call after the fact).
"""

from alembic import op

revision = "0193"
down_revision = "0161"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE budget_counters (
  key bytea NOT NULL CHECK (length(key) = 32),
  window_start timestamptz NOT NULL,
  ends_at timestamptz NOT NULL,
  total bigint NOT NULL CHECK (total >= 0),
  PRIMARY KEY (key, window_start)
);
CREATE INDEX budget_counters_ends_idx ON budget_counters (ends_at);

ALTER TABLE budget_counters ENABLE ROW LEVEL SECURITY;
ALTER TABLE budget_counters FORCE ROW LEVEL SECURITY;
CREATE POLICY budget_counters_limits ON budget_counters TO careeros_limits
  USING (true) WITH CHECK (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON budget_counters TO careeros_limits;

CREATE FUNCTION budget_take(p_key bytea, p_amount bigint, p_max bigint, p_window int,
                            OUT allowed boolean, OUT retry_after int)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
  w timestamptz;
  e timestamptz;
BEGIN
  IF p_amount < 0 OR p_window NOT BETWEEN 1 AND 86400 THEN
    RAISE EXCEPTION 'budget_take: amount or window out of range' USING ERRCODE = '22023';
  END IF;
  w := date_bin(make_interval(secs => p_window), now(), timestamptz '2000-01-01 00:00:00+00');
  e := w + make_interval(secs => p_window);
  IF p_max IS NOT NULL AND p_amount > p_max THEN
    allowed := false;
  ELSE
    INSERT INTO budget_counters AS c (key, window_start, ends_at, total)
    VALUES (p_key, w, e, p_amount)
    ON CONFLICT (key, window_start) DO UPDATE SET total = c.total + p_amount
      WHERE p_max IS NULL OR c.total + p_amount <= p_max
    RETURNING true INTO allowed;
    allowed := coalesce(allowed, false);
  END IF;
  retry_after := greatest(1, ceil(extract(epoch FROM e - now())))::int;
  DELETE FROM budget_counters
   WHERE (key, window_start) IN (SELECT r.key, r.window_start FROM budget_counters r
                                  WHERE r.ends_at < now() LIMIT 20 FOR UPDATE SKIP LOCKED);
END $$;
REVOKE ALL ON FUNCTION budget_take(bytea, bigint, bigint, int) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION budget_take(bytea, bigint, bigint, int) TO careeros_app;

GRANT CREATE ON SCHEMA public TO careeros_limits;
ALTER FUNCTION budget_take(bytea, bigint, bigint, int) OWNER TO careeros_limits;
REVOKE CREATE ON SCHEMA public FROM careeros_limits;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
