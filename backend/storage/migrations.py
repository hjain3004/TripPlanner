"""Schema migrations for the accounts tables in PostgreSQL (Alembic).

SQLite keeps its old path (``create_all`` plus the additive checks in ``accounts.db``).
In PostgreSQL every schema change is an Alembic revision under ``storage/alembic/``.
Each process runs :func:`upgrade_accounts_schema` at start; an advisory lock makes the
first one do the work while the others wait, then find nothing left to do.
"""

from __future__ import annotations

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, text

from storage.database import advisory_key

ALEMBIC_DIR = Path(__file__).resolve().parent / "alembic"
_MIGRATION_LOCK = "tripwise-accounts-migrations"


def alembic_config() -> Config:
    config = Config()
    config.set_main_option("script_location", str(ALEMBIC_DIR))
    return config


def upgrade_accounts_schema(engine: Engine) -> None:
    config = alembic_config()
    with engine.connect() as connection:
        connection.execute(
            text("SELECT pg_advisory_lock(:key)"), {"key": advisory_key(_MIGRATION_LOCK)}
        )
        try:
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
            connection.commit()
        finally:
            connection.execute(
                text("SELECT pg_advisory_unlock(:key)"), {"key": advisory_key(_MIGRATION_LOCK)}
            )
            connection.commit()
