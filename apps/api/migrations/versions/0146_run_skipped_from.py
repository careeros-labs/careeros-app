"""Undo for a skip in the Careful review queue: a run the person skipped keeps the state and the
reason it had before, so Undo puts it back as it was (a needs_you run keeps its legal hint). A
run autopilot skipped for the person's safety (a possible scam, a hidden company) has none, so it
can never be undone. No data changes.
"""

from alembic import op

revision = "0146"
down_revision = "0160"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

-- Nullable with no default: no table rewrite.
ALTER TABLE autopilot_runs ADD COLUMN skipped_from text;
ALTER TABLE autopilot_runs ADD COLUMN reason_before_skip text;
ALTER TABLE autopilot_runs ADD CONSTRAINT autopilot_runs_skipped_from_check
  CHECK (skipped_from IN ('queued', 'needs_you', 'ready_for_you', 'failed')) NOT VALID;
ALTER TABLE autopilot_runs ADD CONSTRAINT autopilot_runs_reason_before_skip_check
  CHECK (length(reason_before_skip) BETWEEN 1 AND 600) NOT VALID;
-- Each migration is one transaction (env.py); every value is NULL here, so this is a short scan.
-- squawk-ignore constraint-missing-not-valid
ALTER TABLE autopilot_runs VALIDATE CONSTRAINT autopilot_runs_skipped_from_check;
-- squawk-ignore constraint-missing-not-valid
ALTER TABLE autopilot_runs VALIDATE CONSTRAINT autopilot_runs_reason_before_skip_check;

GRANT UPDATE (skipped_from, reason_before_skip) ON autopilot_runs TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
