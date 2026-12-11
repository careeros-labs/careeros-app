"""Insurance for C2C work: the policies a person holds (what a certificate of insurance shows) and
the cover each contract requires. The policy number is stored sealed with the owner's data key.
Statuses (missing, too low, expiring, expired) are worked out on read, never stored.
"""

from alembic import op

revision = "0161"
down_revision = "0168"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE insurance_policies (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  kind text NOT NULL CHECK (kind IN ('general_liability', 'professional_liability',
                                     'workers_comp', 'cyber', 'other')),
  insurer text NOT NULL CHECK (length(insurer) BETWEEN 1 AND 200),
  policy_number_enc bytea,
  limit_amount numeric(14, 2) NOT NULL CHECK (limit_amount > 0),
  currency text NOT NULL DEFAULT 'USD' CHECK (currency = 'USD'),
  expires_on date NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX insurance_policies_expiry_idx ON insurance_policies (workspace_id, expires_on, id);

CREATE TABLE contract_insurance (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  contract_id uuid NOT NULL,
  kind text NOT NULL CHECK (kind IN ('general_liability', 'professional_liability',
                                     'workers_comp', 'cyber', 'other')),
  minimum_amount numeric(14, 2) NOT NULL CHECK (minimum_amount > 0),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (contract_id, kind),
  FOREIGN KEY (contract_id, workspace_id) REFERENCES contracts (id, workspace_id)
    ON DELETE CASCADE
);

ALTER TABLE insurance_policies ENABLE ROW LEVEL SECURITY;
ALTER TABLE insurance_policies FORCE ROW LEVEL SECURITY;
CREATE POLICY insurance_policies_ws ON insurance_policies
  USING (workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()));
ALTER TABLE contract_insurance ENABLE ROW LEVEL SECURITY;
ALTER TABLE contract_insurance FORCE ROW LEVEL SECURITY;
CREATE POLICY contract_insurance_ws ON contract_insurance
  USING (workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()));

-- The person's own, also in a workspace with several members (as 0141 does for contacts).
CREATE POLICY person_only ON insurance_policies AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));
CREATE POLICY person_only ON contract_insurance AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));

GRANT SELECT, INSERT, DELETE ON insurance_policies TO careeros_app;
GRANT UPDATE (insurer, policy_number_enc, limit_amount, expires_on) ON insurance_policies
  TO careeros_app;
GRANT SELECT, INSERT, DELETE ON contract_insurance TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
