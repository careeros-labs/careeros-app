"""A row is tied to its own person's parent row, and keys that are a person's own say so.

Row-level security hides a teammate's row, but a unique key or a foreign key to a parent
(id, workspace_id) still sees it. So in a workspace with several people, a teammate who knew a
contract's id could insert a timesheet for that week under their own user_id: the owner never
sees it, but it takes the "one per week" slot and the owner's own timesheet then fails.
The same hole was in invoices, interview rounds, receipts, call and contact links, mail
suggestions, a contract's offer, document changes and resume engagements.

1. Each per-person parent gets a unique key (id, workspace_id, user_id).
2. Each child gets a second foreign key (parent id, workspace_id, user_id) to it, so the child
   can only point at its own person's row. The old foreign keys stay (they are the ones other
   code and the cascade already use). Existing rows are checked first, and the migration stops
   with a clear message if one points at another person's parent. Nothing is deleted.
3. Two keys were per workspace only: an RTR's Idempotency-Key and a mail message's provider id.
   They become per person (as 0118 and 0148 did for other keys), so a teammate's row never
   blocks the same value.

The 8 parent unique indexes are built inside the transaction, not concurrently: the build holds a
SHARE lock, so writes to that table wait. At today's sizes (hundreds of rows per person) each takes
well under a second; mail_messages and applications grow fastest, so check their size first if
this ever runs on a much bigger database. Row-level security is switched off on the touched
tables for this transaction (the migration role would otherwise see no rows, and the check and
VALIDATE would pass blind) and forced again before it ends.

The new foreign keys are added NOT VALID and validated in this transaction: these tables hold a
few hundred rows per person, and lock_timeout stops the migration rather than making writers wait.
"""

from alembic import op

revision = "0163"
down_revision = "0143"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

-- The migration role sees no rows of a FORCEd table (no person is set), so the check below and
-- the VALIDATEs would pass blind. Row security is off for the length of this transaction only.
ALTER TABLE application_receipts NO FORCE ROW LEVEL SECURITY;
ALTER TABLE applications NO FORCE ROW LEVEL SECURITY;
ALTER TABLE call_applications NO FORCE ROW LEVEL SECURITY;
ALTER TABLE calls NO FORCE ROW LEVEL SECURITY;
ALTER TABLE contact_applications NO FORCE ROW LEVEL SECURITY;
ALTER TABLE contacts NO FORCE ROW LEVEL SECURITY;
ALTER TABLE contracts NO FORCE ROW LEVEL SECURITY;
ALTER TABLE document_changes NO FORCE ROW LEVEL SECURITY;
ALTER TABLE documents NO FORCE ROW LEVEL SECURITY;
ALTER TABLE interview_rounds NO FORCE ROW LEVEL SECURITY;
ALTER TABLE invoices NO FORCE ROW LEVEL SECURITY;
ALTER TABLE mail_messages NO FORCE ROW LEVEL SECURITY;
ALTER TABLE mail_suggestions NO FORCE ROW LEVEL SECURITY;
ALTER TABLE offers NO FORCE ROW LEVEL SECURITY;
ALTER TABLE resume_engagements NO FORCE ROW LEVEL SECURITY;
ALTER TABLE resumes NO FORCE ROW LEVEL SECURITY;
ALTER TABLE timesheets NO FORCE ROW LEVEL SECURITY;

-- Stop with a clear message, and change nothing, if a row points at another person's parent.
DO $$
DECLARE
  bad bigint;
  r record;
BEGIN
  FOR r IN SELECT * FROM (VALUES
    ('timesheets', 'contract_id', 'contracts'),
    ('invoices', 'contract_id', 'contracts'),
    ('interview_rounds', 'application_id', 'applications'),
    ('application_receipts', 'application_id', 'applications'),
    ('call_applications', 'call_id', 'calls'),
    ('call_applications', 'application_id', 'applications'),
    ('contact_applications', 'contact_id', 'contacts'),
    ('contact_applications', 'application_id', 'applications'),
    ('mail_suggestions', 'mail_id', 'mail_messages'),
    ('mail_suggestions', 'application_id', 'applications'),
    ('contracts', 'offer_id', 'offers'),
    ('document_changes', 'document_id', 'documents'),
    ('resume_engagements', 'resume_id', 'resumes')
  ) AS t(child, col, parent) LOOP
    EXECUTE format(
      'SELECT count(*) FROM %I c JOIN %I p ON p.id = c.%I WHERE p.user_id <> c.user_id',
      r.child, r.parent, r.col) INTO bad;
    IF bad > 0 THEN
      RAISE EXCEPTION '% rows of %.% point at another person''s %: fix them, then run again',
        bad, r.child, r.col, r.parent;
    END IF;
  END LOOP;
END $$;

-- squawk-ignore require-concurrent-index-creation
CREATE UNIQUE INDEX contracts_id_person_key ON contracts (id, workspace_id, user_id);
ALTER TABLE contracts ADD CONSTRAINT contracts_id_person_key
  UNIQUE USING INDEX contracts_id_person_key;
