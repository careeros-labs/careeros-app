"""Application timeline and follow-ups.

`application_events` was a log of stage changes only. It now holds every kind of timeline row:
a stage change, a note, a follow-up sent, a reply received, a follow-up snoozed, an interview round
added. Rows from before are stage changes (the default). The app may still only read and add rows,
never change or delete them, so the log stays append-only. A note is the user's own words, so it
is stored only sealed (`note_enc`, the data key of the application's owner). `data` holds small,
non-private facts such as the snooze date or the round. `idempotency_key` makes a repeated
request (same Idempotency-Key header) add one row, not two.

The two CHECK constraints are added NOT VALID and validated in this same transaction. That is safe
here: ADD COLUMN above already holds the ACCESS EXCLUSIVE lock on application_events until commit,
so VALIDATE adds no new lock, only one read of a small table (a few rows per application).

`follow_up_settings` keeps each person's two waits: days of silence before a follow-up is due
(default 7) and before CareerOS suggests "maybe ghosted" (default 21). No row = the defaults.

Numbers 0018-0020 belong to other branches: renumber at merge if needed.
"""

from alembic import op

revision = "0021"
down_revision = "0020"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

ALTER TABLE application_events
  ADD COLUMN type text NOT NULL DEFAULT 'stage_changed',
  ADD COLUMN note_enc bytea,
  ADD COLUMN data jsonb,
  ADD COLUMN idempotency_key uuid;
-- Only stage changes carry a stage now; every reader of to_stage ships in this release.
-- squawk-ignore ban-drop-not-null
ALTER TABLE application_events ALTER COLUMN to_stage DROP NOT NULL;
ALTER TABLE application_events ADD CONSTRAINT application_events_type_check
  CHECK (type IN ('stage_changed', 'note', 'follow_up_sent', 'reply_received',
                  'follow_up_snoozed', 'round_added')) NOT VALID;
ALTER TABLE application_events ADD CONSTRAINT application_events_stage_only_on_changes
  CHECK ((type = 'stage_changed') = (to_stage IS NOT NULL)) NOT VALID;
-- squawk-ignore constraint-missing-not-valid
ALTER TABLE application_events VALIDATE CONSTRAINT application_events_type_check;
-- squawk-ignore constraint-missing-not-valid
ALTER TABLE application_events VALIDATE CONSTRAINT application_events_stage_only_on_changes;
-- Built under the lock above; the table is small (see the docstring).
-- squawk-ignore require-concurrent-index-creation
CREATE UNIQUE INDEX application_events_idempotency_key ON application_events
  (workspace_id, idempotency_key) WHERE idempotency_key IS NOT NULL;

CREATE TABLE follow_up_settings (
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  follow_up_days int NOT NULL CHECK (follow_up_days BETWEEN 1 AND 60),
  ghost_days int NOT NULL CHECK (ghost_days BETWEEN 7 AND 90),
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (workspace_id, user_id)
);

ALTER TABLE follow_up_settings ENABLE ROW LEVEL SECURITY;
ALTER TABLE follow_up_settings FORCE ROW LEVEL SECURITY;
CREATE POLICY follow_up_settings_own ON follow_up_settings
  USING (workspace_id = (SELECT app_workspace_id()) AND user_id = (SELECT app_user_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()) AND user_id = (SELECT app_user_id()));

GRANT SELECT, INSERT ON follow_up_settings TO careeros_app;
GRANT UPDATE (follow_up_days, ghost_days, updated_at) ON follow_up_settings TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
