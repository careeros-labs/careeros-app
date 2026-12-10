"""How many mail syncs in a row left out a mail they could not read, so a broken mail reader shows
up (an error log and a warning in Settings) instead of quietly dropping job mail. It grows by 1
after a run that left something out, goes back to 0 after a clean run, and stays as it is when
Gmail was busy or the run stopped.
"""

from alembic import op

revision = "0151"
down_revision = "0150"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

ALTER TABLE mail_accounts ADD COLUMN skip_streak int NOT NULL DEFAULT 0;
GRANT UPDATE (skip_streak) ON mail_accounts TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
