"""A mail may suggest submitted_by_vendor: a staffing vendor's "I have submitted your profile to
the client" is sorted as a receipt, but the truer stage is submitted_by_vendor, not applied. Only
the allowed values of mail_suggestions.proposed_stage grow; no data changes.
"""

from alembic import op

revision = "0142"
down_revision = "0127"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

-- The wider rule replaces the old one in one transaction; every kept row already meets it.
-- mail_suggestions holds everyone's suggestions. NOT VALID + VALIDATE in this same transaction
-- gains nothing: the DROP's lock is still held while VALIDATE scans the table. That is fine while
-- the table is small; once it is large, validate in a later migration of its own.
-- squawk-ignore ban-drop-constraint
ALTER TABLE mail_suggestions DROP CONSTRAINT mail_suggestions_proposed_stage_check;
ALTER TABLE mail_suggestions ADD CONSTRAINT mail_suggestions_proposed_stage_check CHECK (
  proposed_stage IN ('submitted_by_vendor', 'assessment', 'interview', 'offer', 'rejected')
) NOT VALID;
-- squawk-ignore constraint-missing-not-valid
ALTER TABLE mail_suggestions VALIDATE CONSTRAINT mail_suggestions_proposed_stage_check;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