-- squawk-ignore require-concurrent-index-creation
CREATE UNIQUE INDEX applications_id_person_key ON applications (id, workspace_id, user_id);
ALTER TABLE applications ADD CONSTRAINT applications_id_person_key
  UNIQUE USING INDEX applications_id_person_key;
-- squawk-ignore require-concurrent-index-creation
CREATE UNIQUE INDEX calls_id_person_key ON calls (id, workspace_id, user_id);
ALTER TABLE calls ADD CONSTRAINT calls_id_person_key UNIQUE USING INDEX calls_id_person_key;
-- squawk-ignore require-concurrent-index-creation
CREATE UNIQUE INDEX contacts_id_person_key ON contacts (id, workspace_id, user_id);
ALTER TABLE contacts ADD CONSTRAINT contacts_id_person_key
  UNIQUE USING INDEX contacts_id_person_key;
-- squawk-ignore require-concurrent-index-creation
CREATE UNIQUE INDEX mail_messages_id_person_key ON mail_messages (id, workspace_id, user_id);
ALTER TABLE mail_messages ADD CONSTRAINT mail_messages_id_person_key
  UNIQUE USING INDEX mail_messages_id_person_key;
-- squawk-ignore require-concurrent-index-creation
CREATE UNIQUE INDEX offers_id_person_key ON offers (id, workspace_id, user_id);
ALTER TABLE offers ADD CONSTRAINT offers_id_person_key UNIQUE USING INDEX offers_id_person_key;
-- squawk-ignore require-concurrent-index-creation
CREATE UNIQUE INDEX documents_id_person_key ON documents (id, workspace_id, user_id);
ALTER TABLE documents ADD CONSTRAINT documents_id_person_key
  UNIQUE USING INDEX documents_id_person_key;
-- squawk-ignore require-concurrent-index-creation
CREATE UNIQUE INDEX resumes_id_person_key ON resumes (id, workspace_id, user_id);
ALTER TABLE resumes ADD CONSTRAINT resumes_id_person_key
  UNIQUE USING INDEX resumes_id_person_key;

ALTER TABLE timesheets ADD CONSTRAINT timesheets_contract_person_fkey
  FOREIGN KEY (contract_id, workspace_id, user_id) REFERENCES contracts (id, workspace_id, user_id)
  ON DELETE CASCADE NOT VALID;
-- squawk-ignore constraint-missing-not-valid
ALTER TABLE timesheets VALIDATE CONSTRAINT timesheets_contract_person_fkey;
ALTER TABLE invoices ADD CONSTRAINT invoices_contract_person_fkey
  FOREIGN KEY (contract_id, workspace_id, user_id) REFERENCES contracts (id, workspace_id, user_id)
  ON DELETE CASCADE NOT VALID;
-- squawk-ignore constraint-missing-not-valid
ALTER TABLE invoices VALIDATE CONSTRAINT invoices_contract_person_fkey;
ALTER TABLE interview_rounds ADD CONSTRAINT interview_rounds_application_person_fkey
  FOREIGN KEY (application_id, workspace_id, user_id)
  REFERENCES applications (id, workspace_id, user_id)
  ON DELETE CASCADE NOT VALID;
-- squawk-ignore constraint-missing-not-valid
ALTER TABLE interview_rounds VALIDATE CONSTRAINT interview_rounds_application_person_fkey;
ALTER TABLE application_receipts ADD CONSTRAINT application_receipts_application_person_fkey
  FOREIGN KEY (application_id, workspace_id, user_id)
  REFERENCES applications (id, workspace_id, user_id)
  ON DELETE CASCADE NOT VALID;
-- squawk-ignore constraint-missing-not-valid
ALTER TABLE application_receipts VALIDATE CONSTRAINT application_receipts_application_person_fkey;
ALTER TABLE call_applications ADD CONSTRAINT call_applications_call_person_fkey
  FOREIGN KEY (call_id, workspace_id, user_id) REFERENCES calls (id, workspace_id, user_id)
  ON DELETE CASCADE NOT VALID;
-- squawk-ignore constraint-missing-not-valid
ALTER TABLE call_applications VALIDATE CONSTRAINT call_applications_call_person_fkey;
ALTER TABLE call_applications ADD CONSTRAINT call_applications_application_person_fkey
  FOREIGN KEY (application_id, workspace_id, user_id)
  REFERENCES applications (id, workspace_id, user_id)
  ON DELETE CASCADE NOT VALID;
-- squawk-ignore constraint-missing-not-valid
ALTER TABLE call_applications VALIDATE CONSTRAINT call_applications_application_person_fkey;
ALTER TABLE contact_applications ADD CONSTRAINT contact_applications_contact_person_fkey
  FOREIGN KEY (contact_id, workspace_id, user_id) REFERENCES contacts (id, workspace_id, user_id)
  ON DELETE CASCADE NOT VALID;
