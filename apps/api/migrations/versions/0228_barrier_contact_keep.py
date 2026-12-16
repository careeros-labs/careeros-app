"""A barrier reporter's email is kept 90 days (NFR-10b; architecture/security.md 5.1).

Someone with no account may leave an email only so the team can answer. After 90 days the email is
emptied and the report text stays. The scheduler's role calls one function; it sees IDs, times and
that one column, nothing else. No rows are deleted.
"""

from alembic import op

revision = "0228"
down_revision = "0227"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE POLICY notify_forget ON barrier_reports FOR SELECT TO careeros_notify USING (true);
CREATE POLICY notify_forget_update ON barrier_reports FOR UPDATE TO careeros_notify
  USING (true) WITH CHECK (contact_email IS NULL);
GRANT SELECT (id, created_at, contact_email) ON barrier_reports TO careeros_notify;
GRANT UPDATE (contact_email) ON barrier_reports TO careeros_notify;

GRANT CREATE ON SCHEMA public TO careeros_notify;
SET LOCAL ROLE careeros_notify;
CREATE FUNCTION barrier_contacts_forget() RETURNS int
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  WITH gone AS (
    UPDATE barrier_reports SET contact_email = NULL
     WHERE id IN (SELECT id FROM barrier_reports
                   WHERE contact_email IS NOT NULL AND created_at < now() - interval '90 days'
                   LIMIT 1000)
    RETURNING 1
  )
  SELECT count(*)::int FROM gone
$$;
REVOKE ALL ON FUNCTION barrier_contacts_forget() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION barrier_contacts_forget() TO careeros_queue;
SET LOCAL ROLE careeros_owner;
REVOKE CREATE ON SCHEMA public FROM careeros_notify;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
