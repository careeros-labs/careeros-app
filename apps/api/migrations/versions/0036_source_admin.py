"""Team tools for job boards: add, pause, resume, change how often, check now; and system health.

Boards are shared data that only careeros_ingest may change. A person with users.role = 'admin'
changes them through the functions below, which run as careeros_admin, a role nobody can log in
as. Each function first asks admin_only(), so the app role alone can never change a board.

The worker and the scheduler write a heartbeat row; boards.last_checked_at is the last read, good
or bad. The app reads both only through admin_system_health().

Relinked for the d2 wave: down_revision 0037 (was 0023).
"""

from alembic import op

revision = "0036"
down_revision = "0037"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

ALTER TABLE boards ADD COLUMN last_checked_at timestamptz;

CREATE TABLE worker_heartbeats (
  name text PRIMARY KEY CHECK (name IN ('worker', 'scheduler')),
  seen_at timestamptz NOT NULL
);
ALTER TABLE worker_heartbeats ENABLE ROW LEVEL SECURITY;
ALTER TABLE worker_heartbeats FORCE ROW LEVEL SECURITY;
CREATE POLICY queue_all ON worker_heartbeats TO careeros_queue USING (true) WITH CHECK (true);
GRANT SELECT, INSERT, UPDATE ON worker_heartbeats TO careeros_queue;

-- What careeros_admin may touch. The users_self policy already limits users to the caller's row.
GRANT SELECT (id, role, deleted_at) ON users TO careeros_admin;
GRANT SELECT, INSERT, UPDATE ON boards TO careeros_admin;
GRANT SELECT, INSERT ON companies TO careeros_admin;
GRANT SELECT (id, board_id, status, owner_workspace_id), UPDATE (status) ON jobs TO careeros_admin;
-- Only what the health card counts: never a task's payload, key or owner.
GRANT SELECT (state, due_at) ON tasks TO careeros_admin;
GRANT SELECT ON worker_heartbeats TO careeros_admin;
CREATE POLICY admin_all ON boards TO careeros_admin USING (true) WITH CHECK (true);
CREATE POLICY admin_all ON companies TO careeros_admin USING (true) WITH CHECK (true);
CREATE POLICY admin_public ON jobs TO careeros_admin
  USING (owner_workspace_id IS NULL) WITH CHECK (owner_workspace_id IS NULL);
CREATE POLICY admin_read ON tasks FOR SELECT TO careeros_admin USING (true);
CREATE POLICY admin_read ON worker_heartbeats FOR SELECT TO careeros_admin USING (true);

-- Raises insufficient_privilege unless the signed-in person (app.user_id) is an admin.
CREATE FUNCTION admin_only() RETURNS void LANGUAGE plpgsql STABLE
SET search_path = public, pg_temp AS $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM users WHERE id = (SELECT app_user_id())
                 AND role = 'admin' AND deleted_at IS NULL) THEN
    RAISE EXCEPTION 'admin only' USING ERRCODE = '42501';
  END IF;
END $$;
REVOKE ALL ON FUNCTION admin_only() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION admin_only() TO careeros_app, careeros_admin;

-- A board we already have is returned as it is (created = false), never woken up.
CREATE FUNCTION admin_board_add(p_company text, p_reader text, p_url text, p_host text,
                                p_tier text, OUT board_id uuid, OUT created boolean)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
  v_company uuid;
BEGIN
  PERFORM admin_only();
  INSERT INTO companies (name) VALUES (p_company) ON CONFLICT (lower(name)) DO NOTHING;
  SELECT id INTO v_company FROM companies WHERE lower(name) = lower(p_company);
  INSERT INTO boards (company_id, reader, url, host, tier)
  VALUES (v_company, p_reader, p_url, p_host, p_tier)
  ON CONFLICT (reader, url) DO NOTHING RETURNING id INTO board_id;
  created := board_id IS NOT NULL;
  IF NOT created THEN
    SELECT b.id INTO board_id FROM boards b WHERE b.reader = p_reader AND b.url = p_url;
  END IF;
END $$;

