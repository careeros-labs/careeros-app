"""Each person's locale and currency (CO-FND-13): how numbers and money are written for them
(en-US, en-IN, ...) and the currency they think in (USD, INR, ...). Every existing person gets
en-US and USD, what the app showed until now. One GRANT names the three columns PATCH /me
changes (time_zone came with 0149..0155; granting it again changes nothing). The app may change
them only on the person's own row (the users_self policy limits every UPDATE to their own row).
The API accepts a short known list; the checks here keep only the shape.
"""

from alembic import op

revision = "0178"
down_revision = "0155"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

ALTER TABLE users ADD COLUMN locale text NOT NULL DEFAULT 'en-US'
  CONSTRAINT users_locale_shape CHECK (locale ~ '^[a-z]{2,3}-[A-Z]{2}$');
ALTER TABLE users ADD COLUMN currency text NOT NULL DEFAULT 'USD'
  CONSTRAINT users_currency_shape CHECK (currency ~ '^[A-Z]{3}$');
GRANT UPDATE (time_zone, locale, currency) ON users TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
