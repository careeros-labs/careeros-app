"""Report an accessibility barrier (NFR-10b), with or without an account.

A signed-in person's report is a support ticket with kind 'accessibility_barrier'; old tickets
become kind 'help' (the only kind there was). Someone who cannot sign in (maybe the barrier is on
the sign-in page) writes to barrier_reports: no account, an optional email to answer, nothing
else. The app may add a report and never read one; the team reads them as careeros_owner, like
tickets. No rows are changed except the new column's default.
"""

from alembic import op

revision = "0227"
down_revision = "0223"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

ALTER TABLE support_tickets ADD COLUMN kind text NOT NULL DEFAULT 'help'
  CHECK (kind IN ('help', 'accessibility_barrier', 'security', 'abuse'));
GRANT INSERT (kind) ON support_tickets TO careeros_app;

CREATE TABLE barrier_reports (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  text text NOT NULL CHECK (length(text) BETWEEN 1 AND 5000),
  page text CHECK (page ~ '^/[^/]' AND length(page) <= 300),
  contact_email text CHECK (length(contact_email) <= 320),
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX barrier_reports_created_idx ON barrier_reports (created_at);

ALTER TABLE barrier_reports ENABLE ROW LEVEL SECURITY;
ALTER TABLE barrier_reports FORCE ROW LEVEL SECURITY;
CREATE POLICY barrier_reports_add ON barrier_reports FOR INSERT TO careeros_app WITH CHECK (true);
CREATE POLICY support_team ON barrier_reports TO careeros_owner USING (true) WITH CHECK (true);
GRANT INSERT (text, page, contact_email) ON barrier_reports TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
