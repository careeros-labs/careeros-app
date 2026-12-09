"""Validate the round-in-its-application's-workspace key that 0018 added NOT VALID.

A separate migration, so its own transaction: VALIDATE then holds only SHARE UPDATE EXCLUSIVE on
interview_rounds, and people can keep reading and writing rounds meanwhile.
"""

from alembic import op

revision = "0019"
down_revision = "0018"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

ALTER TABLE interview_rounds VALIDATE CONSTRAINT interview_rounds_application_workspace_fkey;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
