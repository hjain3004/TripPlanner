"""Alembic environment for the shared PostgreSQL database.

Run through :func:`storage.migrations.upgrade_accounts_schema`, which hands over an
open connection; the ``alembic`` command line works too with ``TRIPWISE_DATABASE_URL``.
"""

from __future__ import annotations

from alembic import context
from sqlalchemy import Connection

from accounts.db import AccountsBase
from storage.database import create_database_engine, database_url

target_metadata = AccountsBase.metadata


def _run(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


connection = context.config.attributes.get("connection")
if connection is not None:
    _run(connection)
else:
    url = database_url()
    if url is None:
        raise SystemExit("set TRIPWISE_DATABASE_URL to a PostgreSQL database")
    with create_database_engine(url).connect() as fresh:
        _run(fresh)
        fresh.commit()