-- squawk-ignore constraint-missing-not-valid
ALTER TABLE contact_applications VALIDATE CONSTRAINT contact_applications_contact_person_fkey;
ALTER TABLE contact_applications ADD CONSTRAINT contact_applications_application_person_fkey
  FOREIGN KEY (application_id, workspace_id, user_id)
  REFERENCES applications (id, workspace_id, user_id)
  ON DELETE CASCADE NOT VALID;
-- squawk-ignore constraint-missing-not-valid
ALTER TABLE contact_applications VALIDATE CONSTRAINT contact_applications_application_person_fkey;
ALTER TABLE mail_suggestions ADD CONSTRAINT mail_suggestions_mail_person_fkey
  FOREIGN KEY (mail_id, workspace_id, user_id) REFERENCES mail_messages (id, workspace_id, user_id)
  ON DELETE CASCADE NOT VALID;
-- squawk-ignore constraint-missing-not-valid
ALTER TABLE mail_suggestions VALIDATE CONSTRAINT mail_suggestions_mail_person_fkey;
ALTER TABLE mail_suggestions ADD CONSTRAINT mail_suggestions_application_person_fkey
  FOREIGN KEY (application_id, workspace_id, user_id)
  REFERENCES applications (id, workspace_id, user_id)
  ON DELETE CASCADE NOT VALID;
-- squawk-ignore constraint-missing-not-valid
ALTER TABLE mail_suggestions VALIDATE CONSTRAINT mail_suggestions_application_person_fkey;
ALTER TABLE contracts ADD CONSTRAINT contracts_offer_person_fkey
  FOREIGN KEY (offer_id, workspace_id, user_id) REFERENCES offers (id, workspace_id, user_id)
  ON DELETE SET NULL (offer_id) NOT VALID;
-- squawk-ignore constraint-missing-not-valid
ALTER TABLE contracts VALIDATE CONSTRAINT contracts_offer_person_fkey;
ALTER TABLE document_changes ADD CONSTRAINT document_changes_document_person_fkey
  FOREIGN KEY (document_id, workspace_id, user_id) REFERENCES documents (id, workspace_id, user_id)
  ON DELETE CASCADE NOT VALID;
-- squawk-ignore constraint-missing-not-valid
ALTER TABLE document_changes VALIDATE CONSTRAINT document_changes_document_person_fkey;
ALTER TABLE resume_engagements ADD CONSTRAINT resume_engagements_resume_person_fkey
  FOREIGN KEY (resume_id, workspace_id, user_id) REFERENCES resumes (id, workspace_id, user_id)
  ON DELETE CASCADE NOT VALID;
-- squawk-ignore constraint-missing-not-valid
ALTER TABLE resume_engagements VALIDATE CONSTRAINT resume_engagements_resume_person_fkey;

-- squawk-ignore require-concurrent-index-creation
CREATE UNIQUE INDEX rtr_records_person_idempotency
  ON rtr_records (workspace_id, user_id, idempotency_key);
-- squawk-ignore require-concurrent-index-deletion
DROP INDEX rtr_records_idempotency;

-- squawk-ignore require-concurrent-index-creation
CREATE UNIQUE INDEX mail_messages_person_provider_key
  ON mail_messages (workspace_id, user_id, provider_id);
ALTER TABLE mail_messages ADD CONSTRAINT mail_messages_person_provider_key
  UNIQUE USING INDEX mail_messages_person_provider_key;
-- squawk-ignore ban-drop-constraint
ALTER TABLE mail_messages DROP CONSTRAINT mail_messages_workspace_id_provider_id_key;

ALTER TABLE application_receipts FORCE ROW LEVEL SECURITY;
ALTER TABLE applications FORCE ROW LEVEL SECURITY;
ALTER TABLE call_applications FORCE ROW LEVEL SECURITY;
ALTER TABLE calls FORCE ROW LEVEL SECURITY;
ALTER TABLE contact_applications FORCE ROW LEVEL SECURITY;
ALTER TABLE contacts FORCE ROW LEVEL SECURITY;
ALTER TABLE contracts FORCE ROW LEVEL SECURITY;
ALTER TABLE document_changes FORCE ROW LEVEL SECURITY;
ALTER TABLE documents FORCE ROW LEVEL SECURITY;
ALTER TABLE interview_rounds FORCE ROW LEVEL SECURITY;
ALTER TABLE invoices FORCE ROW LEVEL SECURITY;
ALTER TABLE mail_messages FORCE ROW LEVEL SECURITY;
ALTER TABLE mail_suggestions FORCE ROW LEVEL SECURITY;
ALTER TABLE offers FORCE ROW LEVEL SECURITY;
ALTER TABLE resume_engagements FORCE ROW LEVEL SECURITY;
ALTER TABLE resumes FORCE ROW LEVEL SECURITY;
ALTER TABLE timesheets FORCE ROW LEVEL SECURITY;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
