"""One switch between SQLite files and a shared PostgreSQL database.

By default every mutable store keeps its own SQLite file, exactly as before, so local
development and the test suite need no server. A deployment that runs more than one
process sets ``TRIPWISE_DATABASE_URL`` to a PostgreSQL URL; every store that supports
it then keeps its tables in that one database, where several web and worker processes
can share them safely.

Three portable helpers cover what the stores used SQLite-only syntax for:

* :func:`begin_exclusive` - serialise a check-then-write block. SQLite takes its file
  write lock (``BEGIN IMMEDIATE``); PostgreSQL takes a transaction-scoped advisory lock
  on a named scope, released at commit or rollback.
* :class:`json_get` - read one field out of a JSON text column (``json_extract`` on
  SQLite, ``#>`` / ``#>>`` on PostgreSQL).
* :func:`create_database_engine` - pool sizing and connection checks for PostgreSQL,
  the old pragmas for SQLite.
"""

from __future__ import annotations

import hashlib
import os
import re
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from sqlalchemy import Connection, Engine, create_engine, event, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import InstrumentedAttribute, Session
from sqlalchemy.sql.compiler import SQLCompiler
from sqlalchemy.sql.elements import ColumnElement
from sqlalchemy.sql.functions import FunctionElement
from sqlalchemy.types import NullType

DATABASE_URL_ENV = "TRIPWISE_DATABASE_URL"
POOL_SIZE_ENV = "TRIPWISE_DATABASE_POOL_SIZE"
MAX_OVERFLOW_ENV = "TRIPWISE_DATABASE_MAX_OVERFLOW"
DEFAULT_POOL_SIZE = 5
DEFAULT_MAX_OVERFLOW = 5
SQLITE_BUSY_TIMEOUT_MS = 5000


class DatabaseConfigError(ValueError):
    """The configured database URL cannot be used."""


def database_url() -> str | None:
    """The configured PostgreSQL URL in SQLAlchemy form, or None for SQLite files."""
    raw = os.environ.get(DATABASE_URL_ENV, "").strip()
    if not raw:
        return None
    return normalize_url(raw)


def normalize_url(raw: str) -> str:
    """Accept the usual ``postgres://`` and ``postgresql://`` forms; use psycopg 3."""
    try:
        url = make_url(raw)
    except Exception as exc:  # noqa: BLE001 - any parse failure is a config error
        raise DatabaseConfigError(f"{DATABASE_URL_ENV} is not a database URL") from exc
    backend = url.get_backend_name()
    if backend in {"postgres", "postgresql"}:
        return url.set(drivername="postgresql+psycopg").render_as_string(hide_password=False)
    raise DatabaseConfigError(
        f"{DATABASE_URL_ENV} must be a PostgreSQL URL; leave it unset for SQLite files"
    )


def _int_env(name: str, default: int, *, low: int, high: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise DatabaseConfigError(f"{name} must be a whole number") from exc
    if not low <= value <= high:
        raise DatabaseConfigError(f"{name} must be between {low} and {high}")
    return value


def create_database_engine(url: str) -> Engine:
    """An engine for a shared PostgreSQL database (``url`` already normalised)."""
    pool_size = _int_env(POOL_SIZE_ENV, DEFAULT_POOL_SIZE, low=1, high=100)
    max_overflow = _int_env(MAX_OVERFLOW_ENV, DEFAULT_MAX_OVERFLOW, low=0, high=100)
    return create_engine(
        url,
        pool_size=pool_size,
        max_overflow=max_overflow,
        pool_pre_ping=True,
        pool_recycle=1800,
        # Like SQLite's busy timeout: a writer waits this long for a lock, then fails
        # with OperationalError, which the API already answers with a 503.
        connect_args={"options": f"-c lock_timeout={SQLITE_BUSY_TIMEOUT_MS}"},
    )


def create_sqlite_engine(path: str, *, secure_delete: bool = False) -> Engine:
    """A SQLite file engine with the pragmas the stores have always used."""
    engine = create_engine(f"sqlite:///{path}")

    @event.listens_for(engine, "connect")
    def _pragmas(connection: Any, _record: Any) -> None:
        if secure_delete:
            connection.execute("PRAGMA secure_delete = ON")
        connection.execute(f"PRAGMA busy_timeout = {SQLITE_BUSY_TIMEOUT_MS}")

    return engine


def is_postgres(bind: Engine | Connection | Session) -> bool:
    engine = bind.get_bind() if isinstance(bind, Session) else bind
    return engine.dialect.name == "postgresql"


def advisory_key(scope: str) -> int:
    """A stable signed 64-bit key for ``pg_advisory_xact_lock``."""
    digest = hashlib.blake2b(scope.encode("utf-8"), digest_size=8).digest()
    return int.from_bytes(digest, "big", signed=True)


def begin_exclusive(bind: Session | Connection, scope: str) -> None:
    """Serialise this transaction against every other writer of ``scope``.

    Must be the first statement of the transaction. On SQLite the whole file is the
    scope (``BEGIN IMMEDIATE``); on PostgreSQL only transactions naming the same scope
    wait for each other, and the lock ends with the transaction.
    """
    connection = bind.connection() if isinstance(bind, Session) else bind
    if connection.dialect.name == "postgresql":
        connection.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": advisory_key(scope)})
    else:
        connection.exec_driver_sql("BEGIN IMMEDIATE")


@contextmanager
def held_across_processes(engine: Engine, scope: str) -> Iterator[None]:
    """Hold ``scope`` against every process sharing a PostgreSQL ``engine``.

    For a block that must not run twice at once anywhere (one traveler's confirmation,
    say). A session-level advisory lock on its own pooled connection, released at the end
    even if the block fails. On SQLite (one process) it does nothing: the callers' own
    thread locks already cover the one process.
    """
    if engine.dialect.name != "postgresql":
        yield
        return
    key = advisory_key(scope)
    with engine.connect() as connection:
        connection.execute(text("SELECT pg_advisory_lock(:key)"), {"key": key})
        connection.commit()
        try:
            yield
        finally:
            connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": key})
            connection.commit()


_PATH_PART = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _json_path_parts(path: str) -> list[str]:
    if not path.startswith("$."):
        raise ValueError(f"unsupported JSON path {path!r}")
    parts = path[2:].split(".")
    if not all(_PATH_PART.match(part) for part in parts):
        raise ValueError(f"unsupported JSON path {path!r}")
    return parts


class json_get(FunctionElement[Any]):
    """One field of a JSON text column, as the JSON value (number, string, ...).

    ``as_text=True`` returns a nested JSON document stored as a string, ready to be
    read again with another ``json_get``.
    """

    inherit_cache = True
    type = NullType()

    def __init__(
        self,
        expr: ColumnElement[Any] | InstrumentedAttribute[Any],
        path: str,
        *,
        as_text: bool = False,
    ) -> None:
        self.json_path = path
        self.as_text = as_text
        _json_path_parts(path)
        super().__init__(expr)


@compiles(json_get)
def _json_get_sqlite(element: json_get, compiler: SQLCompiler, **kw: Any) -> str:
    (expr,) = list(element.clauses)
    return f"json_extract({compiler.process(expr, **kw)}, '{element.json_path}')"


@compiles(json_get, "postgresql")
def _json_get_postgres(element: json_get, compiler: SQLCompiler, **kw: Any) -> str:
    (expr,) = list(element.clauses)
    parts = ",".join(_json_path_parts(element.json_path))
    operator = "#>>" if element.as_text else "#>"
    return f"(CAST({compiler.process(expr, **kw)} AS JSON) {operator} '{{{parts}}}')"
