"""The answers CareerOS prepared, kept when an application was marked applied (CO-APP-10).

One row per mark-applied that knew its answers, written once and never edited. The list of
answers is sealed with the person's own key (answers_enc), bound to this table, column and row.
Foreign keys: workspace and user CASCADE (the account's rows go with it); the application CASCADE
(deleting an application deletes the answers saved for it, like its other proof). The key holds
the user too, so a teammate's hidden row cannot block the owner. Nothing is backfilled: an
application marked applied before this has no saved answers, and the receipt says nothing.
"""

from alembic import op

revision = "0174"
down_revision = "0146"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE application_answers_prepared (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  application_id uuid NOT NULL,
  answers_enc bytea NOT NULL,
  count integer NOT NULL CHECK (count BETWEEN 1 AND 200),
  source text NOT NULL CHECK (source IN ('review_queue')),
  prepared_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (application_id, workspace_id, user_id)
    REFERENCES applications (id, workspace_id, user_id) ON DELETE CASCADE
);
CREATE INDEX application_answers_prepared_application_idx
  ON application_answers_prepared (application_id);
CREATE INDEX application_answers_prepared_person_idx
  ON application_answers_prepared (workspace_id, user_id);

ALTER TABLE application_answers_prepared ENABLE ROW LEVEL SECURITY;
ALTER TABLE application_answers_prepared FORCE ROW LEVEL SECURITY;
CREATE POLICY application_answers_prepared_own ON application_answers_prepared TO careeros_app
  USING (workspace_id = (SELECT app_workspace_id()) AND user_id = (SELECT app_user_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()) AND user_id = (SELECT app_user_id()));
CREATE POLICY person_only ON application_answers_prepared AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));

GRANT SELECT, INSERT ON application_answers_prepared TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
