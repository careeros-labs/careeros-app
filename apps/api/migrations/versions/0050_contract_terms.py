"""The contract term checklist: one small map on each contract from a fixed item to the state the
person marked (in the contract, not in it, or ask). Only states are stored, never clause text.
"""

from alembic import op

revision = "0050"
down_revision = "0030"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

ALTER TABLE contracts ADD COLUMN terms jsonb NOT NULL DEFAULT '{}';
GRANT UPDATE (terms) ON contracts TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
