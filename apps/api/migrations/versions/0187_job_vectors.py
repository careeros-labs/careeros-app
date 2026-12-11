"""A meaning vector for each public job, made by the worker on our own server (platform/embed.py).

Only public jobs get one: a job a person captured is their own text. content_hash is the job's
content_hash when the vector was made, so changed text is embedded again. No index on the
vectors yet: search compares them only among its newest matches, which reads at most
COUNT_CAP rows by primary key.

pgvector is not a trusted extension, so a superuser creates it before migrating (make db,
infra/compose.yaml, tests/conftest.py).
"""

from alembic import op

revision = "0187"
down_revision = "0188"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE job_vectors (
  job_id uuid PRIMARY KEY REFERENCES jobs ON DELETE CASCADE,
  model text NOT NULL CHECK (length(model) BETWEEN 1 AND 100),
  content_hash bytea NOT NULL,
  embedding vector(384) NOT NULL,
  embedded_at timestamptz NOT NULL
);

ALTER TABLE job_vectors ENABLE ROW LEVEL SECURITY;
ALTER TABLE job_vectors FORCE ROW LEVEL SECURITY;
-- Each role sees a vector only when it may see the job: jobs' own policies decide.
CREATE POLICY ingest_public ON job_vectors TO careeros_ingest
  USING (EXISTS (SELECT 1 FROM jobs j WHERE j.id = job_id))
  WITH CHECK (EXISTS (SELECT 1 FROM jobs j WHERE j.id = job_id AND j.owner_workspace_id IS NULL));
CREATE POLICY app_read ON job_vectors FOR SELECT TO careeros_app
  USING (EXISTS (SELECT 1 FROM jobs j WHERE j.id = job_id));

GRANT SELECT, INSERT, UPDATE ON job_vectors TO careeros_ingest;
GRANT SELECT ON job_vectors TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
