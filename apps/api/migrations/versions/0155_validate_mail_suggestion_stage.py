"""Validate the wider proposed_stage check that 0154 added NOT VALID.

A separate migration, so its own transaction: VALIDATE then holds only SHARE UPDATE EXCLUSIVE on
mail_suggestions, and people can keep reading and deciding suggestions meanwhile.
"""

from alembic import op

revision = "0155"
down_revision = "0154"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

ALTER TABLE mail_suggestions VALIDATE CONSTRAINT mail_suggestions_proposed_stage_check;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
