"""CO-EVAL-06: "learn later" and "not for me" on a gap are kept in the action log as 'gap.action'.

Only the type list grows; no row changes. LANDING NOTE: another slice (autopilot,
'autopilot.undo_skip') also changes this CHECK. Whichever lands second re-creates it with BOTH
new types, copying the list from main at landing, never from its own branch.
"""

from alembic import op

revision = "0169"
down_revision = "0163"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

-- squawk-ignore ban-drop-constraint
ALTER TABLE action_events DROP CONSTRAINT action_events_type_check;
ALTER TABLE action_events ADD CONSTRAINT action_events_type_check CHECK (type IN (
  'job.impression', 'job.open', 'job.save', 'job.pass', 'app.applied', 'app.reply',
  'interview.scheduled', 'gap.action')) NOT VALID;
-- squawk-ignore constraint-missing-not-valid
ALTER TABLE action_events VALIDATE CONSTRAINT action_events_type_check;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
