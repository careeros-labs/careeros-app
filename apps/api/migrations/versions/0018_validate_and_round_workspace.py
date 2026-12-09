"""Check the rows under two 0016 constraints, and keep each interview round in its application's
workspace in the database itself, not only in the code.

0016 added jobs_requisition_fkey and jobs_private_never_grouped NOT VALID (new rows checked, old
rows not). VALIDATE reads the old rows under a light lock (SHARE UPDATE EXCLUSIVE): ingest keeps
writing jobs meanwhile.

interview_rounds gets a second foreign key, (application_id, workspace_id) to applications, so a
round can never point at another workspace's application, even when written past row-level
security. It needs applications (id, workspace_id) to be unique. It is added NOT VALID here and
validated in 0019, its own transaction.
"""

from alembic import op

revision = "0018"
down_revision = "0017"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

ALTER TABLE jobs VALIDATE CONSTRAINT jobs_requisition_fkey;
ALTER TABLE jobs VALIDATE CONSTRAINT jobs_private_never_grouped;

-- applications holds one row per job a person tracks (hundreds each), so building this takes
-- moments; lock_timeout above stops the migration rather than making writers wait long.
-- squawk-ignore require-concurrent-index-creation
CREATE UNIQUE INDEX applications_id_workspace_key ON applications (id, workspace_id);
ALTER TABLE applications ADD CONSTRAINT applications_id_workspace_key
  UNIQUE USING INDEX applications_id_workspace_key;

ALTER TABLE interview_rounds ADD CONSTRAINT interview_rounds_application_workspace_fkey
  FOREIGN KEY (application_id, workspace_id) REFERENCES applications (id, workspace_id)
  ON DELETE CASCADE NOT VALID;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
