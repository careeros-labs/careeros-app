"""Automatic simple replies (founders only): the person turns reply types on one by one, and each
reply waits in an outbox with an Undo window before Gmail sends it.

- mail_accounts.auto_reply_types: the simple reply types the person turned on (none for every
  existing mailbox); auto_reply_hold_minutes: how long a reply waits before it is sent (10 by
  default, at least 5). The app may UPDATE only these two new columns.
- mail_outbox: one row per automatic reply, at most one per mail and one per Gmail thread. The
  reply text is sealed with the person's data key. status: held (waiting, may be undone),
  sending, sent, undone, refused (reason = a code). A reply still sending long after its claim
  (the worker stopped mid-send) stays sending: never sent again, still counted toward the cap.
  The app may add rows (held or refused) and move a held row to undone or refused, nothing else:
  row-level security checks the status before and after. Only the scheduler's role moves a row to
  sending and then to sent, through mail_reply_claim() and mail_reply_finish(); mail_replies_due()
  lists who has held replies whose time has come (ids only). All three are owned by
  careeros_notify, callable only by careeros_queue, like mail_syncs_due().
"""

from alembic import op

revision = "0219"
down_revision = "0218"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

ALTER TABLE mail_accounts
  ADD COLUMN auto_reply_types text[] NOT NULL DEFAULT '{}'
    CHECK (auto_reply_types <@ ARRAY['not_interested', 'will_review', 'ask_details']),
  ADD COLUMN auto_reply_hold_minutes int NOT NULL DEFAULT 10
    CHECK (auto_reply_hold_minutes BETWEEN 5 AND 60);
GRANT UPDATE (auto_reply_types, auto_reply_hold_minutes) ON mail_accounts TO careeros_app;

CREATE TABLE mail_outbox (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  mail_id uuid NOT NULL,
  thread_id text NOT NULL CHECK (length(thread_id) BETWEEN 1 AND 64),
  reply_type text NOT NULL CHECK (reply_type IN ('not_interested', 'will_review', 'ask_details')),
  body_enc bytea,
  status text NOT NULL CHECK (status IN ('held', 'sending', 'sent', 'undone', 'refused')),
  reason text CHECK (reason ~ '^[a-z_]{1,40}$'),
  created_at timestamptz NOT NULL DEFAULT now(),
  send_after timestamptz NOT NULL,
  decided_at timestamptz,
  sent_at timestamptz,
  gmail_message_id text CHECK (length(gmail_message_id) BETWEEN 1 AND 200),
  CHECK ((status = 'refused') = (reason IS NOT NULL)),
  CHECK ((status = 'sent') = (sent_at IS NOT NULL)),
  CHECK ((status = 'sent') = (gmail_message_id IS NOT NULL)),
  CHECK ((status = 'held') = (decided_at IS NULL)),
  CHECK (status = 'refused' OR body_enc IS NOT NULL),
  UNIQUE (workspace_id, user_id, thread_id),
  UNIQUE (workspace_id, mail_id),
  FOREIGN KEY (mail_id, workspace_id) REFERENCES mail_messages (id, workspace_id)
    ON DELETE CASCADE
);
CREATE INDEX mail_outbox_user_idx ON mail_outbox (user_id, created_at DESC, id);
CREATE INDEX mail_outbox_due_idx ON mail_outbox (send_after) WHERE status = 'held';

ALTER TABLE mail_outbox ENABLE ROW LEVEL SECURITY;
ALTER TABLE mail_outbox FORCE ROW LEVEL SECURITY;
CREATE POLICY mail_outbox_read ON mail_outbox FOR SELECT TO careeros_app
  USING (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()));
CREATE POLICY mail_outbox_add ON mail_outbox FOR INSERT TO careeros_app
  WITH CHECK (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id())
              AND status IN ('held', 'refused'));
CREATE POLICY mail_outbox_stop ON mail_outbox FOR UPDATE TO careeros_app
  USING (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id())
         AND status = 'held')
  WITH CHECK (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id())
              AND status IN ('undone', 'refused'));
