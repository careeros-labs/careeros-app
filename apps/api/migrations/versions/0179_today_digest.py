"""The daily digest (careeros-architecture research/notes/strategy/autopilot.md:206): once a day, at
the person's own time, one digest of what waits for a decision, its title saying the cost.

- digest_settings: on or off (off until the person turns it on), the time (08:30 by default) and
  the person's own time zone (there is no per-person time zone on main yet, so it is kept here).
- today_digests: one row per person per local day (the unique key stops a second one), with the
  counts it was made from. Shown in the app only: nothing is mailed or pushed.
- today_digests_due(): who is due now (on, their local time past the digest time, no digest for
  their local day yet), IDs only, for the scheduler's role.
"""

from alembic import op

revision = "0179"
down_revision = "0188"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE digest_settings (
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  enabled boolean NOT NULL DEFAULT false,
  digest_time time NOT NULL DEFAULT '08:30',
  time_zone text NOT NULL CHECK (char_length(time_zone) BETWEEN 1 AND 64),
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (workspace_id, user_id)
);
ALTER TABLE digest_settings ENABLE ROW LEVEL SECURITY;
ALTER TABLE digest_settings FORCE ROW LEVEL SECURITY;
CREATE POLICY digest_settings_own ON digest_settings
  USING (workspace_id = (SELECT app_workspace_id()) AND user_id = (SELECT app_user_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()) AND user_id = (SELECT app_user_id()));
CREATE POLICY person_only ON digest_settings AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));
GRANT SELECT, INSERT ON digest_settings TO careeros_app;
GRANT UPDATE (enabled, digest_time, time_zone, updated_at) ON digest_settings TO careeros_app;

CREATE TABLE today_digests (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  local_date date NOT NULL,
  title text NOT NULL CHECK (char_length(title) BETWEEN 1 AND 200),
  decisions bigint NOT NULL CHECK (decisions >= 0),
  counts jsonb NOT NULL,
  made_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (user_id, local_date)
);
ALTER TABLE today_digests ENABLE ROW LEVEL SECURITY;
ALTER TABLE today_digests FORCE ROW LEVEL SECURITY;
CREATE POLICY today_digests_own ON today_digests
  USING (workspace_id = (SELECT app_workspace_id()) AND user_id = (SELECT app_user_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()) AND user_id = (SELECT app_user_id()));
CREATE POLICY person_only ON today_digests AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));
GRANT SELECT, INSERT ON today_digests TO careeros_app;

-- The scheduler sees every person, IDs and times only.
CREATE POLICY notify_read ON digest_settings FOR SELECT TO careeros_notify USING (true);
GRANT SELECT (workspace_id, user_id, enabled, digest_time, time_zone) ON digest_settings
  TO careeros_notify;
CREATE POLICY notify_read ON today_digests FOR SELECT TO careeros_notify USING (true);
GRANT SELECT (user_id, local_date) ON today_digests TO careeros_notify;

CREATE FUNCTION today_digests_due()
RETURNS TABLE (workspace_id uuid, user_id uuid, local_date date)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  -- A zone the database does not know raises: such a row is left out first (MATERIALIZED, so no
  -- time is worked out for it), and one bad row never stops everyone else's digest.
  WITH known AS MATERIALIZED (
    SELECT s.workspace_id, s.user_id, s.digest_time, s.time_zone FROM digest_settings s
     WHERE s.enabled AND s.time_zone IN (SELECT name FROM pg_timezone_names)
  )
  SELECT k.workspace_id, k.user_id, (now() AT TIME ZONE k.time_zone)::date
    FROM known k
   WHERE (now() AT TIME ZONE k.time_zone)::time >= k.digest_time
     AND NOT EXISTS (SELECT 1 FROM today_digests d
                      WHERE d.user_id = k.user_id
                        AND d.local_date = (now() AT TIME ZONE k.time_zone)::date)
$$;
REVOKE ALL ON FUNCTION today_digests_due() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION today_digests_due() TO careeros_queue;
-- Postgres requires the new owner to hold CREATE on the schema; it keeps it only for the hand-over.
GRANT CREATE ON SCHEMA public TO careeros_notify;
ALTER FUNCTION today_digests_due() OWNER TO careeros_notify;
REVOKE CREATE ON SCHEMA public FROM careeros_notify;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
