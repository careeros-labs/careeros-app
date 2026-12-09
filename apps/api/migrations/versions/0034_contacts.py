"""Contacts: the people a job seeker deals with (recruiters, vendor reps, hiring managers,
referrals), and which applications each one is about.

Name, company, title, email, phone, LinkedIn link, notes and tags are personal data about someone
else, so they are stored only sealed together in `private_enc` (the data key of the contact's
owner). The role and the last-contacted day stay readable for lists and reminders.

A contact's link to an application lives in contact_applications. Both foreign keys carry the
workspace, so a link can never join two workspaces, even when written past row-level security.
A link goes when its contact or its application goes; the contact itself stays.

Relinked for the d2 wave: down_revision 0060 (was 0021).
"""

from alembic import op

revision = "0034"
down_revision = "0060"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE contacts (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  role text NOT NULL CHECK (role IN (
    'recruiter', 'vendor_rep', 'hiring_manager', 'referral', 'interviewer', 'other')),
  source text NOT NULL DEFAULT 'manual' CHECK (source IN ('manual')),
  last_contacted_on date,
  private_enc bytea NOT NULL,
  version int NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (id, workspace_id)
);
CREATE INDEX contacts_list_idx ON contacts (workspace_id, created_at, id);

CREATE TABLE contact_applications (
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  contact_id uuid NOT NULL,
  application_id uuid NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (contact_id, application_id),
  FOREIGN KEY (contact_id, workspace_id) REFERENCES contacts (id, workspace_id) ON DELETE CASCADE,
  FOREIGN KEY (application_id, workspace_id) REFERENCES applications (id, workspace_id)
    ON DELETE CASCADE
);
CREATE INDEX contact_applications_application_idx
  ON contact_applications (workspace_id, application_id);

ALTER TABLE contacts ENABLE ROW LEVEL SECURITY;
ALTER TABLE contacts FORCE ROW LEVEL SECURITY;
CREATE POLICY contacts_ws ON contacts
  USING (workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()));

ALTER TABLE contact_applications ENABLE ROW LEVEL SECURITY;
ALTER TABLE contact_applications FORCE ROW LEVEL SECURITY;
CREATE POLICY contact_applications_ws ON contact_applications
  USING (workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()));

GRANT SELECT, INSERT, DELETE ON contacts TO careeros_app;
GRANT UPDATE (role, last_contacted_on, private_enc, version, updated_at) ON contacts
  TO careeros_app;
GRANT SELECT, INSERT, DELETE ON contact_applications TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
