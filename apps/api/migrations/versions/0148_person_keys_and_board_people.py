"""Two follow-ups from the review of #87.

1. A call's Idempotency-Key is the person's own (as 0118 did for other per-person keys): it was
   unique per workspace, so a teammate who sent the same key got a 500 instead of a new call.
2. Shared board counts (CO-PRIV-05) need 10 people other than the one looking: the viewer knows
   their own saves, so with 9 others they could work out the rest.

No data changes.
"""

from alembic import op

revision = "0148"
down_revision = "0128"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

-- calls is a small, new table (0135) and lock_timeout is 5 s, so a plain index build is safe.
-- squawk-ignore require-concurrent-index-creation
CREATE UNIQUE INDEX calls_person_idempotency_key ON calls (workspace_id, user_id, idempotency_key)
  WHERE idempotency_key IS NOT NULL;
-- squawk-ignore require-concurrent-index-deletion
DROP INDEX calls_idempotency_key;

-- careeros_admin owns the function (0133), so only it may replace it; the owner role may act as it.
GRANT CREATE ON SCHEMA public TO careeros_admin;
SET LOCAL ROLE careeros_admin;
CREATE OR REPLACE FUNCTION admin_board_links(p_pattern text, p_min_people int)
RETURNS TABLE (prefix text, jobs bigint, public_jobs bigint, example_title text,
               example_url text)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
#variable_conflict use_column
BEGIN
  PERFORM admin_only();
  RETURN QUERY
  -- Saves count only when at least p_min_people OTHER people saved there: a smaller number could
  -- point at one person, and the viewer knows their own saves, so they never make up the number.
  SELECT p.prefix,
         count(DISTINCT p.id) FILTER (WHERE p.is_public)
           + CASE WHEN count(DISTINCT p.captured_by)
                    FILTER (WHERE p.captured_by IS DISTINCT FROM app_user_id()) >= p_min_people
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
-- Back to the migration role (env.py sets it), which records the new revision.
SET LOCAL ROLE careeros_owner;
REVOKE CREATE ON SCHEMA public FROM careeros_admin;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
