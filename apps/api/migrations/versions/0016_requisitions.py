"""Requisitions: one real opening, whose copies on several boards point at it (jobs.requisition_id).

Shared like companies: careeros_ingest writes them, every user reads them. Only public jobs join a
requisition; a private job never does (a CHECK, so not even the owner can), so a requisition never
shows one workspace's job to another.

jobs.proof_keys holds the keys that prove two postings are one opening (requisitions.py).
"""

from alembic import op

revision = "0016"
down_revision = "0015"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE requisitions (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  company_id uuid REFERENCES companies,
  title_key text NOT NULL,
  first_seen_at timestamptz NOT NULL,  -- the earliest copy's
  -- times it came back after every copy had closed
  repost_count int NOT NULL DEFAULT 0 CHECK (repost_count >= 0)
);
CREATE INDEX requisitions_company_idx ON requisitions (company_id);

ALTER TABLE jobs ADD COLUMN requisition_id uuid, ADD COLUMN proof_keys text[];
ALTER TABLE jobs ADD CONSTRAINT jobs_requisition_fkey
  FOREIGN KEY (requisition_id) REFERENCES requisitions NOT VALID;
ALTER TABLE jobs ADD CONSTRAINT jobs_private_never_grouped
  CHECK (owner_workspace_id IS NULL OR (requisition_id IS NULL AND proof_keys IS NULL)) NOT VALID;
-- The new columns are empty, so building these takes as long as reading jobs once (thousands of
-- rows today); lock_timeout above stops the migration rather than making ingest wait long.
-- squawk-ignore require-concurrent-index-creation
CREATE INDEX jobs_requisition_idx ON jobs (requisition_id) WHERE requisition_id IS NOT NULL;
-- squawk-ignore require-concurrent-index-creation
CREATE INDEX jobs_proof_keys_idx ON jobs USING gin (proof_keys) WHERE owner_workspace_id IS NULL;

ALTER TABLE requisitions ENABLE ROW LEVEL SECURITY;
ALTER TABLE requisitions FORCE ROW LEVEL SECURITY;
CREATE POLICY ingest_all ON requisitions TO careeros_ingest USING (true) WITH CHECK (true);
CREATE POLICY app_read ON requisitions FOR SELECT TO careeros_app USING (true);
GRANT SELECT, INSERT, UPDATE ON requisitions TO careeros_ingest;
GRANT SELECT ON requisitions TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
