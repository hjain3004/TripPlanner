"""Minimal SQLite cache mapping our catalog ``place_id`` to a numeric Tripadvisor Location ID.

Per Tripadvisor's caching policy, ONLY the numeric Location ID (plus our own ``place_id``,
match status, and timestamp) may be persisted. No name, rating, review count, link, review
text, or coordinates from Tripadvisor are ever stored in this database.
"""

from __future__ import annotations

import os
import sqlite3
import threading
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal

from storage.ledger import connect as ledger_connect

# This ledger's schema in the shared PostgreSQL database (TRIPWISE_DATABASE_URL).
LEDGER_SCHEMA = "tripadvisor_ids"
DEFAULT_ID_CACHE_FILENAME = "tripadvisor-location-ids.sqlite"
NO_MATCH_TTL_DAYS = 30


def validate_location_id(raw: object) -> int:
    """Validate that a Tripadvisor Location ID is a positive whole number."""
    if isinstance(raw, bool):
        raise ValueError("Location ID must be a positive whole number, not bool")
    if isinstance(raw, int):
        value = raw
    elif isinstance(raw, str) and raw.isascii() and raw.isdigit():
        value = int(raw)
    else:
        raise ValueError("Location ID must be a positive whole number")
    if value <= 0:
        raise ValueError("Location ID must be greater than zero")
    return value


def default_tripadvisor_id_cache_path(env: Mapping[str, str] | None = None) -> Path:
    """Shared Location ID cache path beside the Tripadvisor entity ledger."""
    source = os.environ if env is None else env
    data_dir = source.get("TRIPWISE_DATA_DIR", "").strip()
    if data_dir:
        return Path(data_dir) / DEFAULT_ID_CACHE_FILENAME
    return Path.home() / ".tripwise" / DEFAULT_ID_CACHE_FILENAME


@dataclass(frozen=True)
class LocationIdRecord:
    place_id: str
    status: Literal["matched", "no_match"]
    location_id: int | None
    checked_at: datetime
    allowlist_done: bool = False


class TripadvisorLocationIdStore:
    """Thread-safe SQLite store holding only ID-mapping columns and ``allowlist_done``."""

    def __init__(self, db_path: Path | str, *, busy_timeout_s: float = 5.0) -> None:
        self._db_path = str(db_path)
        self._busy_timeout_s = busy_timeout_s
        self._lock = threading.Lock()
        self._init_db()

    @property
    def db_path(self) -> str:
        return self._db_path

    def _connect(self) -> sqlite3.Connection:
        conn = ledger_connect(
            self._db_path,
            schema=LEDGER_SCHEMA,
            timeout=self._busy_timeout_s,
            check_same_thread=False,
        )
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._lock:
            conn = self._connect()
            try:
                with conn:
                    conn.execute(
                        """
                        CREATE TABLE IF NOT EXISTS tripadvisor_location_ids (
                            place_id TEXT PRIMARY KEY,
                            location_id INTEGER,
                            status TEXT NOT NULL CHECK (status IN ('matched', 'no_match')),
                            checked_at TEXT NOT NULL,
                            allowlist_done INTEGER NOT NULL DEFAULT 0
                        )
                        """
                    )
                    # PostgreSQL tables are always created with the column already.
                    cols = (
                        {
                            str(row[1])
                            for row in conn.execute(
                                "PRAGMA table_info(tripadvisor_location_ids)"
                            )
                        }
                        if isinstance(conn, sqlite3.Connection)
                        else {"allowlist_done"}
                    )
                    if "allowlist_done" not in cols:
                        conn.execute(
                            "ALTER TABLE tripadvisor_location_ids "
                            "ADD COLUMN allowlist_done INTEGER NOT NULL DEFAULT 0"
                        )
            finally:
                conn.close()

    def get(
        self, place_id: str, *, now: datetime | None = None
    ) -> LocationIdRecord | None:
        """Return a valid cached record, or ``None`` if absent or an expired ``no_match``."""
        current = datetime.now(UTC) if now is None else now
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute(
                    "SELECT place_id, location_id, status, checked_at, allowlist_done "
                    "FROM tripadvisor_location_ids WHERE place_id = ?",
                    (place_id,),
                ).fetchone()
            finally:
                conn.close()
        if row is None:
            return None
        status = str(row["status"])
        checked_at = datetime.fromisoformat(str(row["checked_at"]))
        if checked_at.tzinfo is None:
            checked_at = checked_at.replace(tzinfo=UTC)
        if status == "no_match":
            if current - checked_at >= timedelta(days=NO_MATCH_TTL_DAYS):
                return None
            return LocationIdRecord(
                place_id=place_id,
                status="no_match",
                location_id=None,
                checked_at=checked_at,
                allowlist_done=False,
            )
        raw_id = row["location_id"]
        if raw_id is None:
            return None
        return LocationIdRecord(
            place_id=place_id,
            status="matched",
            location_id=validate_location_id(raw_id),
            checked_at=checked_at,
            allowlist_done=bool(row["allowlist_done"]),
        )

    def put_match(
        self,
        place_id: str,
        location_id: int,
        *,
        allowlist_done: bool = False,
        now: datetime | None = None,
    ) -> None:
        validated = validate_location_id(location_id)
        checked_at = (datetime.now(UTC) if now is None else now).isoformat()
        with self._lock:
            conn = self._connect()
            try:
                with conn:
                    conn.execute(
                        """
                        INSERT INTO tripadvisor_location_ids
                        (place_id, location_id, status, checked_at, allowlist_done)
                        VALUES (?, ?, 'matched', ?, ?)
                        ON CONFLICT(place_id) DO UPDATE SET
                            location_id = excluded.location_id,
                            status = excluded.status,
                            checked_at = excluded.checked_at,
                            allowlist_done = excluded.allowlist_done
                        """,
                        (place_id, validated, checked_at, 1 if allowlist_done else 0),
                    )
            finally:
                conn.close()

    def mark_allowlist_done(self, place_id: str, location_id: int) -> None:
        validated = validate_location_id(location_id)
        with self._lock:
            conn = self._connect()
            try:
                with conn:
                    conn.execute(
                        """
                        UPDATE tripadvisor_location_ids
                        SET allowlist_done = 1
                        WHERE place_id = ? AND location_id = ? AND status = 'matched'
                        """,
                        (place_id, validated),
                    )
            finally:
                conn.close()

    def put_no_match(self, place_id: str, *, now: datetime | None = None) -> None:
        checked_at = (datetime.now(UTC) if now is None else now).isoformat()
        with self._lock:
            conn = self._connect()
            try:
                with conn:
                    conn.execute(
                        """
                        INSERT INTO tripadvisor_location_ids
                        (place_id, location_id, status, checked_at, allowlist_done)
                        VALUES (?, NULL, 'no_match', ?, 0)
                        ON CONFLICT(place_id) DO UPDATE SET
                            location_id = NULL,
                            status = 'no_match',
                            checked_at = excluded.checked_at,
                            allowlist_done = 0
                        """,
                        (place_id, checked_at),
                    )
            finally:
                conn.close()


def open_shared_tripadvisor_id_store(
    env: Mapping[str, str] | None = None,
) -> TripadvisorLocationIdStore:
    path = default_tripadvisor_id_cache_path(env)
    path.parent.mkdir(parents=True, exist_ok=True)
    return TripadvisorLocationIdStore(db_path=path)
