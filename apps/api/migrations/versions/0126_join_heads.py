"""Joins two migrations that were both written on top of 0123 and both merged: 0124 (signal
sources) and 0125 (live events). They touch different tables, so the order does not matter. A
database at either one upgrades to here by running only the one it lacks. Changes nothing itself.
"""

from alembic import op

revision = "0126"
down_revision = ("0124", "0125")

SQL = "SELECT 1;"


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
