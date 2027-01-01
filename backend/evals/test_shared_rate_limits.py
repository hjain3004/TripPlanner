"""Rate limits shared by every serving process when the site runs on PostgreSQL."""

from __future__ import annotations

import os
from unittest import mock

import pytest
from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from accounts.db import RateLimitRow
from accounts.store import AccountStore
from api.limits import RateLimiter, SharedRateLimiter, active_limiter, limiter, shared_limiter

needs_postgres = pytest.mark.skipif(
    not os.environ.get("TRIPWISE_TEST_POSTGRES_URL"),
    reason="needs TRIPWISE_TEST_POSTGRES_URL (a PostgreSQL server)",
)


class Clock:
    def __init__(self) -> None:
        self.now = 1_000_000.0

    def __call__(self) -> float:
        return self.now


def test_one_process_counts_in_memory_without_the_database(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("TRIPWISE_DATABASE_URL", raising=False)
    assert active_limiter() is limiter


@needs_postgres
def test_two_processes_share_one_allowance() -> None:
    assert active_limiter() is shared_limiter
    clock = Clock()
    first = SharedRateLimiter(RateLimiter(), clock=clock)
    second = SharedRateLimiter(RateLimiter(), clock=clock)
    rule = [("planning|user:alice", 3, 3600)]
    assert first.check(rule) is None
    assert second.check(rule) is None
    assert first.check(rule) is None
    wait = second.check(rule)  # the fourth, from either process, is refused
    assert wait is not None and 1100 < wait <= 1200
    clock.now += 1200
    assert first.check(rule) is None


@needs_postgres
def test_all_limits_or_none_are_taken() -> None:
    clock = Clock()
    shared = SharedRateLimiter(RateLimiter(), clock=clock)
    assert shared.check([("a", 1, 60)]) is None
    assert shared.check([("b", 5, 60), ("a", 1, 60)]) is not None
    # "b" was not charged for the refused request.
    for _ in range(5):
        assert shared.check([("b", 5, 60)]) is None
    assert shared.check([("b", 5, 60)]) is not None


@needs_postgres
def test_no_address_or_email_is_stored() -> None:
    shared = SharedRateLimiter(RateLimiter(), clock=Clock())
    shared.check([("login|address:203.0.113.7:abc@example.com", 10, 900)])
    with AccountStore.open().engine.connect() as connection:
        keys = connection.execute(select(RateLimitRow.key_hash)).scalars().all()
    assert len(keys) == 1 and "203.0.113.7" not in keys[0] and len(keys[0]) == 64


@needs_postgres
def test_an_unreachable_database_falls_back_to_this_process() -> None:
    fallback = RateLimiter()
    shared = SharedRateLimiter(fallback, clock=Clock())
    broken = OperationalError("SELECT 1", {}, Exception("down"))
    with mock.patch.object(SharedRateLimiter, "_check_shared", side_effect=broken):
        assert shared.check([("x", 1, 60)]) is None
        assert shared.check([("x", 1, 60)]) is not None  # the fallback still limits
