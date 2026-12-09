"""Validate the jobs.page_state check that 0071 added NOT VALID.

A separate migration, so its own transaction: VALIDATE then holds only SHARE UPDATE EXCLUSIVE on
jobs, and boards can keep writing jobs meanwhile.
"""

from alembic import op

revision = "0072"
down_revision = "0071"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

ALTER TABLE jobs VALIDATE CONSTRAINT jobs_page_state_check;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
