"""The reference database must be usable whatever order the first requests arrive in."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

import core.db as core_db


@pytest.mark.parametrize("leftover", [None, b"", b"not a database at all, just some bytes" * 40])
def test_missing_empty_or_damaged_data_is_rebuilt(tmp_path: Path, leftover: bytes | None) -> None:
    db_path = tmp_path / "tripwise.sqlite"
    if leftover is not None:
        db_path.write_bytes(leftover)
    assert core_db.load_seeded_kb(db_path).cards()
    assert [p.name for p in tmp_path.iterdir()] == ["tripwise.sqlite"]


def test_simultaneous_first_requests_all_get_the_full_data(tmp_path: Path) -> None:
    db_path = tmp_path / "tripwise.sqlite"
    with ThreadPoolExecutor(8) as pool:
        sizes = {len(kb.cards()) for kb in pool.map(core_db.load_seeded_kb, [db_path] * 8)}
    assert len(sizes) == 1 and sizes.pop() > 0


def test_data_already_there_is_not_replaced(tmp_path: Path) -> None:
    db_path = tmp_path / "tripwise.sqlite"
    core_db.seed_database(db_path=db_path)
    before = db_path.stat()
    core_db.load_seeded_kb(db_path)
    assert db_path.stat().st_ino == before.st_ino
