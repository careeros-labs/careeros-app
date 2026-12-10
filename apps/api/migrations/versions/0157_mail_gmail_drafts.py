"""Save reply drafts to the person's Gmail Drafts folder, only when they turn it on.

- mail_accounts.drafts_enabled: the person turned "Save reply drafts to Gmail" on and Google
  granted gmail.compose. Off for every existing mailbox. The app may UPDATE only this new column;
  the token and scopes stay out of its reach (a new grant is a new row, as before).
"""

from alembic import op

revision = "0157"
down_revision = "0156"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

ALTER TABLE mail_accounts ADD COLUMN drafts_enabled boolean NOT NULL DEFAULT false;
GRANT UPDATE (drafts_enabled) ON mail_accounts TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
