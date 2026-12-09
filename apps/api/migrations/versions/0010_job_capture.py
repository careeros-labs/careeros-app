"""Captured jobs: the app may add a private job, and its facts, to the request's own workspace.

Never a public job, never another workspace's, never on a board or under a shared company (a page's
words must not create or claim shared rows). No UPDATE or DELETE: a capture is kept as it was.
"""

from alembic import op

revision = "0010"
down_revision = "0009"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE POLICY app_capture ON jobs FOR INSERT TO careeros_app
  WITH CHECK (owner_workspace_id = (SELECT app_workspace_id())
              AND board_id IS NULL AND company_id IS NULL);
-- The EXISTS runs under the jobs read policy, so it sees only public jobs and this workspace's.
CREATE POLICY app_capture ON job_facts FOR INSERT TO careeros_app
  WITH CHECK (EXISTS (SELECT 1 FROM jobs j WHERE j.id = job_id
                      AND j.owner_workspace_id = (SELECT app_workspace_id())));
GRANT INSERT ON jobs, job_facts TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
