"""Mail accounts: the one mailbox a person connected, read-only for now.

The provider's refresh token is stored only sealed in `token_enc` with the person's data key
(platform/crypto.py), bound to this row, so shredding the key also kills the token. The address,
the granted scopes and the times stay readable for the settings page. One mailbox per person per
workspace: connecting again replaces the row (delete, then insert), so the app needs no UPDATE.
"""

from alembic import op

revision = "0032"
down_revision = "0031"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE mail_accounts (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  provider text NOT NULL CHECK (provider IN ('google')),
  address text NOT NULL CHECK (length(address) BETWEEN 3 AND 320),
  scopes text[] NOT NULL,
  token_enc bytea NOT NULL,
  connected_at timestamptz NOT NULL DEFAULT now(),
  last_sync_at timestamptz,
  UNIQUE (workspace_id, user_id)
);
CREATE INDEX mail_accounts_user_idx ON mail_accounts (user_id);

ALTER TABLE mail_accounts ENABLE ROW LEVEL SECURITY;
ALTER TABLE mail_accounts FORCE ROW LEVEL SECURITY;
CREATE POLICY mail_accounts_own ON mail_accounts
  USING (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()));

GRANT SELECT, INSERT, DELETE ON mail_accounts TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
