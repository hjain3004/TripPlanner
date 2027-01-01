"""A ``sqlite3``-shaped connection to the shared PostgreSQL database.

The small ledgers (Claude spend, live-search counts, provider call budgets) were written
against :mod:`sqlite3` with ``?`` parameters, ``BEGIN IMMEDIATE`` and ``with conn:``
blocks. :func:`connect` keeps that exact interface: with no ``TRIPWISE_DATABASE_URL`` it
*is* ``sqlite3.connect``; with one, it hands back a pooled PostgreSQL connection that

* keeps each ledger in its own PostgreSQL schema (so two ledgers' table names never meet),
* turns ``?`` into ``%s`` and ``BEGIN IMMEDIATE`` into a transaction-scoped advisory lock
  on that schema, so check-then-write blocks stay serialised across every process,
* widens ``INTEGER`` to ``BIGINT`` and ``REAL`` to ``DOUBLE PRECISION`` in ``CREATE TABLE``
  (PostgreSQL's ``REAL`` is 4 bytes, too coarse for epoch seconds),
* raises :class:`sqlite3.IntegrityError` / :class:`sqlite3.OperationalError`, so the
  callers' existing ``except`` clauses keep working.

SQL sent through it must be portable otherwise: ``INSERT ... ON CONFLICT ... DO ...``
rather than ``INSERT OR REPLACE`` / ``OR IGNORE``, and no ``PRAGMA``.
"""

from __future__ import annotations

import re
import sqlite3
import threading
from collections.abc import Iterable, Iterator, Sequence
from types import TracebackType
from typing import Any, cast

import psycopg
from sqlalchemy import Engine

from storage.database import advisory_key, create_database_engine, database_url

_SCHEMA = re.compile(r"^[a-z][a-z0-9_]{0,40}$")
_BEGIN = re.compile(
    r"^\s*BEGIN(\s+(DEFERRED|IMMEDIATE|EXCLUSIVE))?\s*(TRANSACTION)?\s*;?\s*$", re.I
)
_COMMIT = re.compile(r"^\s*(COMMIT|END)(\s+TRANSACTION)?\s*;?\s*$", re.I)
_ROLLBACK = re.compile(r"^\s*ROLLBACK(\s+TRANSACTION)?\s*;?\s*$", re.I)
_CREATE_TABLE = re.compile(r"^\s*CREATE\s+TABLE", re.I)
_DDL = re.compile(r"^\s*(CREATE|ALTER|DROP)\s+(UNIQUE\s+)?(TABLE|INDEX)", re.I)

_engines: dict[str, Engine] = {}
_ready_schemas: set[tuple[str, str]] = set()
_engines_lock = threading.Lock()


def _engine(url: str) -> Engine:
    with _engines_lock:
        engine = _engines.get(url)
        if engine is None:
            engine = create_database_engine(url)
            _engines[url] = engine
        return engine


def reset_engines() -> None:
    """Forget pooled connections (tests switch databases between cases)."""
    with _engines_lock:
        for engine in _engines.values():
            engine.dispose()
        _engines.clear()
        _ready_schemas.clear()


def _ddl_key(schema: str) -> int:
    return advisory_key(f"{schema}:ddl")


def uses_postgres() -> bool:
    return database_url() is not None


def _to_pg(sql: str) -> str:
    """``?`` placeholders to ``%s``, outside quoted strings; escape literal ``%``."""
    out: list[str] = []
    quote: str | None = None
    for char in sql:
        if quote is not None:
            if char == quote:
                quote = None
            out.append("%%" if char == "%" else char)
            continue
        if char in ("'", '"'):
            quote = char
            out.append(char)
        elif char == "?":
            out.append("%s")
        elif char == "%":
            out.append("%%")
        else:
            out.append(char)
    text = "".join(out)
    if _CREATE_TABLE.match(text):
        text = re.sub(
            r"\bINTEGER PRIMARY KEY AUTOINCREMENT\b", "BIGSERIAL PRIMARY KEY", text, flags=re.I
        )
        text = re.sub(r"\bINTEGER\b", "BIGINT", text, flags=re.I)
        text = re.sub(r"\bREAL\b", "DOUBLE PRECISION", text, flags=re.I)
    return text


