"""CO-APP-14 shared question map. A person confirms that a form question (ATS, field path, an
8-hex hash of its words) takes one of their answer KEYS; the value itself is never stored here.

question_confirmations is the person's own (row-level security: workspace and person). Nobody reads
another person's rows: question_map_shared() returns only mappings that at least 10 different
people confirmed (insights.pooled.MIN_PEOPLE), with no user ids, through a SECURITY DEFINER
function owned by careeros_pooled (a NOLOGIN role in infra/db/roles.sql), which may read the rows
for this count only. A person who turned "Help others fill forms" off
(users.settings share_fill_keys = false) is never counted. New tables and a function: no data is
changed.
"""

from alembic import op

revision = "0175"
down_revision = "0177"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE question_confirmations (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  ats text NOT NULL CHECK (ats IN ('greenhouse', 'lever', 'workday')),
  field_path text NOT NULL CHECK (length(field_path) <= 200),
  question_hash text NOT NULL CHECK (question_hash ~ '^[0-9a-f]{8}$'),
  answer_key text NOT NULL CHECK (answer_key ~ '^[A-Za-z][A-Za-z0-9_]{0,59}$'),
  confirmed_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (workspace_id, user_id, ats, field_path, question_hash)
);
CREATE INDEX question_confirmations_question_idx
  ON question_confirmations (ats, field_path, question_hash);
CREATE INDEX question_confirmations_user_idx ON question_confirmations (user_id);

ALTER TABLE question_confirmations ENABLE ROW LEVEL SECURITY;
ALTER TABLE question_confirmations FORCE ROW LEVEL SECURITY;
CREATE POLICY question_confirmations_ws ON question_confirmations
  USING (workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()));
CREATE POLICY person_only ON question_confirmations AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));
-- Only for question_map_shared() below, which runs as careeros_pooled and returns counts, no ids.
CREATE POLICY pooled_count ON question_confirmations FOR SELECT TO careeros_pooled USING (true);
GRANT SELECT ON question_confirmations TO careeros_pooled;
-- Only each person's id and settings (the sharing switch), for the same count.
CREATE POLICY pooled_sharing ON users FOR SELECT TO careeros_pooled USING (true);
GRANT SELECT (id, settings) ON users TO careeros_pooled;

GRANT SELECT, INSERT, DELETE ON question_confirmations TO careeros_app;
GRANT UPDATE (answer_key, confirmed_at) ON question_confirmations TO careeros_app;

-- CO-PRIV-05: the caller passes pooled.MIN_PEOPLE; below 10 it gets nothing at all.
CREATE FUNCTION question_map_shared(p_ats text, p_min_people int)
  RETURNS TABLE (field_path text, question_hash text, answer_key text, people bigint)
  LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    SELECT c.field_path, c.question_hash, c.answer_key, count(DISTINCT c.user_id)
    FROM question_confirmations c JOIN users u ON u.id = c.user_id
    WHERE c.ats = p_ats AND p_min_people >= 10
      -- "Help others fill forms" (on unless exactly false): off is never counted. No cast, so an
      -- odd value in one person's settings can never break the map for everyone.
      AND (u.settings->'share_fill_keys') IS DISTINCT FROM 'false'::jsonb
      -- Never a legal or EEO answer key from other people (profile/answers.py KEYS, legal flag;
      -- tests/fill_map checks this list against it), whoever calls this.
      AND left(c.answer_key, 4) <> 'eeo_'
      AND c.answer_key NOT IN ('authorized_to_work', 'sponsorship', 'sponsorship_now',
                               'sponsorship_future', 'us_citizen', 'over_18', 'security_clearance')
    GROUP BY c.field_path, c.question_hash, c.answer_key
    HAVING count(DISTINCT c.user_id) >= p_min_people
$$;
REVOKE ALL ON FUNCTION question_map_shared(text, int) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION question_map_shared(text, int) TO careeros_app;
-- Owned by the narrow role, like rate_hit() by careeros_limits (CREATE only for this moment).
GRANT CREATE ON SCHEMA public TO careeros_pooled;
ALTER FUNCTION question_map_shared(text, int) OWNER TO careeros_pooled;
REVOKE CREATE ON SCHEMA public FROM careeros_pooled;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
