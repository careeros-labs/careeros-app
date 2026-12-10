"""A captured job is the capturer's own (after 0118's per-person rows): jobs.captured_by is the
person who captured, pasted, imported or got the private job from their mail. In a workspace with
several members a teammate's captures are no longer listed, opened or exported.

Public jobs have no capturer (NULL) and stay readable by everyone. Existing private jobs are given
to their workspace's only member; a private job in a workspace with any other number of members
keeps NULL and is hidden from the app (none exist today: every workspace is personal).

jobs and memberships force row-level security even for their owner, who runs this migration, so
forcing is turned off for the one backfill statement inside this transaction and turned on again;
no other session can see the table in between.
"""

from alembic import op

revision = "0119"
down_revision = "0118"

BACKFILL = """
UPDATE jobs j SET captured_by = (
  SELECT m.user_id FROM memberships m WHERE m.workspace_id = j.owner_workspace_id
)
WHERE j.owner_workspace_id IS NOT NULL AND j.captured_by IS NULL
  AND (SELECT count(*) FROM memberships m WHERE m.workspace_id = j.owner_workspace_id) = 1;
"""

SQL = f"""
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

-- Nullable with no default: no table rewrite.
ALTER TABLE jobs ADD COLUMN captured_by uuid;
ALTER TABLE jobs ADD CONSTRAINT jobs_captured_by_fkey
  FOREIGN KEY (captured_by) REFERENCES users ON DELETE CASCADE NOT VALID;
-- Each migration is one transaction (env.py), so the validation runs under the lock above; every
-- captured_by is NULL here, so the check is a short scan of about 52k rows.
-- squawk-ignore constraint-missing-not-valid
ALTER TABLE jobs VALIDATE CONSTRAINT jobs_captured_by_fkey;
-- Private jobs only (a few per person), for the cascade when a person is deleted.
-- squawk-ignore require-concurrent-index-creation
CREATE INDEX jobs_captured_by_idx ON jobs (captured_by) WHERE captured_by IS NOT NULL;

ALTER TABLE jobs NO FORCE ROW LEVEL SECURITY;
ALTER TABLE memberships NO FORCE ROW LEVEL SECURITY;
{BACKFILL}
ALTER TABLE jobs FORCE ROW LEVEL SECURITY;
ALTER TABLE memberships FORCE ROW LEVEL SECURITY;

CREATE POLICY person_only ON jobs AS RESTRICTIVE FOR ALL TO careeros_app
  USING (owner_workspace_id IS NULL OR captured_by = (SELECT app_user_id()))
  WITH CHECK (owner_workspace_id IS NULL OR captured_by = (SELECT app_user_id()));
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
