"""Pending actions: a change an assistant proposed that waits for the person's OK (book
product/requirements.md CO-AI-06; architecture/data.md `pending_actions`).

Only safe tracker kinds for now: save a job, move an application to a stage, set a follow-up
reminder. target_id has no foreign key on purpose: it is a job or an application by kind, and
approving checks again that the person can still see it. The row is the person's own (two
policies, as 0118), and no unique key spans people, so a teammate's hidden row can never block
the owner. The app may only read, add and decide; rows go with the account.

action_events may now also say a pending action was approved or rejected. Its old rule was
narrower, so every kept row meets the new one. As in 0142, VALIDATE runs in this transaction while
the DROP's lock is held, so writes to action_events wait for one scan: fine at today's size (a few
thousand rows per person); once it holds millions, validate in a migration of its own.
"""

from alembic import op

revision = "0167"
down_revision = "0163"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE pending_actions (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  kind text NOT NULL CHECK (kind IN ('save_job', 'move_stage', 'snooze_follow_up')),
  target_id uuid NOT NULL,
  payload jsonb NOT NULL DEFAULT '{}' CHECK (octet_length(payload::text) <= 1000),
  proposed_by text NOT NULL
    CHECK (proposed_by ~ '^(system|assistant|(assistant|mcp|agent):[A-Za-z0-9_.-]{1,64})$'),
  reason text CHECK (length(reason) <= 500),
  status text NOT NULL DEFAULT 'pending'
    CHECK (status IN ('pending', 'confirmed', 'rejected', 'expired', 'undone')),
  decided_key uuid,
  created_at timestamptz NOT NULL DEFAULT now(),
  decided_at timestamptz,
  expires_at timestamptz NOT NULL DEFAULT now() + interval '24 hours',
  CHECK ((status = 'pending') = (decided_at IS NULL)),
  CHECK (expires_at > created_at),
  -- Accepting is an offer decision; no assistant may propose it (book CO-AI-07).
  CHECK (NOT (kind = 'move_stage' AND payload->>'stage' = 'accepted'))
);
CREATE INDEX pending_actions_waiting ON pending_actions (workspace_id, user_id, created_at DESC)
  WHERE status = 'pending';
-- One approval per Idempotency-Key, per person (a teammate's key never blocks yours).
CREATE UNIQUE INDEX pending_actions_decided_key ON pending_actions
  (workspace_id, user_id, decided_key) WHERE decided_key IS NOT NULL;

ALTER TABLE pending_actions ENABLE ROW LEVEL SECURITY;
ALTER TABLE pending_actions FORCE ROW LEVEL SECURITY;
CREATE POLICY pending_actions_own ON pending_actions
  USING (workspace_id = (SELECT app_workspace_id()) AND user_id = (SELECT app_user_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()) AND user_id = (SELECT app_user_id()));
CREATE POLICY person_only ON pending_actions AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));

GRANT SELECT, INSERT ON pending_actions TO careeros_app;
GRANT UPDATE (status, decided_at, decided_key) ON pending_actions TO careeros_app;

-- squawk-ignore ban-drop-constraint
ALTER TABLE action_events DROP CONSTRAINT action_events_type_check;
ALTER TABLE action_events ADD CONSTRAINT action_events_type_check CHECK (
  type IN ('job.impression', 'job.open', 'job.save', 'job.pass', 'app.applied', 'app.reply',
           'interview.scheduled', 'pending.confirmed', 'pending.rejected')
) NOT VALID;
-- squawk-ignore constraint-missing-not-valid
ALTER TABLE action_events VALIDATE CONSTRAINT action_events_type_check;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
