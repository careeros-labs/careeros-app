"""Job-mail inbox: mail kept by the mail rules, linked to applications, with suggestions.

- mail_messages now also keeps job mail that holds no job (an interview, a rejection, an offer),
  so `kind` may be empty. New columns: the rules' one-line reason (a fixed sentence written by
  code, never words from the mail), the sender warnings as codes, the first ID, tax or bank paper
  the mail names (a code such as "passport"), and the application the mail is about. The person
  may set the application only by confirming a suggestion. Only a vendor requirement keeps mail
  text (body_enc and snippet_enc, sealed); any other job mail has neither and is read again from
  Gmail when the person opens it.
- mail_suggestions: what a mail suggests and the person must confirm or dismiss; nothing moves on
  its own. "stage": move the application to proposed_stage. "round": add an interview round; its
  time, place, link and organizer come from the mail, so they are stored only sealed (round_enc,
  the person's data key). "link": this mail may be about this application (when two match, the
  person picks). A suggestion is deleted with its mail or its application.
- Every link to an application or a mail carries the workspace in its foreign key, so the
  database refuses another workspace's row even where row-level security is not checked.
- The indexes on mail_messages are built under the ACCESS EXCLUSIVE lock that ALTER TABLE
  already holds until commit; the table holds at most 90 days of one person's job mail.
"""

from alembic import op

revision = "0042"
down_revision = "0040"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

-- Only mail with jobs has a kind; every reader of kind ships in this release.
-- squawk-ignore ban-drop-not-null
ALTER TABLE mail_messages ALTER COLUMN kind DROP NOT NULL;
ALTER TABLE mail_messages
  ADD COLUMN reason text CHECK (length(reason) <= 200),
  ADD COLUMN sender_flags text[] NOT NULL DEFAULT '{}' CHECK (cardinality(sender_flags) <= 10),
  ADD COLUMN document_item text CHECK (length(document_item) <= 40),
  ADD COLUMN application_id uuid;
-- With the workspace in the key, the database itself refuses another workspace's application
-- (foreign keys are checked without row-level security). Deleting the application empties only
-- application_id.
ALTER TABLE mail_messages ADD CONSTRAINT mail_messages_application_workspace_fkey
  FOREIGN KEY (application_id, workspace_id) REFERENCES applications (id, workspace_id)
  ON DELETE SET NULL (application_id) NOT VALID;
-- Every value is still empty, so this reads nothing and adds no new lock on mail_messages.
-- squawk-ignore constraint-missing-not-valid
ALTER TABLE mail_messages VALIDATE CONSTRAINT mail_messages_application_workspace_fkey;
-- The target of mail_suggestions' (mail_id, workspace_id) key.
-- squawk-ignore require-concurrent-index-creation
CREATE UNIQUE INDEX mail_messages_id_workspace_key ON mail_messages (id, workspace_id);
ALTER TABLE mail_messages ADD CONSTRAINT mail_messages_id_workspace_key
  UNIQUE USING INDEX mail_messages_id_workspace_key;
-- squawk-ignore require-concurrent-index-creation
CREATE INDEX mail_messages_thread_idx ON mail_messages (workspace_id, thread_id);
-- squawk-ignore require-concurrent-index-creation
CREATE INDEX mail_messages_list_idx ON mail_messages (workspace_id, user_id, received_at DESC, id);
-- squawk-ignore require-concurrent-index-creation
CREATE INDEX mail_messages_application_idx ON mail_messages (application_id);
GRANT UPDATE (application_id) ON mail_messages TO careeros_app;

CREATE TABLE mail_suggestions (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  mail_id uuid NOT NULL,
  application_id uuid,
  kind text NOT NULL CHECK (kind IN ('stage', 'round', 'link')),
  proposed_stage text CHECK (proposed_stage IN ('assessment', 'interview', 'offer', 'rejected')),
  round_enc bytea,
  status text NOT NULL DEFAULT 'proposed' CHECK (status IN ('proposed', 'confirmed', 'dismissed')),
  created_at timestamptz NOT NULL DEFAULT now(),
  decided_at timestamptz,
  CHECK ((kind = 'stage') = (proposed_stage IS NOT NULL)),
  CHECK ((kind = 'round') = (round_enc IS NOT NULL)),
  CHECK ((kind = 'round') = (application_id IS NULL)),
  CHECK ((status = 'proposed') = (decided_at IS NULL)),
  UNIQUE NULLS NOT DISTINCT (mail_id, kind, application_id),
  FOREIGN KEY (mail_id, workspace_id) REFERENCES mail_messages (id, workspace_id)
    ON DELETE CASCADE,
  FOREIGN KEY (application_id, workspace_id) REFERENCES applications (id, workspace_id)
    ON DELETE CASCADE
);
CREATE INDEX mail_suggestions_user_idx ON mail_suggestions (user_id);
CREATE INDEX mail_suggestions_workspace_idx ON mail_suggestions (workspace_id);
CREATE INDEX mail_suggestions_application_idx ON mail_suggestions (application_id);

ALTER TABLE mail_suggestions ENABLE ROW LEVEL SECURITY;
ALTER TABLE mail_suggestions FORCE ROW LEVEL SECURITY;
CREATE POLICY mail_suggestions_own ON mail_suggestions
  USING (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()));

GRANT SELECT, INSERT ON mail_suggestions TO careeros_app;
GRANT UPDATE (status, decided_at) ON mail_suggestions TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
