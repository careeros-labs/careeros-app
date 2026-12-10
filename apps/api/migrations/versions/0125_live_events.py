"""Live events for open pages (GET /api/v1/live): what changed, by ids and counts only.

The code that changes data writes a row in the same transaction (seq empty). One relay process
(careeros_relay) then numbers committed rows in commit order and sends NOTIFY careeros_events; API
processes read rows with a bigger seq for the people they hold open. seq, not the row's id, is the
stream position: an id follows the insert time, so a row that commits late could be skipped.
Rows are kept 7 days for replay; history lives in action_events, never here.
seq is one counter for everybody, so the gaps between a person's own ids show roughly how many
events all people get; accepted for now (no one's ids or content can be read from it).
"""

from alembic import op

revision = "0125"
down_revision = "0120"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE SEQUENCE live_events_seq;

CREATE TABLE live_events (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  seq bigint UNIQUE,
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  type text NOT NULL CHECK (length(type) BETWEEN 1 AND 64),
  data jsonb NOT NULL DEFAULT '{}' CHECK (octet_length(data::text) <= 8000),
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX live_events_person_idx ON live_events (user_id, seq) WHERE seq IS NOT NULL;
CREATE INDEX live_events_waiting_idx ON live_events (id) WHERE seq IS NULL;
CREATE INDEX live_events_created_idx ON live_events (created_at);

ALTER TABLE live_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE live_events FORCE ROW LEVEL SECURITY;
-- The person's own events only, never a teammate's in a shared workspace.
CREATE POLICY person_only ON live_events TO careeros_app
  USING (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()));
CREATE POLICY relay_all ON live_events TO careeros_relay USING (true) WITH CHECK (true);

GRANT SELECT, INSERT ON live_events TO careeros_app;
GRANT SELECT, DELETE ON live_events TO careeros_relay;
GRANT UPDATE (seq) ON live_events TO careeros_relay;
GRANT USAGE ON SEQUENCE live_events_seq TO careeros_relay;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
