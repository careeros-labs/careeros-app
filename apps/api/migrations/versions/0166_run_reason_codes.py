"""Apply metrics (CO-AUTO-18): each autopilot run keeps a short code for why Prepare put it where
it did (ready, no_apply_link, legal_question, possible_scam, hidden_company), set by the same rule
that wrote its reason. Runs from before this are 'unknown': the code is never guessed from the
free-text reason. No data changes.
"""

from alembic import op

revision = "0166"
down_revision = "0163"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

-- A constant default: no table rewrite.
ALTER TABLE autopilot_runs ADD COLUMN reason_code text NOT NULL DEFAULT 'unknown';
ALTER TABLE autopilot_runs ADD CONSTRAINT autopilot_runs_reason_code_check
  CHECK (reason_code IN ('ready', 'no_apply_link', 'legal_question', 'possible_scam',
                         'hidden_company', 'unknown')) NOT VALID;
-- A CHECK is validated by reading the table itself, so row security does not hide rows here.
-- squawk-ignore constraint-missing-not-valid
ALTER TABLE autopilot_runs VALIDATE CONSTRAINT autopilot_runs_reason_code_check;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
