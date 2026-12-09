"""Shared job data: companies, the ATS boards we read, the jobs on them, and each job's facts.

Public jobs belong to nobody (owner_workspace_id IS NULL): careeros_ingest writes them, every
user reads them. A private job (pasted or from mail, later) is visible only inside its workspace.
"""

from alembic import op

revision = "0004"
down_revision = "0003"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE companies (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  name text NOT NULL CHECK (length(name) BETWEEN 1 AND 200),
  domain text,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX companies_name_key ON companies (lower(name));

CREATE TABLE boards (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  company_id uuid NOT NULL REFERENCES companies,
  reader text NOT NULL,
  url text NOT NULL,
  host text NOT NULL,
  tier text NOT NULL DEFAULT 'normal' CHECK (tier IN ('hot', 'normal', 'cold')),
  status text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'paused')),
  fail_count int NOT NULL DEFAULT 0,
  backoff_until timestamptz,
  next_read_at timestamptz NOT NULL DEFAULT now(),
  last_ok_at timestamptz,
  last_error text CHECK (length(last_error) <= 100),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (reader, url)
);
CREATE INDEX boards_due_idx ON boards (next_read_at) WHERE status = 'active';
CREATE INDEX boards_company_idx ON boards (company_id);

CREATE TABLE jobs (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  board_id uuid REFERENCES boards,
  company_id uuid REFERENCES companies,
  source text NOT NULL,
  source_job_id text NOT NULL,
  url text NOT NULL,
  apply_url text,
  title text NOT NULL,
  raw_text text NOT NULL,
  raw_json jsonb NOT NULL,
  content_hash bytea NOT NULL,
  posted_at timestamptz,
  first_seen_at timestamptz NOT NULL,
  last_seen_at timestamptz NOT NULL,
  status text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'expired')),
  owner_workspace_id uuid REFERENCES workspaces ON DELETE CASCADE
);
-- Two people pasting the same job must not collide, so the key covers public jobs only.
CREATE UNIQUE INDEX jobs_source_key ON jobs (source, source_job_id)
  WHERE owner_workspace_id IS NULL;
CREATE INDEX jobs_board_seen_idx ON jobs (board_id, last_seen_at);
CREATE INDEX jobs_company_idx ON jobs (company_id);
CREATE INDEX jobs_owner_idx ON jobs (owner_workspace_id) WHERE owner_workspace_id IS NOT NULL;

CREATE TABLE job_facts (
  job_id uuid PRIMARY KEY REFERENCES jobs ON DELETE CASCADE,
  schema_version int NOT NULL,
  rules_version text NOT NULL,
  facts jsonb NOT NULL,
  enriched_at timestamptz NOT NULL
);

ALTER TABLE companies ENABLE ROW LEVEL SECURITY;
ALTER TABLE companies FORCE ROW LEVEL SECURITY;
ALTER TABLE boards ENABLE ROW LEVEL SECURITY;
ALTER TABLE boards FORCE ROW LEVEL SECURITY;
ALTER TABLE jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE jobs FORCE ROW LEVEL SECURITY;
ALTER TABLE job_facts ENABLE ROW LEVEL SECURITY;
ALTER TABLE job_facts FORCE ROW LEVEL SECURITY;

CREATE POLICY ingest_all ON companies TO careeros_ingest USING (true) WITH CHECK (true);
CREATE POLICY ingest_all ON boards TO careeros_ingest USING (true) WITH CHECK (true);
CREATE POLICY ingest_public ON jobs TO careeros_ingest
  USING (owner_workspace_id IS NULL) WITH CHECK (owner_workspace_id IS NULL);
CREATE POLICY ingest_public ON job_facts TO careeros_ingest
  USING (EXISTS (SELECT 1 FROM jobs j WHERE j.id = job_id))
  WITH CHECK (EXISTS (SELECT 1 FROM jobs j WHERE j.id = job_id));

CREATE POLICY app_read ON companies FOR SELECT TO careeros_app USING (true);
CREATE POLICY app_read ON boards FOR SELECT TO careeros_app USING (true);
CREATE POLICY app_read ON jobs FOR SELECT TO careeros_app
  USING (owner_workspace_id IS NULL OR owner_workspace_id = (SELECT app_workspace_id()));
-- A job's facts follow the job: the EXISTS runs under the jobs policy above.
CREATE POLICY app_read ON job_facts FOR SELECT TO careeros_app
  USING (EXISTS (SELECT 1 FROM jobs j WHERE j.id = job_id));

GRANT SELECT, INSERT, UPDATE ON companies, boards, jobs, job_facts TO careeros_ingest;
GRANT SELECT ON companies, boards, jobs, job_facts TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
