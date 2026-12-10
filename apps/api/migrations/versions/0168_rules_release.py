"""CO-USR-04: a lawyer's review of a work-status rules file, recorded by a founder.

One row per review of one released file (its version and sha256 from rules/releases.json). Rows
are never changed or deleted: a later review is a new row, and the newest one for the file's
current sha256 counts. Until there is one, the app says the rules have not been reviewed by a
lawyer. Not a person's data (no workspace or user): row-level security is forced like every
table, with a read-all policy for the app and one for the founders' command. A new table: no data
is changed.
"""

from alembic import op

revision = "0168"
down_revision = "0178"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE rules_release (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  rules_file text NOT NULL CHECK (rules_file ~ '^[a-z_]{1,60}\\.json$'),
  rules_version text NOT NULL CHECK (length(rules_version) BETWEEN 1 AND 40),
  file_sha256 text NOT NULL CHECK (file_sha256 ~ '^[0-9a-f]{64}$'),
  reviewer text NOT NULL CHECK (length(reviewer) BETWEEN 1 AND 200),
  legal_review_state text NOT NULL CHECK (legal_review_state IN ('reviewed', 'changes_needed')),
  note text CHECK (length(note) <= 2000),
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX rules_release_file_idx ON rules_release (rules_file, file_sha256, created_at);

-- Never overwritten or wiped, also not by mistake by the owner role the founders' command uses.
-- Kept from mistakes, not from the owner: the owner can still disable a trigger on purpose.
CREATE FUNCTION rules_release_keep() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'rules_release rows are never changed or deleted; add a new review';
END
$$;
CREATE TRIGGER rules_release_keep BEFORE UPDATE OR DELETE ON rules_release
  FOR EACH ROW EXECUTE FUNCTION rules_release_keep();
CREATE TRIGGER rules_release_keep_all BEFORE TRUNCATE ON rules_release
  FOR EACH STATEMENT EXECUTE FUNCTION rules_release_keep();

ALTER TABLE rules_release ENABLE ROW LEVEL SECURITY;
ALTER TABLE rules_release FORCE ROW LEVEL SECURITY;
-- Shared, not a person's: the app reads every row; the founders' command (as the owner) adds rows.
CREATE POLICY app_read ON rules_release FOR SELECT TO careeros_app USING (true);
CREATE POLICY founders ON rules_release TO careeros_owner USING (true) WITH CHECK (true);
GRANT SELECT ON rules_release TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
