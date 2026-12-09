"""Tailoring: the run a person follows, the draft it makes, and each proposed change.

`tailor_runs` is what GET /tasks/{id} shows. The queue's own `tasks` row is gone once the work is
done and the app cannot read it, so the person's progress lives here. One Idempotency-Key gives
one run, so a repeated click starts nothing new.

A draft's text and every change are personal data (they are the person's resume), so they are
stored only sealed with the owner's data key. The resume is not a foreign key: the document keeps
its own copy of the lines, so deleting a resume later never breaks or changes a document.
A sent document never changes again (restrictive update policies).
"""

from alembic import op

revision = "0033"
down_revision = "0019"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE documents (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  job_id uuid NOT NULL REFERENCES jobs,
  resume_id uuid NOT NULL,
  kind text NOT NULL CHECK (kind IN ('resume', 'cover_letter')),
  status text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'approved', 'sent')),
  version int NOT NULL DEFAULT 1,
  fact_check text NOT NULL CHECK (fact_check IN ('passed', 'failed')),
  refused_count int NOT NULL DEFAULT 0 CHECK (refused_count >= 0),
  lines_enc bytea NOT NULL,
  prompt_version text NOT NULL,
  sent_to text,
  sent_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX documents_workspace_idx ON documents (workspace_id, job_id);

CREATE TABLE document_changes (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  document_id uuid NOT NULL REFERENCES documents ON DELETE CASCADE,
  position int NOT NULL,
  line_n int NOT NULL CHECK (line_n >= 0),
  before_enc bytea,
  after_enc bytea,
  reason_enc bytea NOT NULL,
  proof_lines int[] NOT NULL CHECK (cardinality(proof_lines) > 0),
  status text NOT NULL DEFAULT 'proposed' CHECK (status IN ('proposed', 'accepted', 'rejected')),
  UNIQUE (document_id, position)
);
CREATE INDEX document_changes_workspace_idx ON document_changes (workspace_id);

CREATE TABLE tailor_runs (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  job_id uuid NOT NULL REFERENCES jobs,
  resume_id uuid NOT NULL,
  kind text NOT NULL CHECK (kind IN ('tailor', 'cover_letter')),
  strength text NOT NULL CHECK (strength IN ('honest', 'strong')),
  idempotency_key uuid NOT NULL,
  state text NOT NULL DEFAULT 'queued'
    CHECK (state IN ('queued', 'running', 'succeeded', 'failed', 'cancelled')),
  progress int NOT NULL DEFAULT 0 CHECK (progress BETWEEN 0 AND 100),
  step text CHECK (length(step) <= 200),
  error_code text CHECK (length(error_code) <= 64),
  error_message text CHECK (length(error_message) <= 300),
  document_id uuid REFERENCES documents,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (workspace_id, user_id, idempotency_key)
);
CREATE INDEX tailor_runs_workspace_idx ON tailor_runs (workspace_id);

ALTER TABLE documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE documents FORCE ROW LEVEL SECURITY;
ALTER TABLE document_changes ENABLE ROW LEVEL SECURITY;
ALTER TABLE document_changes FORCE ROW LEVEL SECURITY;
ALTER TABLE tailor_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE tailor_runs FORCE ROW LEVEL SECURITY;
CREATE POLICY documents_ws ON documents
  USING (workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()));
CREATE POLICY document_changes_ws ON document_changes
  USING (workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()));
CREATE POLICY tailor_runs_ws ON tailor_runs
  USING (workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()));
CREATE POLICY sent_is_frozen ON documents AS RESTRICTIVE FOR UPDATE TO careeros_app
  USING (status <> 'sent');
CREATE POLICY sent_is_frozen ON document_changes AS RESTRICTIVE FOR UPDATE TO careeros_app
  USING (EXISTS (SELECT 1 FROM documents d WHERE d.id = document_id AND d.status <> 'sent'));

GRANT SELECT, INSERT ON documents, document_changes, tailor_runs TO careeros_app;
GRANT UPDATE (status, version, sent_to, sent_at) ON documents TO careeros_app;
GRANT UPDATE (status) ON document_changes TO careeros_app;
GRANT UPDATE (state, progress, step, error_code, error_message, document_id, updated_at)
  ON tailor_runs TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
