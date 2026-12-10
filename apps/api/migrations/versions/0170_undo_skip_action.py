"""Evidence counters (CO-AUTO-03/04): undoing a skip in the review queue is logged in action_events
as 'autopilot.undo_skip', so a run whose skip was undone is never counted as clean. The type check
is re-created from the current list plus that one type. No data changes.
"""

from alembic import op

revision = "0170"
down_revision = "0146"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

-- squawk-ignore ban-drop-constraint
ALTER TABLE action_events DROP CONSTRAINT action_events_type_check;
ALTER TABLE action_events ADD CONSTRAINT action_events_type_check
  CHECK (type IN ('job.impression', 'job.open', 'job.save', 'job.pass', 'app.applied',
                  'app.reply', 'interview.scheduled', 'autopilot.undo_skip')) NOT VALID;
-- A CHECK is validated by reading the table itself, so row security does not hide rows here.
-- squawk-ignore constraint-missing-not-valid
ALTER TABLE action_events VALIDATE CONSTRAINT action_events_type_check;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
