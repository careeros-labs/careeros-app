"""Personal rows are the person's own, also in a workspace with several members (the book's two
9 Dec open items, plan/current.md). Row-level security on these tables checked only the workspace,
so in a team workspace "Download everything" would hold teammates' rows, and reading a teammate's
sealed row (sealed with their key, which only they may read) failed with 500.

Each table gets a RESTRICTIVE policy for careeros_app: the row's user is the signed-in person. It
is ANDed with the existing workspace policy, so every read and write, now and later, sees only the
person's own rows. Tables without a user column follow their parent row. Other roles keep their
own policies; background tasks for a person run in that person's scope. Nothing is shared in a team
workspace for now (a team vendor list is a later product decision); captured jobs stay per
workspace.

"One per workspace" rules on these rows become "one per person", or a teammate's hidden row would
block the same job, resume file, default profile, Fast lane search or vendor name. No data changes.
"""

from alembic import op

revision = "0118"
down_revision = "0117"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE POLICY person_only ON profiles AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));
CREATE POLICY person_only ON resumes AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));
CREATE POLICY person_only ON applications AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));
CREATE POLICY person_only ON saved_searches AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));
CREATE POLICY person_only ON unsubscribe_tokens AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));
CREATE POLICY person_only ON interview_rounds AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));
CREATE POLICY person_only ON rtr_records AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));
CREATE POLICY person_only ON vendor_records AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));
CREATE POLICY person_only ON offers AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));
CREATE POLICY person_only ON contracts AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));
CREATE POLICY person_only ON contract_extensions AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));
CREATE POLICY person_only ON invoices AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));
CREATE POLICY person_only ON documents AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));
CREATE POLICY person_only ON document_changes AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));
CREATE POLICY person_only ON tailor_runs AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));
CREATE POLICY person_only ON autopilot_settings AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));
CREATE POLICY person_only ON autopilot_runs AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));
CREATE POLICY person_only ON timesheets AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));
CREATE POLICY person_only ON mail_job_sources AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));
CREATE POLICY person_only ON profile_facts AS RESTRICTIVE FOR ALL TO careeros_app
  USING (EXISTS (
    SELECT 1 FROM profiles p WHERE p.id = profile_id AND p.user_id = (SELECT app_user_id())
  ))
  WITH CHECK (EXISTS (
    SELECT 1 FROM profiles p WHERE p.id = profile_id AND p.user_id = (SELECT app_user_id())
  ));
CREATE POLICY person_only ON application_events AS RESTRICTIVE FOR ALL TO careeros_app
  USING (EXISTS (
    SELECT 1 FROM applications a WHERE a.id = application_id AND a.user_id = (SELECT app_user_id())
  ))
  WITH CHECK (EXISTS (
    SELECT 1 FROM applications a WHERE a.id = application_id AND a.user_id = (SELECT app_user_id())
  ));

-- The new per-person rules are built before the old per-workspace ones go, so there is never a
-- moment without one. Small tables (one person's records), short locks.
-- squawk-ignore require-concurrent-index-creation
CREATE UNIQUE INDEX applications_person_job_key ON applications (workspace_id, user_id, job_id);
-- squawk-ignore ban-drop-constraint
ALTER TABLE applications DROP CONSTRAINT applications_workspace_id_job_id_key;
-- squawk-ignore require-concurrent-index-creation
CREATE UNIQUE INDEX resumes_person_file_key ON resumes (workspace_id, user_id, sha256);
-- squawk-ignore ban-drop-constraint
ALTER TABLE resumes DROP CONSTRAINT resumes_workspace_id_sha256_key;
-- squawk-ignore require-concurrent-index-creation
CREATE UNIQUE INDEX profiles_one_default_per_person ON profiles (workspace_id, user_id)
  WHERE is_default;
-- squawk-ignore require-concurrent-index-deletion
DROP INDEX profiles_one_default;
-- squawk-ignore require-concurrent-index-creation
CREATE UNIQUE INDEX saved_searches_one_fast_lane_per_person
  ON saved_searches (workspace_id, user_id) WHERE fast_lane;
-- squawk-ignore require-concurrent-index-deletion
DROP INDEX saved_searches_one_fast_lane;
-- squawk-ignore require-concurrent-index-creation
CREATE UNIQUE INDEX vendor_records_person_key ON vendor_records (workspace_id, user_id, vendor_key);
-- squawk-ignore require-concurrent-index-deletion
DROP INDEX vendor_records_key;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
