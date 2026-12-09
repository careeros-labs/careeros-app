"""The RTR ledger: each right-to-represent a user gave a vendor.

The signed part never changes: the app role may only set notes and withdraw it, and may not delete,
so the ledger stays the user's proof of who represented them first. Expired is not stored; an RTR
past expires_on reads as expired. vendor_key and end_client_key are the names folded for matching.
"""

from alembic import op

revision = "0030"
down_revision = "0016"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE rtr_records (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  idempotency_key uuid NOT NULL,
  job_id uuid REFERENCES jobs ON DELETE SET NULL,
  vendor text NOT NULL CHECK (length(vendor) BETWEEN 1 AND 200),
  vendor_key text NOT NULL,
  prime_vendor text CHECK (length(prime_vendor) <= 200),
  end_client text CHECK (length(end_client) <= 200),
  end_client_key text NOT NULL,
  title text NOT NULL CHECK (length(title) BETWEEN 1 AND 200),
  rate_per_hour numeric(7, 2) CHECK (rate_per_hour >= 0),
  tax_term text CHECK (tax_term IN ('c2c', 'w2', '1099')),
  signed_at timestamptz NOT NULL,
  expires_on date NOT NULL,
  rtr_text text CHECK (length(rtr_text) <= 20000),
  blanket boolean NOT NULL DEFAULT false,
  notes text CHECK (length(notes) <= 2000),
  override_reason text CHECK (length(override_reason) <= 500),
  withdrawn_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX rtr_records_idempotency ON rtr_records (workspace_id, idempotency_key);
CREATE INDEX rtr_records_signed_idx ON rtr_records (workspace_id, signed_at DESC, id DESC);
CREATE INDEX rtr_records_job_idx ON rtr_records (job_id) WHERE job_id IS NOT NULL;

ALTER TABLE rtr_records ENABLE ROW LEVEL SECURITY;
ALTER TABLE rtr_records FORCE ROW LEVEL SECURITY;
CREATE POLICY rtr_records_ws ON rtr_records
  USING (workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()));

GRANT SELECT, INSERT ON rtr_records TO careeros_app;
GRANT UPDATE (notes, withdrawn_at) ON rtr_records TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