-- p_status / p_tier null = keep. Resuming wakes the board now; a site's own "wait" (429, 503)
-- still holds. Pausing takes its jobs out of search, like a pause after repeated failures.
-- p_every is the new tier's read interval: the next read comes no later than now + p_every.
CREATE FUNCTION admin_board_set(p_board uuid, p_status text, p_tier text, p_every interval)
RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
  PERFORM admin_only();
  UPDATE boards SET
    fail_count = CASE WHEN p_status = 'active' AND status = 'paused' THEN 0 ELSE fail_count END,
    backoff_until = CASE WHEN p_status = 'active' AND status = 'paused'
                          AND last_error IS DISTINCT FROM 'http_429'
                          AND last_error IS DISTINCT FROM 'http_503'
                         THEN NULL ELSE backoff_until END,
    next_read_at = CASE WHEN p_status = 'active' AND status = 'paused' THEN now()
                        WHEN p_tier IS NOT NULL THEN least(next_read_at, now() + p_every)
                        ELSE next_read_at END,
    tier = coalesce(p_tier, tier),
    status = coalesce(p_status, status)
  WHERE id = p_board;
  IF NOT FOUND THEN
    RETURN false;
  END IF;
  IF p_status = 'paused' THEN
    UPDATE jobs SET status = 'expired'
     WHERE board_id = p_board AND status = 'active' AND owner_workspace_id IS NULL;
  END IF;
  RETURN true;
END $$;

-- One read soon (the scheduler queues it within seconds). outcome: 'queued', 'missing', 'paused'
-- or 'site_wait' (the site asked us to wait until wait_until; we obey it).
CREATE FUNCTION admin_board_check(p_board uuid, OUT outcome text, OUT wait_until timestamptz)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
  b boards%ROWTYPE;
BEGIN
  PERFORM admin_only();
  SELECT * INTO b FROM boards WHERE id = p_board FOR UPDATE;
  IF NOT FOUND THEN
    outcome := 'missing';
  ELSIF b.status = 'paused' THEN
    outcome := 'paused';
  ELSIF b.last_error IN ('http_429', 'http_503') AND b.backoff_until > now() THEN
    outcome := 'site_wait';
    wait_until := b.backoff_until;
  ELSE
    UPDATE boards SET backoff_until = NULL, next_read_at = now() WHERE id = p_board;
    outcome := 'queued';
  END IF;
END $$;

-- waiting = due and not yet picked up; failed = gave up after their last try.
CREATE FUNCTION admin_system_health(OUT worker_seen_at timestamptz,
                                    OUT scheduler_seen_at timestamptz, OUT waiting bigint,
                                    OUT failed bigint, OUT oldest_waiting_at timestamptz)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
  PERFORM admin_only();
  SELECT h.seen_at INTO worker_seen_at FROM worker_heartbeats h WHERE h.name = 'worker';
  SELECT h.seen_at INTO scheduler_seen_at FROM worker_heartbeats h WHERE h.name = 'scheduler';
  SELECT count(*) FILTER (WHERE t.state = 'ready' AND t.due_at <= now()),
         count(*) FILTER (WHERE t.state = 'dead'),
         min(t.due_at) FILTER (WHERE t.state = 'ready' AND t.due_at <= now())
    INTO waiting, failed, oldest_waiting_at FROM tasks t;
END $$;

REVOKE ALL ON FUNCTION admin_board_add(text, text, text, text, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION admin_board_set(uuid, text, text, interval) FROM PUBLIC;
REVOKE ALL ON FUNCTION admin_board_check(uuid) FROM PUBLIC;
REVOKE ALL ON FUNCTION admin_system_health() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION admin_board_add(text, text, text, text, text) TO careeros_app;
GRANT EXECUTE ON FUNCTION admin_board_set(uuid, text, text, interval) TO careeros_app;
GRANT EXECUTE ON FUNCTION admin_board_check(uuid) TO careeros_app;
GRANT EXECUTE ON FUNCTION admin_system_health() TO careeros_app;
-- Postgres requires the new owner to hold CREATE on the schema; it keeps it only for the hand-over.
GRANT CREATE ON SCHEMA public TO careeros_admin;
ALTER FUNCTION admin_board_add(text, text, text, text, text) OWNER TO careeros_admin;
ALTER FUNCTION admin_board_set(uuid, text, text, interval) OWNER TO careeros_admin;
ALTER FUNCTION admin_board_check(uuid) OWNER TO careeros_admin;
ALTER FUNCTION admin_system_health() OWNER TO careeros_admin;
REVOKE CREATE ON SCHEMA public FROM careeros_admin;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
