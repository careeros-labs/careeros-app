"""Interview rounds: one row per round of an application.

The time is stored as an exact instant (timestamptz); `other_tz` keeps the other side's time zone
so "10 am PT = 1 pm your time" can be shown. Who the user meets, where, the meeting link and the
notes are personal data, so they are stored only sealed together in `private_enc` (the data key
of the application's owner). The type, format, time and outcome stay readable for lists and counts.

A round goes when its application goes (ON DELETE CASCADE). The same type at the same moment on
one application is one round, so a double click never adds two.
"""

from alembic import op

revision = "0017"
down_revision = "0016"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE interview_rounds (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  application_id uuid NOT NULL REFERENCES applications ON DELETE CASCADE,
  round_type text NOT NULL CHECK (round_type IN (
    'vendor_screen', 'prime_screen', 'client_technical', 'client_coding', 'client_manager',
    'client_panel', 'hr_final', 'other')),
  format text CHECK (format IN ('phone', 'video', 'onsite')),
  starts_at timestamptz NOT NULL,
  ends_at timestamptz CHECK (ends_at > starts_at),
  other_tz text NOT NULL CHECK (length(other_tz) BETWEEN 1 AND 64),
  outcome text NOT NULL DEFAULT 'pending' CHECK (outcome IN ('pending', 'passed', 'failed')),
  private_enc bytea NOT NULL,
  version int NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (application_id, round_type, starts_at)
);
CREATE INDEX interview_rounds_when_idx ON interview_rounds (workspace_id, starts_at, id);

ALTER TABLE interview_rounds ENABLE ROW LEVEL SECURITY;
ALTER TABLE interview_rounds FORCE ROW LEVEL SECURITY;
CREATE POLICY interview_rounds_ws ON interview_rounds
  USING (workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()));

GRANT SELECT, INSERT, DELETE ON interview_rounds TO careeros_app;
GRANT UPDATE (round_type, format, starts_at, ends_at, other_tz, outcome, private_enc, version,
              updated_at) ON interview_rounds TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
