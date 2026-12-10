-- Database roles for CareerOS. Run once per Postgres server as a superuser (`make db` does it).
-- Safe to run again. No passwords here: local dev and CI use trust auth, production sets them from
-- the secret store. Checked by apps/api/tests/platform/test_roles.py.
DO $$
DECLARE
  r text;
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'careeros_owner') THEN
    CREATE ROLE careeros_owner NOLOGIN;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'careeros_auth') THEN
    CREATE ROLE careeros_auth NOLOGIN;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'careeros_fence') THEN
    CREATE ROLE careeros_fence NOLOGIN;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'careeros_notify') THEN
    CREATE ROLE careeros_notify NOLOGIN;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'careeros_keys') THEN
    CREATE ROLE careeros_keys NOLOGIN;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'careeros_limits') THEN
    CREATE ROLE careeros_limits NOLOGIN;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'careeros_admin') THEN
    CREATE ROLE careeros_admin NOLOGIN;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'careeros_legal') THEN
    CREATE ROLE careeros_legal NOLOGIN;
  END IF;
  -- Owns question_map_shared() only: counts of people (10 or more), never a person's row.
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'careeros_pooled') THEN
    CREATE ROLE careeros_pooled NOLOGIN;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'careeros_migrator') THEN
    CREATE ROLE careeros_migrator LOGIN;
  END IF;
  -- SET ROLE only, no inherited rights: the migrator reads nothing until it switches role.
  GRANT careeros_owner TO careeros_migrator WITH INHERIT FALSE, SET TRUE;
  GRANT careeros_auth TO careeros_owner WITH INHERIT FALSE, SET TRUE;
  GRANT careeros_fence TO careeros_owner WITH INHERIT FALSE, SET TRUE;
  GRANT careeros_notify TO careeros_owner WITH INHERIT FALSE, SET TRUE;
  GRANT careeros_keys TO careeros_owner WITH INHERIT FALSE, SET TRUE;
  GRANT careeros_limits TO careeros_owner WITH INHERIT FALSE, SET TRUE;
  GRANT careeros_admin TO careeros_owner WITH INHERIT FALSE, SET TRUE;
  GRANT careeros_legal TO careeros_owner WITH INHERIT FALSE, SET TRUE;
  GRANT careeros_pooled TO careeros_owner WITH INHERIT FALSE, SET TRUE;
  FOREACH r IN ARRAY ARRAY['careeros_app', 'careeros_queue', 'careeros_ingest',
                           'careeros_relay', 'careeros_matcher'] LOOP
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
      EXECUTE format('CREATE ROLE %I LOGIN', r);
    END IF;
    EXECUTE format('ALTER ROLE %I NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE', r);
    EXECUTE format('ALTER ROLE %I SET statement_timeout = %L', r, '15s');
    EXECUTE format('ALTER ROLE %I SET idle_in_transaction_session_timeout = %L', r, '30s');
  END LOOP;
  ALTER ROLE careeros_owner NOSUPERUSER NOBYPASSRLS;
  ALTER ROLE careeros_auth NOSUPERUSER NOBYPASSRLS;
  ALTER ROLE careeros_fence NOSUPERUSER NOBYPASSRLS;
  ALTER ROLE careeros_notify NOSUPERUSER NOBYPASSRLS;
  ALTER ROLE careeros_keys NOSUPERUSER NOBYPASSRLS;
  ALTER ROLE careeros_limits NOSUPERUSER NOBYPASSRLS;
  ALTER ROLE careeros_admin NOSUPERUSER NOBYPASSRLS;
  ALTER ROLE careeros_legal NOSUPERUSER NOBYPASSRLS;
  ALTER ROLE careeros_pooled NOSUPERUSER NOBYPASSRLS;
  ALTER ROLE careeros_migrator NOSUPERUSER NOBYPASSRLS;
END
$$;
