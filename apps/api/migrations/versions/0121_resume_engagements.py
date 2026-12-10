"""Contractor fields the person confirmed (CO-PARSE-02): one row per experience entry of a resume
(its first line), holding the employer of record, client, vendor, implementation partner, tax type
and tools as the person confirmed or fixed them. The rules' drafts are never stored; only a
person's click makes a row. Sealed with the person's own key, like the evidence bank. A person's
own rows only, also in a shared workspace (person_only, as in 0118).
"""

from alembic import op

revision = "0121"
down_revision = "0120"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE resume_engagements (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  resume_id uuid NOT NULL REFERENCES resumes ON DELETE CASCADE,
  line integer NOT NULL CHECK (line > 0),
  fields_enc bytea NOT NULL,
  version integer NOT NULL DEFAULT 1 CHECK (version > 0),
  confirmed_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (resume_id, line)
);

ALTER TABLE resume_engagements ENABLE ROW LEVEL SECURITY;
ALTER TABLE resume_engagements FORCE ROW LEVEL SECURITY;
CREATE POLICY resume_engagements_self ON resume_engagements
  USING (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()));
CREATE POLICY person_only ON resume_engagements AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));

GRANT SELECT, INSERT, DELETE ON resume_engagements TO careeros_app;
GRANT UPDATE (fields_enc, version, confirmed_at) ON resume_engagements TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
