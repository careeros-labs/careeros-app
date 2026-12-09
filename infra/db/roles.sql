-- Cluster-wide roles for CareerOS. Run once per Postgres server as a superuser (make db does this).
-- Idempotent. Roles have no passwords here: local dev and CI use trust auth; production sets passwords
-- from the secret store. Master list: architecture book, Data §5; checked by tests/architecture/test_roles.py.
DO $$
DECLARE
  r text;
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'careeros_owner') THEN
    CREATE ROLE careeros_owner NOLOGIN;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'careeros_migrator') THEN
    CREATE ROLE careeros_migrator LOGIN IN ROLE careeros_owner;
  END IF;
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
  ALTER ROLE careeros_migrator NOSUPERUSER NOBYPASSRLS;
END
$$;