GRANT SELECT, INSERT ON mail_outbox TO careeros_app;
GRANT UPDATE (status, reason, decided_at) ON mail_outbox TO careeros_app;

CREATE POLICY notify_send ON mail_outbox TO careeros_notify USING (true) WITH CHECK (true);
GRANT SELECT (id, workspace_id, user_id, status, send_after, decided_at, sent_at),
      UPDATE (status, reason, decided_at, sent_at, gmail_message_id)
  ON mail_outbox TO careeros_notify;

CREATE FUNCTION mail_replies_due()
RETURNS TABLE (workspace_id uuid, user_id uuid)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT DISTINCT o.workspace_id, o.user_id FROM mail_outbox o
  WHERE o.status = 'held' AND o.send_after <= now()
$$;
-- held and due -> sending; or refused (daily_limit) when the person already has p_cap replies
-- sending or sent in the last 24 hours. Returns the new status, or NULL when the row was not held
-- and due (undone meanwhile). One lock per person is taken first, before any row lock, so two
-- claims for one person wait in line (never lock in opposite orders) and cannot both pass the cap.
CREATE FUNCTION mail_reply_claim(p_id uuid, p_cap int)
RETURNS text
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
  v_user uuid;
  v_ws uuid;
  v_sent int;
BEGIN
  SELECT o.user_id INTO v_user FROM mail_outbox o WHERE o.id = p_id;
  IF NOT FOUND THEN
    RETURN NULL;
  END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended('mail_reply_claim:' || v_user::text, 0));
  SELECT o.workspace_id INTO v_ws FROM mail_outbox o
  WHERE o.id = p_id AND o.status = 'held' AND o.send_after <= now() FOR UPDATE;
  IF NOT FOUND THEN
    RETURN NULL;
  END IF;
  SELECT count(*) INTO v_sent FROM mail_outbox o
  WHERE o.user_id = v_user AND o.workspace_id = v_ws AND o.status IN ('sending', 'sent')
    AND o.decided_at > now() - interval '24 hours';
  IF v_sent >= p_cap THEN
    UPDATE mail_outbox SET status = 'refused', reason = 'daily_limit', decided_at = now()
    WHERE id = p_id;
    RETURN 'refused';
  END IF;
  UPDATE mail_outbox SET status = 'sending', decided_at = now() WHERE id = p_id;
  RETURN 'sending';
END
$$;
-- sending -> sent (with Gmail's id) or refused (with a reason code); nothing else.
CREATE FUNCTION mail_reply_finish(p_id uuid, p_gmail_message_id text, p_reason text)
RETURNS boolean
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  WITH done AS (
    UPDATE mail_outbox SET
      status = CASE WHEN p_gmail_message_id IS NULL THEN 'refused' ELSE 'sent' END,
      reason = CASE WHEN p_gmail_message_id IS NULL THEN p_reason END,
      sent_at = CASE WHEN p_gmail_message_id IS NULL THEN NULL ELSE now() END,
      gmail_message_id = p_gmail_message_id
    WHERE id = p_id AND status = 'sending'
    RETURNING 1
  )
  SELECT EXISTS (SELECT 1 FROM done)
$$;
REVOKE ALL ON FUNCTION mail_replies_due(), mail_reply_claim(uuid, int),
  mail_reply_finish(uuid, text, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION mail_replies_due(), mail_reply_claim(uuid, int),
  mail_reply_finish(uuid, text, text) TO careeros_queue;
-- Postgres requires the new owner to hold CREATE on the schema; it keeps it only for the hand-over.
GRANT CREATE ON SCHEMA public TO careeros_notify;
ALTER FUNCTION mail_replies_due() OWNER TO careeros_notify;
ALTER FUNCTION mail_reply_claim(uuid, int) OWNER TO careeros_notify;
ALTER FUNCTION mail_reply_finish(uuid, text, text) OWNER TO careeros_notify;
REVOKE CREATE ON SCHEMA public FROM careeros_notify;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
