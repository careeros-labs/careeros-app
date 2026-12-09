"""Call desk: calls with a contact, the applications each call was about, and promises.

The notes and what the user told the other side (rate, availability) are personal data, so they
are stored only sealed in `private_enc` (the data key of the call's owner), like a promise's text.
When the call happened, whether an RTR was given, who owes a promise, its due day and when it was
done stay readable for lists and reminders.

`idempotency_key` makes a repeated request (same Idempotency-Key header) log one call, not two.

A call goes with its contact; its promises and application links go with it. Every foreign key
carries the workspace, so nothing can point into another workspace, even past row-level security.
"""

from alembic import op

revision = "0054"
down_revision = "0034"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE calls (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  contact_id uuid NOT NULL,
  called_at timestamptz NOT NULL,
  rtr_given boolean,
  private_enc bytea NOT NULL,
  idempotency_key uuid,
  version int NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (id, workspace_id),
  FOREIGN KEY (contact_id, workspace_id) REFERENCES contacts (id, workspace_id) ON DELETE CASCADE
);
CREATE INDEX calls_contact_idx ON calls (workspace_id, contact_id, called_at);
CREATE UNIQUE INDEX calls_idempotency_key ON calls (workspace_id, idempotency_key)
  WHERE idempotency_key IS NOT NULL;

CREATE TABLE call_applications (
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  call_id uuid NOT NULL,
  application_id uuid NOT NULL,
  PRIMARY KEY (call_id, application_id),
  FOREIGN KEY (call_id, workspace_id) REFERENCES calls (id, workspace_id) ON DELETE CASCADE,
  FOREIGN KEY (application_id, workspace_id) REFERENCES applications (id, workspace_id)
    ON DELETE CASCADE
);
CREATE INDEX call_applications_application_idx
  ON call_applications (workspace_id, application_id);

CREATE TABLE promises (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  call_id uuid NOT NULL,
  who_owes text NOT NULL CHECK (who_owes IN ('me', 'them')),
  due_on date,
  done_at timestamptz,
  private_enc bytea NOT NULL,
  version int NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (call_id, workspace_id) REFERENCES calls (id, workspace_id) ON DELETE CASCADE
);
CREATE INDEX promises_call_idx ON promises (workspace_id, call_id);

ALTER TABLE calls ENABLE ROW LEVEL SECURITY;
ALTER TABLE calls FORCE ROW LEVEL SECURITY;
CREATE POLICY calls_ws ON calls
  USING (workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()));

ALTER TABLE call_applications ENABLE ROW LEVEL SECURITY;
ALTER TABLE call_applications FORCE ROW LEVEL SECURITY;
CREATE POLICY call_applications_ws ON call_applications
  USING (workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()));

ALTER TABLE promises ENABLE ROW LEVEL SECURITY;
ALTER TABLE promises FORCE ROW LEVEL SECURITY;
CREATE POLICY promises_ws ON promises
  USING (workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()));

GRANT SELECT, INSERT, DELETE ON calls TO careeros_app;
GRANT SELECT, INSERT ON call_applications TO careeros_app;
GRANT SELECT, INSERT ON promises TO careeros_app;
GRANT UPDATE (done_at, version) ON promises TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
