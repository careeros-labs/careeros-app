"""Alert-only jobs get their text from the job's own board page.

- jobs: page_state (what the last read of the page gave: read, gone, blocked, not_a_job, error),
  page_tries, and page_next_at (when to try again; empty once read or given up). Only mail jobs
  use them. The new CHECK is NOT VALID: every existing row is empty, and validating would scan
  the whole jobs table under this migration's lock; it still holds for every new write, and a
  later migration validates it.
- The app may update, for its own workspace's mail jobs only, the text, content hash, posted
  date, status (a page that is gone closes the job) and these three columns, and the facts of
  those jobs. Nothing else of a job can change, and no public job.
- alert_pages_due(): the scheduler's view (ids only) of workspaces with alert jobs whose page is
  due, from a mailbox that is connected and not paused, so pausing mail reading pauses this too.
  Owned by careeros_notify (nobody logs in as it), callable only by careeros_queue.
"""

from alembic import op

revision = "0071"
down_revision = "0042"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

ALTER TABLE jobs
  ADD COLUMN page_state text,
  ADD COLUMN page_tries int NOT NULL DEFAULT 0,
  ADD COLUMN page_next_at timestamptz;
ALTER TABLE jobs ADD CONSTRAINT jobs_page_state_check
  CHECK (page_state IN ('read', 'gone', 'blocked', 'not_a_job', 'error')) NOT VALID;

CREATE POLICY app_alert_page ON jobs FOR UPDATE TO careeros_app
  USING (owner_workspace_id = (SELECT app_workspace_id()) AND source = 'mail')
  WITH CHECK (owner_workspace_id = (SELECT app_workspace_id()) AND source = 'mail');
GRANT UPDATE (raw_text, content_hash, posted_at, status, page_state, page_tries, page_next_at)
  ON jobs TO careeros_app;
-- The EXISTS runs under the jobs read policy, so it sees only public jobs and this workspace's.
CREATE POLICY app_alert_page ON job_facts FOR UPDATE TO careeros_app
  USING (EXISTS (SELECT 1 FROM jobs j WHERE j.id = job_id AND j.source = 'mail'
                 AND j.owner_workspace_id = (SELECT app_workspace_id())))
  WITH CHECK (EXISTS (SELECT 1 FROM jobs j WHERE j.id = job_id AND j.source = 'mail'
                      AND j.owner_workspace_id = (SELECT app_workspace_id())));
GRANT UPDATE (schema_version, rules_version, facts, enriched_at) ON job_facts TO careeros_app;

CREATE POLICY notify_alert_pages ON jobs FOR SELECT TO careeros_notify USING (source = 'mail');
GRANT SELECT (id, source, owner_workspace_id, page_state, page_next_at) ON jobs
  TO careeros_notify;
CREATE POLICY notify_alert_pages ON mail_job_sources FOR SELECT TO careeros_notify USING (true);
GRANT SELECT (job_id, workspace_id, user_id, kind, arrived_at) ON mail_job_sources
  TO careeros_notify;

-- shortcut: scans the mail jobs each scheduler round; fine for a few thousand of them. Add a
-- partial index on page_next_at (CREATE INDEX CONCURRENTLY, its own migration) before many more.
CREATE FUNCTION alert_pages_due()
RETURNS TABLE (workspace_id uuid, user_id uuid)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT DISTINCT ON (s.workspace_id) s.workspace_id, s.user_id
  FROM mail_job_sources s
  JOIN jobs j ON j.id = s.job_id AND j.owner_workspace_id = s.workspace_id AND j.source = 'mail'
  JOIN mail_accounts a ON a.workspace_id = s.workspace_id AND a.user_id = s.user_id
  WHERE s.kind = 'job_alert' AND NOT a.paused
    AND ((j.page_state IS NULL AND j.page_next_at IS NULL) OR j.page_next_at <= now())
  ORDER BY s.workspace_id, s.arrived_at
$$;
REVOKE ALL ON FUNCTION alert_pages_due() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION alert_pages_due() TO careeros_queue;
-- Postgres requires the new owner to hold CREATE on the schema; it keeps it only for the hand-over.
GRANT CREATE ON SCHEMA public TO careeros_notify;
ALTER FUNCTION alert_pages_due() OWNER TO careeros_notify;
REVOKE CREATE ON SCHEMA public FROM careeros_notify;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
