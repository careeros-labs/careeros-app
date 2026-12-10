"""Suggested boards: job links that point at an ATS board we do not read yet, for admins to add.

Nothing is fetched. admin_board_links() groups the links of every job by their first path part
and returns only boards that public jobs already point at: a board only a private capture names
would tell an admin where someone is applying. Private saves add to a board's count only when
at least p_min_people different people saved there (the app passes 10 and adds a little noise);
their titles and links never leave the function. Dismissals
are shared by the team and read and written only through the admin functions.
"""

from alembic import op

revision = "0133"
down_revision = "0132"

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
GRANT SELECT, INSERT ON board_suggestion_dismissals TO careeros_admin;

-- Every job's links, private ones included, but only through admin_board_links().
GRANT SELECT (url, apply_url, title, captured_by) ON jobs TO careeros_admin;
CREATE POLICY admin_links ON jobs FOR SELECT TO careeros_admin USING (true);

-- p_pattern: the ATS hosts we can read (made in Python from the readers, so one list).
-- prefix = scheme, host, an optional locale and the first path part: enough to name a board.
-- shortcut: the ~* scan reads every job's two links (an admin button, well inside the 60 s
-- statement timeout today); keep a links table or an index if jobs grow much.
CREATE FUNCTION admin_board_links(p_pattern text, p_min_people int)
RETURNS TABLE (prefix text, jobs bigint, public_jobs bigint, example_title text,
               example_url text)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
#variable_conflict use_column
BEGIN
  PERFORM admin_only();
  RETURN QUERY
  -- Saves count only when at least p_min_people different people saved there: a smaller number
  -- could point at one person, so it never leaves this function.
  SELECT p.prefix,
         count(DISTINCT p.id) FILTER (WHERE p.is_public)
           + CASE WHEN count(DISTINCT p.captured_by) >= p_min_people
                  THEN count(DISTINCT p.id) FILTER (WHERE NOT p.is_public) ELSE 0 END,
         count(DISTINCT p.id) FILTER (WHERE p.is_public),
         -- one public job for both: the same order picks the same row
         (array_agg(p.title ORDER BY p.link) FILTER (WHERE p.is_public))[1],
         (array_agg(p.link ORDER BY p.link) FILTER (WHERE p.is_public))[1]
    FROM (SELECT j.id, j.title, l.link, j.captured_by,
                 j.owner_workspace_id IS NULL AS is_public,
                 substring(l.link FROM '^https://[^/?#]+(?:/[a-zA-Z]{2}-[a-zA-Z]{2})?(?:/[^/?#]*)?')
                   AS prefix
            FROM jobs j CROSS JOIN LATERAL (VALUES (j.url), (j.apply_url)) AS l(link)
           WHERE l.link ~* p_pattern) p
   WHERE p.prefix IS NOT NULL
   GROUP BY p.prefix
  HAVING count(DISTINCT p.id) FILTER (WHERE p.is_public) > 0
   ORDER BY count(DISTINCT p.id) FILTER (WHERE p.is_public) DESC, p.prefix
   LIMIT 500;
END $$;

CREATE FUNCTION admin_dismiss_board(p_url text) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
  PERFORM admin_only();
  INSERT INTO board_suggestion_dismissals (url, dismissed_by) VALUES (p_url, app_user_id())
  ON CONFLICT (url) DO NOTHING;
END $$;

CREATE FUNCTION admin_dismissed_boards() RETURNS SETOF text
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
  PERFORM admin_only();
  RETURN QUERY SELECT d.url FROM board_suggestion_dismissals d;
END $$;

REVOKE ALL ON FUNCTION admin_board_links(text, int) FROM PUBLIC;
REVOKE ALL ON FUNCTION admin_dismissed_boards() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION admin_dismissed_boards() TO careeros_app;
REVOKE ALL ON FUNCTION admin_dismiss_board(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION admin_board_links(text, int) TO careeros_app;
GRANT EXECUTE ON FUNCTION admin_dismiss_board(text) TO careeros_app;
-- Postgres requires the new owner to hold CREATE on the schema; it keeps it only for the hand-over.
GRANT CREATE ON SCHEMA public TO careeros_admin;
ALTER FUNCTION admin_board_links(text, int) OWNER TO careeros_admin;
ALTER FUNCTION admin_dismiss_board(text) OWNER TO careeros_admin;
ALTER FUNCTION admin_dismissed_boards() OWNER TO careeros_admin;
REVOKE CREATE ON SCHEMA public FROM careeros_admin;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
