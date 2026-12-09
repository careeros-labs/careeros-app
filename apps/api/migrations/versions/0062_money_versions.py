"""A version number on contracts and timesheets, so a change made from an old screen can be refused
instead of silently overwriting a newer one (If-Match). It starts at 1 and grows by 1 per change.
"""

from alembic import op

revision = "0062"
down_revision = "0051"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

ALTER TABLE contracts ADD COLUMN version int NOT NULL DEFAULT 1;
ALTER TABLE timesheets ADD COLUMN version int NOT NULL DEFAULT 1;
GRANT UPDATE (version) ON contracts TO careeros_app;
GRANT UPDATE (version) ON timesheets TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