def _split_script(script: str) -> list[str]:
    return [part.strip() for part in script.split(";") if part.strip()]


class _Row(tuple[Any, ...]):
    """A tuple that also answers ``row["column"]``, like :class:`sqlite3.Row`."""

    _names: tuple[str, ...] = ()

    def __getitem__(self, key: Any) -> Any:
        if isinstance(key, str):
            return tuple.__getitem__(self, self._names.index(key))
        return tuple.__getitem__(self, key)

    def keys(self) -> list[str]:
        return list(self._names)


class _Cursor:
    def __init__(self, cursor: psycopg.Cursor[Any] | None, named: bool) -> None:
        self._cursor = cursor
        self._named = named
        self.rowcount = cursor.rowcount if cursor is not None else -1

    def _wrap(self, row: Sequence[Any] | None) -> Any:
        if row is None or not self._named or self._cursor is None:
            return None if row is None else tuple(row)
        names = tuple(column.name for column in (self._cursor.description or ()))
        wrapped = _Row(row)
        wrapped._names = names
        return wrapped

    def fetchone(self) -> Any:
        if self._cursor is None or self._cursor.description is None:
            return None
        return self._wrap(self._cursor.fetchone())

    def fetchall(self) -> list[Any]:
        if self._cursor is None or self._cursor.description is None:
            return []
        return [self._wrap(row) for row in self._cursor.fetchall()]

    def __iter__(self) -> Iterator[Any]:
        return iter(self.fetchall())


def _translate_error(exc: psycopg.Error) -> sqlite3.Error:
    """The sqlite3 error a caller would have seen for the same failure on SQLite."""
    if isinstance(exc, psycopg.errors.IntegrityError):
        return sqlite3.IntegrityError(str(exc))
    if isinstance(exc, psycopg.OperationalError | psycopg.errors.LockNotAvailable):
        return sqlite3.OperationalError(str(exc))
    # SQLite reports a missing table or column and bad SQL as OperationalError, and the
    # ledgers fail closed on it; PostgreSQL's class 42 covers the same cases.
    if exc.sqlstate is not None and exc.sqlstate.startswith("42"):
        return sqlite3.OperationalError(str(exc))
    if isinstance(exc, psycopg.ProgrammingError) and exc.sqlstate is None:
        return sqlite3.ProgrammingError(str(exc))
    return sqlite3.DatabaseError(str(exc))


