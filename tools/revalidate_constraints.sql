-- Read-only check of every foreign key, for the owner to run on his own database when he chooses.
-- Why: migrations run as careeros_owner, which row security still applies to. On a table with
-- FORCE ROW LEVEL SECURITY that role sees no rows, so a foreign key validated in a migration
-- (VALIDATE CONSTRAINT, or ADD CONSTRAINT without NOT VALID) was checked against no rows and
-- marked valid without looking. CHECK constraints are not affected (Postgres reads the table
-- itself for them). See docs/reports/migration-blind-checks.md.
--
-- Run it as a superuser (or a BYPASSRLS role), so row security hides nothing; it stops at once
-- otherwise, because every count would read 0. Run it off-peak: each count reads a whole table.
--   psql -X -v ON_ERROR_STOP=1 -d careeros -f tools/revalidate_constraints.sql
-- It prints counts only, never row contents, and changes nothing: the transaction is read-only
-- (any write would fail) and is rolled back at the end.
--
-- Output: one line per foreign key with its broken_rows (rows whose key columns are all filled
-- but point at no parent row), then the keys still marked NOT VALID. Every broken_rows should
-- be 0. A row above 0 is a link a migration let through; fix the data before trusting the key.

BEGIN READ ONLY;
-- One statement counts every key; it stops after 10 minutes, and waits at most 5 s for a lock.
SET LOCAL statement_timeout = '10min';
SET LOCAL lock_timeout = '5s';

DO $$
BEGIN
  IF NOT (SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user) THEN
    RAISE EXCEPTION 'run as a superuser or a BYPASSRLS role, or every count reads 0';
  END IF;
END $$;

-- revalidate: foreign keys
SELECT * FROM (
SELECT
  c.conrelid::regclass AS child_table,
  c.conname AS constraint_name,
  (xpath('/row/n/text()', query_to_xml(format(
    'SELECT count(*) AS n FROM ONLY %s ch WHERE %s AND NOT EXISTS '
    '(SELECT 1 FROM ONLY %s pa WHERE %s)',
    c.conrelid::regclass,
    (SELECT string_agg(format('ch.%I IS NOT NULL', a.attname), ' AND ')
       FROM unnest(c.conkey) AS k(attnum)
       JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = k.attnum),
    c.confrelid::regclass,
    (SELECT string_agg(format('pa.%I = ch.%I', pa.attname, ch.attname), ' AND ')
       FROM unnest(c.confkey, c.conkey) AS k(parent_num, child_num)
       JOIN pg_attribute pa ON pa.attrelid = c.confrelid AND pa.attnum = k.parent_num
       JOIN pg_attribute ch ON ch.attrelid = c.conrelid AND ch.attnum = k.child_num)
  ), false, true, '')))[1]::text::bigint AS broken_rows
FROM pg_constraint c
JOIN pg_namespace n ON n.oid = c.connamespace
WHERE c.contype = 'f' AND n.nspname NOT IN ('pg_catalog', 'information_schema')
) AS links
ORDER BY broken_rows DESC, child_table::text, constraint_name;

-- revalidate: constraints still NOT VALID
SELECT c.conrelid::regclass AS table_name, c.conname AS constraint_name, c.contype AS kind
FROM pg_constraint c
JOIN pg_namespace n ON n.oid = c.connamespace
WHERE NOT c.convalidated AND n.nspname NOT IN ('pg_catalog', 'information_schema')
ORDER BY 1, 2;

ROLLBACK;
