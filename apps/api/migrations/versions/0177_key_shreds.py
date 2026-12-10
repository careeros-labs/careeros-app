"""Every shredded person key is written down, so a restore can shred it again (CO-PRIV-04).

The person keys (user_keys rows) leave the main backup and go to a keys file of their own, kept 7
days (infra/backup.sh). A restore puts back a main file and the newest keys file; a key shredded
after that keys file was made would come back with it. key_shreds lists every shredded person, in
the main backup, so infra/restore-keys.sh shreds those keys again before the app starts
(docs/decisions/keys-out-of-backups.md).

- No foreign key to users: the account erase deletes the person (user_keys cascades), and the
  record must outlive exactly that. It holds no personal data: an id and a time.
- Append-only for the app: it may write its own record, never read, change or remove one.
- The keys shredded before this migration are copied in. user_keys forces row security, so the
  migration role would see none of them: row security is off for this transaction only.
"""

from alembic import op

revision = "0177"
down_revision = "0146"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE key_shreds (
  user_id uuid PRIMARY KEY,
  shredded_at timestamptz NOT NULL DEFAULT now()
);

-- The migration role sees no rows of a FORCEd table, so the copy would find nothing. The copy
-- runs before key_shreds gets row security of its own, for the same reason.
ALTER TABLE user_keys NO FORCE ROW LEVEL SECURITY;
INSERT INTO key_shreds (user_id, shredded_at)
  SELECT user_id, destroyed_at FROM user_keys WHERE destroyed_at IS NOT NULL;
ALTER TABLE user_keys FORCE ROW LEVEL SECURITY;

ALTER TABLE key_shreds ENABLE ROW LEVEL SECURITY;
ALTER TABLE key_shreds FORCE ROW LEVEL SECURITY;
CREATE POLICY key_shreds_self ON key_shreds FOR INSERT TO careeros_app
  WITH CHECK (user_id = (SELECT app_user_id()));
GRANT INSERT ON key_shreds TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
