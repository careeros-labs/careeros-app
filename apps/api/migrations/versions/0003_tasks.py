"""Background work: the task queue and the scheduler's leader lease.

Workers claim tasks as careeros_queue, which can touch these two tables and nothing else. The task's
real work then runs as careeros_app inside the task's workspace, under normal row-level security.
Before an outside action (send a mail, submit a form) a handler asks task_lease_is_current(), so a
worker that lost its lease never acts twice.
"""

from alembic import op

revision = "0003"
down_revision = "0002"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE tasks (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  kind text NOT NULL,
  key text NOT NULL,
  workspace_id uuid REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid REFERENCES users ON DELETE CASCADE,
  payload jsonb NOT NULL DEFAULT '{}',
  state text NOT NULL DEFAULT 'ready' CHECK (state IN ('ready', 'running', 'dead')),
  due_at timestamptz NOT NULL DEFAULT now(),
  lease_until timestamptz,
  lease_token bigint NOT NULL DEFAULT 0,
  worker_id text,
  attempts int NOT NULL DEFAULT 0,
  max_attempts int NOT NULL DEFAULT 8 CHECK (max_attempts > 0),
  last_error text CHECK (length(last_error) <= 500),
  created_at timestamptz NOT NULL DEFAULT now()
);
-- The same job is queued once at a time; finished tasks are deleted, dead ones stay for replay.
CREATE UNIQUE INDEX tasks_kind_key_idx ON tasks (kind, key) WHERE state <> 'dead';
CREATE INDEX tasks_due_idx ON tasks (kind, due_at) WHERE state IN ('ready', 'running');
CREATE INDEX tasks_workspace_id_idx ON tasks (workspace_id) WHERE workspace_id IS NOT NULL;
ALTER TABLE tasks SET (autovacuum_vacuum_scale_factor = 0.01,
                       autovacuum_analyze_scale_factor = 0.02);

CREATE TABLE leader_leases (
  name text PRIMARY KEY,
  holder text NOT NULL,
  lease_until timestamptz NOT NULL,
  token bigint NOT NULL
);

ALTER TABLE tasks ENABLE ROW LEVEL SECURITY;
ALTER TABLE tasks FORCE ROW LEVEL SECURITY;
ALTER TABLE leader_leases ENABLE ROW LEVEL SECURITY;
ALTER TABLE leader_leases FORCE ROW LEVEL SECURITY;
CREATE POLICY queue_all ON tasks TO careeros_queue USING (true) WITH CHECK (true);
CREATE POLICY queue_all ON leader_leases TO careeros_queue USING (true) WITH CHECK (true);

GRANT SELECT, INSERT, UPDATE, DELETE ON tasks, leader_leases TO careeros_queue;

-- Handlers run as careeros_app, which cannot read tasks. This one question is all they may ask.
CREATE POLICY fence_read ON tasks FOR SELECT TO careeros_fence USING (true);
GRANT SELECT ON tasks TO careeros_fence;
CREATE FUNCTION task_lease_is_current(p_id bigint, p_token bigint) RETURNS boolean
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  -- clock_timestamp(), not now(): now() is the start of the transaction, too early in a long one.
  SELECT EXISTS (SELECT 1 FROM tasks WHERE id = p_id AND lease_token = p_token
                 AND state = 'running' AND lease_until > clock_timestamp())
$$;
REVOKE ALL ON FUNCTION task_lease_is_current(bigint, bigint) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION task_lease_is_current(bigint, bigint) TO careeros_app;
-- Postgres requires the new owner to hold CREATE on the schema; it keeps it only for the hand-over.
GRANT CREATE ON SCHEMA public TO careeros_fence;
ALTER FUNCTION task_lease_is_current(bigint, bigint) OWNER TO careeros_fence;
REVOKE CREATE ON SCHEMA public FROM careeros_fence;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
