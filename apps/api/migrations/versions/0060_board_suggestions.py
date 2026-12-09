"""Suggested boards: job links that point at an ATS board we do not read yet, for admins to add.

Nothing is fetched. admin_board_links() groups the links of every job (public and private) by
their first path part and returns counts only; a private job's title or link never leaves the
function. Admins can dismiss a suggestion; the dismissal is shared by the whole team.
"""

from alembic import op

revision = "0060"
down_revision = "0036"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE board_suggestion_dismissals (
  url text PRIMARY KEY CHECK (length(url) <= 500),
  dismissed_by uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  dismissed_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX board_suggestion_dismissals_by_idx ON board_suggestion_dismissals (dismissed_by);
ALTER TABLE board_suggestion_dismissals ENABLE ROW LEVEL SECURITY;
ALTER TABLE board_suggestion_dismissals FORCE ROW LEVEL SECURITY;
CREATE POLICY admin_all ON board_suggestion_dismissals TO careeros_admin
  USING (true) WITH CHECK (true);
-- Shared team data (board links only): the app may read which links were dismissed.
CREATE POLICY app_read ON board_suggestion_dismissals FOR SELECT TO careeros_app USING (true);
GRANT SELECT (url) ON board_suggestion_dismissals TO careeros_app;
GRANT SELECT, INSERT ON board_suggestion_dismissals TO careeros_admin;

-- Every job's links, private ones included, but only through admin_board_links().
GRANT SELECT (url, apply_url, title) ON jobs TO careeros_admin;
CREATE POLICY admin_links ON jobs FOR SELECT TO careeros_admin USING (true);

-- p_pattern: the ATS hosts we can read (made in Python from the readers, so one list).
-- prefix = scheme, host, an optional locale and the first path part: enough to name a board.
CREATE FUNCTION admin_board_links(p_pattern text)
RETURNS TABLE (prefix text, jobs bigint, public_jobs bigint, example_title text,
               example_url text)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
#variable_conflict use_column
BEGIN
  PERFORM admin_only();
  RETURN QUERY
  SELECT p.prefix, count(DISTINCT p.id), count(DISTINCT p.id) FILTER (WHERE p.is_public),
         -- one public job for both: the same order picks the same row
         (array_agg(p.title ORDER BY p.link) FILTER (WHERE p.is_public))[1],
         (array_agg(p.link ORDER BY p.link) FILTER (WHERE p.is_public))[1]
    FROM (SELECT j.id, j.title, l.link, j.owner_workspace_id IS NULL AS is_public,
                 substring(l.link FROM '^https://[^/?#]+(?:/[a-zA-Z]{2}-[a-zA-Z]{2})?(?:/[^/?#]*)?')
                   AS prefix
            FROM jobs j CROSS JOIN LATERAL (VALUES (j.url), (j.apply_url)) AS l(link)
           WHERE l.link ~* p_pattern) p
   WHERE p.prefix IS NOT NULL
   GROUP BY p.prefix
   ORDER BY count(DISTINCT p.id) DESC, p.prefix
   LIMIT 500;
END $$;

CREATE FUNCTION admin_dismiss_board(p_url text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
  PERFORM admin_only();
  INSERT INTO board_suggestion_dismissals (url, dismissed_by) VALUES (p_url, app_user_id())
  ON CONFLICT (url) DO NOTHING;
END $$;

REVOKE ALL ON FUNCTION admin_board_links(text) FROM PUBLIC;
REVOKE ALL ON FUNCTION admin_dismiss_board(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION admin_board_links(text) TO careeros_app;
GRANT EXECUTE ON FUNCTION admin_dismiss_board(text) TO careeros_app;
-- Postgres requires the new owner to hold CREATE on the schema; it keeps it only for the hand-over.
GRANT CREATE ON SCHEMA public TO careeros_admin;
ALTER FUNCTION admin_board_links(text) OWNER TO careeros_admin;
ALTER FUNCTION admin_dismiss_board(text) OWNER TO careeros_admin;
REVOKE CREATE ON SCHEMA public FROM careeros_admin;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
