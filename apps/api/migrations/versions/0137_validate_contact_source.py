"""Validate the wider contacts.source check that 0136 added NOT VALID.

A separate migration, so its own transaction: VALIDATE then holds only SHARE UPDATE EXCLUSIVE on
contacts, and people can keep reading and writing contacts meanwhile.
"""

from alembic import op

revision = "0137"
down_revision = "0136"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

ALTER TABLE contacts VALIDATE CONSTRAINT contacts_source_check;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
