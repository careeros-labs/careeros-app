"""Proof of each application: the posting as it was, a pasted confirmation, or a screenshot / PDF.

What the person adds (a confirmation text or a file) is sealed with their own key, like resumes.
A posting snapshot is a copy of a public job posting, which the jobs table already keeps in the
clear, so it is not sealed; that lets the "applied" move take it in the same transaction. One
automatic snapshot per application at most. Kept while the account exists. The application is in
the key with the workspace, so the database itself refuses another workspace's application;
deleting the application deletes its proof.
"""

from alembic import op

revision = "0092"
down_revision = "0091"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE application_receipts (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  application_id uuid NOT NULL,
  kind text NOT NULL CHECK (kind IN ('posting', 'confirmation_text', 'file')),
  content_type text NOT NULL CHECK (content_type IN
    ('application/json', 'text/plain', 'image/png', 'image/jpeg', 'image/webp', 'application/pdf')),
  size_bytes integer NOT NULL CHECK (size_bytes BETWEEN 1 AND 10000000),
  mac bytea NOT NULL,
  body bytea NOT NULL,
  sealed boolean NOT NULL,
  automatic boolean NOT NULL DEFAULT false,
  happened_at timestamptz NOT NULL DEFAULT now(),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (application_id, mac),
  -- A posting copy is public job text, clear like its source row; all the person adds is sealed.
  CHECK (sealed = (kind <> 'posting')),
  CHECK (NOT automatic OR kind = 'posting'),
  FOREIGN KEY (application_id, workspace_id) REFERENCES applications (id, workspace_id)
    ON DELETE CASCADE
);
CREATE INDEX application_receipts_workspace_idx ON application_receipts (workspace_id);
CREATE UNIQUE INDEX application_receipts_one_automatic ON application_receipts (application_id)
  WHERE automatic;

ALTER TABLE application_receipts ENABLE ROW LEVEL SECURITY;
ALTER TABLE application_receipts FORCE ROW LEVEL SECURITY;
-- The person's own proof, in the workspace they have open.
CREATE POLICY application_receipts_self ON application_receipts
  USING (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()));

GRANT SELECT, INSERT, DELETE ON application_receipts TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
