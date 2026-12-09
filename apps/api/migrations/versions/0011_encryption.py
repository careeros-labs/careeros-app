"""Encryption at rest: a data key per person, sealed resumes and work status.

`user_keys` holds each person's data key, wrapped by the master key that only the app holds. New
resume files and text, and the value of `pref.work_status`, are stored sealed (`*_enc`); the plain
columns stay NULL for them. Rows written before this stay readable until
`worker_main encrypt-existing` seals them: SQL has no key, so a migration cannot. Nothing is
dropped.

The app gets only what it needs: shredding (never replacing) its own key, sealing plain rows (never
un-sealing), and deleting the two work-status facts when consent is withdrawn. `careeros_keys`, a
role nobody logs in as, owns two functions that look across workspaces but return only IDs.
"""

from alembic import op

revision = "0011"
down_revision = "0010"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE user_keys (
  user_id uuid PRIMARY KEY REFERENCES users ON DELETE CASCADE,
  dek_wrapped bytea,
  kek_id text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  destroyed_at timestamptz,
  CHECK ((dek_wrapped IS NULL) = (destroyed_at IS NOT NULL))
);
ALTER TABLE user_keys ENABLE ROW LEVEL SECURITY;
ALTER TABLE user_keys FORCE ROW LEVEL SECURITY;
CREATE POLICY user_keys_self ON user_keys
  USING (user_id = (SELECT app_user_id()))
  WITH CHECK (user_id = (SELECT app_user_id()));
CREATE POLICY app_shred_only ON user_keys AS RESTRICTIVE FOR UPDATE TO careeros_app
  USING (true) WITH CHECK (dek_wrapped IS NULL);
GRANT SELECT, INSERT ON user_keys TO careeros_app;
GRANT UPDATE (dek_wrapped, destroyed_at) ON user_keys TO careeros_app;

-- body/text stay for rows from before; new rows fill only the sealed columns. The only reader of
-- body/text is this app, changed in the same release; NULL (not ciphertext) there fails loudly.
ALTER TABLE resumes ADD COLUMN body_enc bytea, ADD COLUMN text_enc bytea;
-- squawk-ignore ban-drop-not-null
ALTER TABLE resumes ALTER COLUMN body DROP NOT NULL, ALTER COLUMN text DROP NOT NULL;
ALTER TABLE resumes ADD CONSTRAINT resumes_plain_or_sealed
  CHECK ((body IS NULL) = (body_enc IS NOT NULL) AND (text IS NULL) = (text_enc IS NOT NULL))
  NOT VALID;
COMMENT ON COLUMN resumes.sha256 IS
  'Same-file check: HMAC-SHA256 keyed from the uploader''s data key; plain SHA-256 on old rows';
CREATE POLICY app_seal_only ON resumes AS RESTRICTIVE FOR UPDATE TO careeros_app
  USING (body_enc IS NULL) WITH CHECK (body_enc IS NOT NULL);
GRANT UPDATE (body, text, body_enc, text_enc, sha256) ON resumes TO careeros_app;

ALTER TABLE profile_facts ADD COLUMN value_enc bytea;
ALTER TABLE profile_facts ADD CONSTRAINT profile_facts_sealed_value_is_null
  CHECK (value_enc IS NULL OR value = 'null'::jsonb) NOT VALID;
CREATE POLICY app_seal_only ON profile_facts AS RESTRICTIVE FOR UPDATE TO careeros_app
  USING (value_enc IS NULL) WITH CHECK (value_enc IS NOT NULL);
CREATE POLICY app_forget_work_status ON profile_facts AS RESTRICTIVE FOR DELETE TO careeros_app
  USING (key IN ('pref.work_status', 'pref.work_status_consent'));
GRANT UPDATE (value, value_enc) ON profile_facts TO careeros_app;
GRANT DELETE ON profile_facts TO careeros_app;

CREATE POLICY keys_read ON user_keys FOR SELECT TO careeros_keys USING (true);
CREATE POLICY keys_read ON resumes FOR SELECT TO careeros_keys USING (true);
CREATE POLICY keys_read ON profiles FOR SELECT TO careeros_keys USING (true);
CREATE POLICY keys_read ON profile_facts FOR SELECT TO careeros_keys USING (true);
GRANT SELECT (kek_id, dek_wrapped) ON user_keys TO careeros_keys;
GRANT SELECT (workspace_id, user_id, body_enc) ON resumes TO careeros_keys;
GRANT SELECT (id, workspace_id, user_id) ON profiles TO careeros_keys;
GRANT SELECT (profile_id, key, value, value_enc) ON profile_facts TO careeros_keys;

-- Which master keys locked the stored data keys: the app refuses to start with another one.
CREATE FUNCTION data_key_kek_ids() RETURNS TABLE (kek_id text)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT DISTINCT k.kek_id FROM user_keys k WHERE k.dek_wrapped IS NOT NULL
$$;
-- Who still has plain rows from before encryption: encrypt-existing seals them person by person.
CREATE FUNCTION plaintext_owners() RETURNS TABLE (workspace_id uuid, user_id uuid)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT r.workspace_id, r.user_id FROM resumes r WHERE r.body_enc IS NULL
  UNION
  SELECT p.workspace_id, p.user_id FROM profile_facts f JOIN profiles p ON p.id = f.profile_id
  WHERE f.key = 'pref.work_status' AND f.value_enc IS NULL AND f.value <> 'null'::jsonb
$$;
REVOKE ALL ON FUNCTION data_key_kek_ids(), plaintext_owners() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION data_key_kek_ids(), plaintext_owners() TO careeros_app;
-- Postgres requires the new owner to hold CREATE on the schema; it keeps it only for the hand-over.
GRANT CREATE ON SCHEMA public TO careeros_keys;
ALTER FUNCTION data_key_kek_ids() OWNER TO careeros_keys;
ALTER FUNCTION plaintext_owners() OWNER TO careeros_keys;
REVOKE CREATE ON SCHEMA public FROM careeros_keys;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
