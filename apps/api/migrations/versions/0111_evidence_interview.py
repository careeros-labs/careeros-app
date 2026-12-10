"""Evidence from the short guided interview (CO-EVD-04; book work/resume.md: origin resume /
interview / typed): a third origin. Its items are drafts the person confirms, like resume imports.
The API shows them as origin typed with from_interview true (the person typed them).
"""

from alembic import op

revision = "0111"
down_revision = "0110"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

-- Widens the allowed values, so every row passes; small table, one short transaction.
-- squawk-ignore ban-drop-constraint
ALTER TABLE evidence DROP CONSTRAINT evidence_origin_check;
ALTER TABLE evidence ADD CONSTRAINT evidence_origin_check
  CHECK (origin IN ('typed', 'resume', 'interview')) NOT VALID;
-- squawk-ignore constraint-missing-not-valid
ALTER TABLE evidence VALIDATE CONSTRAINT evidence_origin_check;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