class PostgresLedgerConnection:
    """What the ledgers use of :class:`sqlite3.Connection`, over PostgreSQL."""

    def __init__(self, engine: Engine, schema: str, *, timeout: float, autocommit: bool) -> None:
        self._schema = schema
        self._autocommit = autocommit
        self.row_factory: Any = None
        self._raw = engine.raw_connection()
        self._pg = cast(psycopg.Connection[Any], self._raw.driver_connection)
        self._pg.autocommit = True
        with self._pg.cursor() as cursor:
            key = (str(engine.url), schema)
            if key not in _ready_schemas:
                # Concurrent CREATE ... IF NOT EXISTS can still collide in PostgreSQL's
                # catalogue, so schema and table creation take one lock per ledger.
                with self._pg.transaction():
                    cursor.execute("SELECT pg_advisory_xact_lock(%s)", (_ddl_key(schema),))
                    cursor.execute(f'CREATE SCHEMA IF NOT EXISTS "{schema}"')
                _ready_schemas.add(key)
            cursor.execute(f'SET search_path TO "{schema}"')
            cursor.execute(f"SET lock_timeout = {max(1, int(timeout * 1000))}")
        self._pg.autocommit = autocommit
        self._explicit = False

    # -- transactions ------------------------------------------------------ #

    def _begin(self, immediate: bool) -> None:
        if self._autocommit and not self._explicit:
            self._pg.execute("BEGIN")
            self._explicit = True
        if immediate:
            self._pg.execute("SELECT pg_advisory_xact_lock(%s)", (advisory_key(self._schema),))

    def commit(self) -> None:
        if self._explicit:
            self._pg.execute("COMMIT")
            self._explicit = False
        elif not self._autocommit:
            self._pg.commit()

    def rollback(self) -> None:
        if self._explicit:
            self._pg.execute("ROLLBACK")
            self._explicit = False
        elif not self._autocommit:
            self._pg.rollback()

    @property
    def in_transaction(self) -> bool:
        return self._pg.info.transaction_status != psycopg.pq.TransactionStatus.IDLE

    # -- statements -------------------------------------------------------- #

    def execute(self, sql: str, params: Iterable[Any] = ()) -> _Cursor:
        begin = _BEGIN.match(sql)
        try:
            if begin is not None:
                mode = (begin.group(2) or "").upper()
                self._begin(immediate=mode in {"IMMEDIATE", "EXCLUSIVE"})
                return _Cursor(None, False)
            if _COMMIT.match(sql):
                self.commit()
                return _Cursor(None, False)
            if _ROLLBACK.match(sql):
                self.rollback()
                return _Cursor(None, False)
            if _DDL.match(sql):
                return self._execute_ddl(sql)
            cursor = self._pg.cursor()
            cursor.execute(cast(Any, _to_pg(sql)), tuple(params))
            return _Cursor(cursor, self.row_factory is sqlite3.Row)
        except psycopg.Error as exc:
            raise _translate_error(exc) from exc

    def _execute_ddl(self, sql: str) -> _Cursor:
        """``CREATE TABLE/INDEX IF NOT EXISTS`` under the ledger's DDL lock."""
        opened = not self._pg.info.transaction_status == psycopg.pq.TransactionStatus.INTRANS
        if opened and self._pg.autocommit:
            self._pg.execute("BEGIN")
        self._pg.execute("SELECT pg_advisory_xact_lock(%s)", (_ddl_key(self._schema),))
        cursor = self._pg.cursor()
        cursor.execute(cast(Any, _to_pg(sql)))
        if opened and self._pg.autocommit:
            self._pg.execute("COMMIT")
        return _Cursor(cursor, False)

    def executemany(self, sql: str, seq: Iterable[Iterable[Any]]) -> _Cursor:
        try:
            cursor = self._pg.cursor()
            cursor.executemany(cast(Any, _to_pg(sql)), [tuple(p) for p in seq])
            return _Cursor(cursor, False)
        except psycopg.Error as exc:
            raise _translate_error(exc) from exc

    def executescript(self, script: str) -> _Cursor:
        for statement in _split_script(script):
            self.execute(statement)
        if not self._explicit and not self._autocommit:
            self._pg.commit()
        return _Cursor(None, False)

    def close(self) -> None:
        try:
            if self.in_transaction:
                self._pg.rollback()
            self._pg.autocommit = False
        finally:
            self._raw.close()

    def __enter__(self) -> PostgresLedgerConnection:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        # Like sqlite3: commit or roll back, but leave the connection open.
        if exc_type is None:
            self.commit()
        else:
            self.rollback()


LedgerConnection = sqlite3.Connection | PostgresLedgerConnection


def connect(
    path: str,
    *,
    schema: str,
    timeout: float = 5.0,
    isolation_level: str | None = "",
    check_same_thread: bool = True,
) -> sqlite3.Connection:
    """``sqlite3.connect(path, ...)``, or the ledger's PostgreSQL schema when configured.

    ``:memory:`` always stays SQLite: it is a test and fallback path, never shared state.
    """
    if not _SCHEMA.match(schema):
        raise ValueError(f"bad ledger schema name {schema!r}")
    url = database_url()
    if url is None or path == ":memory:":
        return sqlite3.connect(
            path,
            timeout=timeout,
            isolation_level=cast(Any, isolation_level),
            check_same_thread=check_same_thread,
        )
    # Shaped like sqlite3.Connection for the callers; see the module docstring.
    return cast(
        sqlite3.Connection,
        PostgresLedgerConnection(
            _engine(url), schema, timeout=timeout, autocommit=isolation_level is None
        ),
    )
