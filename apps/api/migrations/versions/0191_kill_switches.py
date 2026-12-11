"""CO-AUTO-16: kill switches (global, per ATS, per person) and the submit attempts they are judged
by. A switch only ever stops submitting. Global and ATS rows (user_id null) are team data every
request may read; a person's own row stays under row-level security. Two new tables: no data is
changed. The activity log gets one more type for an automatic trip.
"""

from alembic import op

revision = "0191"
down_revision = "0190"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE kill_switches (
  scope text NOT NULL CHECK (scope IN ('global', 'ats', 'user')),
  key text NOT NULL CHECK (key ~ '^[a-z0-9_-]{1,60}$'),
  user_id uuid REFERENCES users ON DELETE CASCADE,
  paused boolean NOT NULL,
  reason text NOT NULL CHECK (char_length(reason) <= 300),
  tripped_at timestamptz NOT NULL DEFAULT now(),
  automatic boolean NOT NULL,
  PRIMARY KEY (scope, key),
  CHECK ((scope = 'user') = (user_id IS NOT NULL))
);
CREATE INDEX kill_switches_user_idx ON kill_switches (user_id) WHERE user_id IS NOT NULL;
ALTER TABLE kill_switches ENABLE ROW LEVEL SECURITY;
ALTER TABLE kill_switches FORCE ROW LEVEL SECURITY;
CREATE POLICY team_or_mine ON kill_switches
  USING (user_id IS NULL OR user_id = (SELECT app_user_id()))
  WITH CHECK (user_id IS NULL OR user_id = (SELECT app_user_id()));
GRANT SELECT, INSERT, UPDATE ON kill_switches TO careeros_app;

-- One row per automatic submit try: which ATS and what came back. Not about a person.
CREATE TABLE submit_attempts (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  ats text NOT NULL CHECK (ats ~ '^[a-z0-9_-]{1,60}$'),
  outcome text NOT NULL CHECK (outcome IN ('sent', 'captcha', 'http_403', 'http_429')),
  at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX submit_attempts_ats_at_idx ON submit_attempts (ats, at DESC);
ALTER TABLE submit_attempts ENABLE ROW LEVEL SECURITY;
ALTER TABLE submit_attempts FORCE ROW LEVEL SECURITY;
CREATE POLICY app_all ON submit_attempts TO careeros_app USING (true) WITH CHECK (true);
GRANT SELECT, INSERT ON submit_attempts TO careeros_app;

-- squawk-ignore ban-drop-constraint
ALTER TABLE action_events DROP CONSTRAINT action_events_type_check;
ALTER TABLE action_events ADD CONSTRAINT action_events_type_check
  CHECK (type IN ('job.impression', 'job.open', 'job.save', 'job.pass', 'app.applied',
                  'app.reply', 'interview.scheduled', 'autopilot.undo_skip',
                  'autopilot.kill_switch_trip')) NOT VALID;
-- squawk-ignore constraint-missing-not-valid
ALTER TABLE action_events VALIDATE CONSTRAINT action_events_type_check;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
