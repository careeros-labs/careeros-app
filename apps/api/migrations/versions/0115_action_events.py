"""What a person did with jobs, kept for good (book architecture/data.md `action_events`; CO-FIT-04,
CO-EVAL-03), and the start of their previous jobs-list visit (CO-SRCH-09).

action_events is append-only: the app may read and add its own person's rows, never change or
delete them; they go only with the account (ON DELETE CASCADE from users and workspaces).
job_id and application_id have no foreign key on purpose: the history stays when a job or an
application is removed.

users.previous_feed_visit_at sits next to last_feed_visit_at, so "New since your last visit"
compares with the visit before this one and the marks stay while the person looks.
"""

from alembic import op

revision = "0115"
down_revision = "0114"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE action_events (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  actor text NOT NULL DEFAULT 'user'
    CHECK (actor IN ('user', 'system', 'support') OR actor ~ '^agent:[A-Za-z0-9_.-]{1,64}$'),
  type text NOT NULL CHECK (type IN ('job.impression', 'job.open', 'job.save', 'job.pass',
                                     'app.applied', 'app.reply', 'interview.scheduled')),
  job_id uuid,
  application_id uuid,
  data jsonb NOT NULL DEFAULT '{}' CHECK (octet_length(data::text) <= 1000),
  occurred_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX action_events_person_idx ON action_events (workspace_id, user_id, occurred_at);

ALTER TABLE action_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE action_events FORCE ROW LEVEL SECURITY;
CREATE POLICY action_events_self ON action_events
  USING (workspace_id = (SELECT app_workspace_id()) AND user_id = (SELECT app_user_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()) AND user_id = (SELECT app_user_id()));

GRANT SELECT, INSERT ON action_events TO careeros_app;

ALTER TABLE users ADD COLUMN previous_feed_visit_at timestamptz;
GRANT UPDATE (previous_feed_visit_at) ON users TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
