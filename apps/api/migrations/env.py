"""Alembic runs hand-written SQL only (no ORM models). It logs in as careeros_migrator and
switches to careeros_owner, so every table is owned by the NOLOGIN owner role, never by a
login role."""

import psycopg
from alembic import context
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

from careeros_api.settings import get_settings

if context.is_offline_mode():
    raise SystemExit("Offline SQL generation is not supported; run against a database.")

conninfo = get_settings().migrate_database_url
# NullPool: the connection closes when the block ends instead of lingering in a pool.
engine = create_engine(
    "postgresql+psycopg://", creator=lambda: psycopg.connect(conninfo), poolclass=NullPool
)
with engine.connect() as conn:
    conn.execute(text("SET ROLE careeros_owner"))
    conn.commit()
    context.configure(connection=conn, transaction_per_migration=True)
    with context.begin_transaction():
        context.run_migrations()
