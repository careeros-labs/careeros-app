"""Contact support (CO-HELP-03 v1): a person's question becomes a ticket, with replies from them
and from the team. A person's own rows only, also in a shared workspace (person_only, as in 0118).
Rows go with the account.

The app may never write a team reply: from_team is left out of its INSERT grant. The team answers
with the founders' commands, which act as careeros_owner (like the legal-log export). The owner
sees every ticket and the email of a person who has one, nothing else of users; each look writes
a 'staff' row to the legal log first, so the owner may add those rows and only those.
"""

from alembic import op

revision = "0129"
down_revision = "0127"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE support_tickets (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  question text NOT NULL CHECK (length(question) BETWEEN 1 AND 5000),
  page text CHECK (page ~ '^/[^/]' AND length(page) <= 300),
  record_ids uuid[] NOT NULL DEFAULT '{}' CHECK (cardinality(record_ids) <= 10),
  state text NOT NULL DEFAULT 'open'
    CHECK (state IN ('open', 'waiting_on_team', 'waiting_on_user', 'solved')),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (id, user_id)
);
CREATE INDEX support_tickets_person_idx ON support_tickets (workspace_id, user_id, created_at);
CREATE INDEX support_tickets_state_idx ON support_tickets (state, updated_at);

CREATE TABLE support_ticket_replies (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  ticket_id uuid NOT NULL,
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  from_team boolean NOT NULL DEFAULT false,
  body text NOT NULL CHECK (length(body) BETWEEN 1 AND 5000),
  created_at timestamptz NOT NULL DEFAULT now(),
  -- Foreign keys ignore row-level security: this pair keeps a reply on its own person's ticket.
  FOREIGN KEY (ticket_id, user_id) REFERENCES support_tickets (id, user_id) ON DELETE CASCADE
);
CREATE INDEX support_ticket_replies_ticket_idx ON support_ticket_replies (ticket_id, created_at);
CREATE INDEX support_ticket_replies_person_idx ON support_ticket_replies (user_id);

ALTER TABLE support_tickets ENABLE ROW LEVEL SECURITY;
ALTER TABLE support_tickets FORCE ROW LEVEL SECURITY;
CREATE POLICY support_tickets_self ON support_tickets TO careeros_app
  USING (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()));
CREATE POLICY person_only ON support_tickets AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));
CREATE POLICY support_team ON support_tickets TO careeros_owner USING (true) WITH CHECK (true);

ALTER TABLE support_ticket_replies ENABLE ROW LEVEL SECURITY;
ALTER TABLE support_ticket_replies FORCE ROW LEVEL SECURITY;
CREATE POLICY support_ticket_replies_self ON support_ticket_replies TO careeros_app
  USING (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()));
CREATE POLICY person_only ON support_ticket_replies AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));
CREATE POLICY support_team ON support_ticket_replies TO careeros_owner
  USING (true) WITH CHECK (true);

GRANT SELECT ON support_tickets, support_ticket_replies TO careeros_app;
GRANT INSERT (id, workspace_id, user_id, question, page, record_ids) ON support_tickets
  TO careeros_app;
GRANT UPDATE (state, updated_at) ON support_tickets TO careeros_app;
GRANT INSERT (id, ticket_id, workspace_id, user_id, body) ON support_ticket_replies TO careeros_app;

CREATE POLICY support_team ON users FOR SELECT TO careeros_owner
  USING (EXISTS (SELECT 1 FROM support_tickets t WHERE t.user_id = users.id));
CREATE POLICY legal_log_staff ON legal.legal_log FOR INSERT TO careeros_owner
  WITH CHECK (actor_kind = 'staff');
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
