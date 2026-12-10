"""Undo for assistant changes (book product/requirements.md CO-UX-07).

pending_actions gains what undo needs: undo_state, the "before" facts kept when the person approves
(the application the save made, the stage before a move, the reminder row a snooze added), and
undone_key, the Idempotency-Key of the undo, so the same undo again gives the same answer (unique
per person, like decided_key). Both are
new and empty, so no kept row breaks a rule. The app may write only these two columns besides the
decision.

action_events may now also say a change was undone. As in 0167, the type rule is replaced and
validated in this transaction (fine at today's size).
"""

from alembic import op

revision = "0171"
down_revision = "0167"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

ALTER TABLE pending_actions ADD COLUMN undo_state jsonb;
ALTER TABLE pending_actions ADD COLUMN undone_key uuid;
ALTER TABLE pending_actions ADD CONSTRAINT pending_actions_undo_state_size
  CHECK (octet_length(undo_state::text) <= 1000) NOT VALID;
-- squawk-ignore constraint-missing-not-valid
ALTER TABLE pending_actions VALIDATE CONSTRAINT pending_actions_undo_state_size;
GRANT UPDATE (undo_state, undone_key) ON pending_actions TO careeros_app;
-- One undo per Idempotency-Key, per person. pending_actions is new (0167) and small, and
-- lock_timeout is 5 s, so a plain index build is safe.
-- squawk-ignore require-concurrent-index-creation
CREATE UNIQUE INDEX pending_actions_undone_key ON pending_actions
  (workspace_id, user_id, undone_key) WHERE undone_key IS NOT NULL;

-- squawk-ignore ban-drop-constraint
ALTER TABLE action_events DROP CONSTRAINT action_events_type_check;
ALTER TABLE action_events ADD CONSTRAINT action_events_type_check CHECK (
  type IN ('job.impression', 'job.open', 'job.save', 'job.pass', 'app.applied', 'app.reply',
           'interview.scheduled', 'pending.confirmed', 'pending.rejected', 'pending.undone')
) NOT VALID;
-- squawk-ignore constraint-missing-not-valid
ALTER TABLE action_events VALIDATE CONSTRAINT action_events_type_check;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
