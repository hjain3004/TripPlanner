"""The planning line: a site-wide limit on plans running at once, with a fair queue.

The same behaviour holds in one process (slots in memory) and across processes (slots in
PostgreSQL, run when ``TRIPWISE_TEST_POSTGRES_URL`` is set).
"""

from __future__ import annotations

import os
import threading
from datetime import timedelta
from pathlib import Path

import pytest

from accounts.store import WORKER_STALE_AFTER, AccountStore
from api.job_manager import JobManager, PlanningCapacityError

needs_postgres = pytest.mark.skipif(
    not os.environ.get("TRIPWISE_TEST_POSTGRES_URL"),
    reason="needs TRIPWISE_TEST_POSTGRES_URL (a PostgreSQL server)",
)


@pytest.fixture
def limits(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TRIPWISE_MAX_PLANNING_JOBS", "2")
    monkeypatch.setenv("TRIPWISE_PLANNING_QUEUE_MAX", "2")
    monkeypatch.setenv("TRIPWISE_MAX_PLANNING_JOBS_PER_USER", "1")


def test_plans_past_the_limit_wait_in_line_and_start_in_order(limits: None) -> None:
    manager = JobManager()
    for n in range(4):
        manager.reserve_slot(f"job-{n}", f"user:{n}")
    assert [manager.queue_position(f"job-{n}") for n in range(4)] == [None, None, 1, 2]
    with pytest.raises(PlanningCapacityError) as full:
        manager.reserve_slot("job-5", "user:5")
    assert full.value.scope == "total"

    assert manager.wait_for_turn("job-0", timeout_s=0) is True
    assert manager.wait_for_turn("job-2", timeout_s=0) is False  # still two running
    manager.release_slot("job-0")
    assert manager.wait_for_turn("job-2", timeout_s=1) is True
    assert manager.queue_position("job-3") == 1


def test_one_person_cannot_fill_the_line(limits: None) -> None:
    manager = JobManager()
    manager.reserve_slot("a-1", "user:a")
    with pytest.raises(PlanningCapacityError) as mine:
        manager.reserve_slot("a-2", "user:a")
    assert mine.value.scope == "owner"


def test_a_plan_that_waits_too_long_is_given_up(limits: None) -> None:
    manager = JobManager()
    for n in range(3):
        manager.reserve_slot(f"job-{n}", f"user:{n}")
    assert manager.wait_for_turn("job-2", timeout_s=0.1) is False


def test_a_waiting_plan_of_a_deleted_account_stops(limits: None) -> None:
    from api.job_manager import JobCancelledError

    manager = JobManager()
    for n in range(2):
        manager.reserve_slot(f"job-{n}", f"user:{n}")
    manager.reserve_slot("gone", "user:gone")
    manager.forget_user("gone")
    with pytest.raises(JobCancelledError):
        manager.wait_for_turn("gone", timeout_s=1)


@needs_postgres
def test_the_limit_holds_across_processes(limits: None, tmp_path: Path) -> None:
    """Two serving processes share one line through the database."""
    first, second = JobManager("process-a"), JobManager("process-b")
    store = AccountStore.open(tmp_path / "ignored.sqlite")
    now = first._now()
    store.heartbeat_worker("process-a", now=now)
    store.heartbeat_worker("process-b", now=now)
    first.reserve_slot("a-1", "user:1")
    second.reserve_slot("b-1", "user:2")
    second.reserve_slot("b-2", "user:3")  # both slots taken: waits, whichever process asks
    assert store.planning_slot_counts() == (2, 1)
    assert second.queue_position("b-2") == 1
    assert second.wait_for_turn("b-2", timeout_s=0) is False
    first.release_slot("a-1")
    assert second.wait_for_turn("b-2", timeout_s=1) is True
    assert store.planning_slot_counts() == (2, 0)


@needs_postgres
def test_a_stopped_process_gives_its_slots_back(limits: None, tmp_path: Path) -> None:
    alive, stopped = JobManager("alive"), JobManager("stopped")
    store = AccountStore.open(tmp_path / "ignored.sqlite")
    now = alive._now()
    store.heartbeat_worker("alive", now=now)
    store.heartbeat_worker("stopped", now=now - WORKER_STALE_AFTER - timedelta(seconds=1))
    stopped.reserve_slot("s-1", "user:1")
    stopped.reserve_slot("s-2", "user:2")
    alive.reserve_slot("a-1", "user:3")  # the stopped process's two slots are dropped first
    assert alive.wait_for_turn("a-1", timeout_s=0) is True
    assert store.planning_slot_counts() == (1, 0)


@needs_postgres
def test_fifty_plans_at_once_across_four_processes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The owner's target: 50 plans running at once, 50 more waiting, none lost."""
    monkeypatch.setenv("TRIPWISE_MAX_PLANNING_JOBS", "50")
    monkeypatch.setenv("TRIPWISE_PLANNING_QUEUE_MAX", "100")
    managers = [JobManager(f"process-{n}") for n in range(4)]
    store = AccountStore.open(tmp_path / "ignored.sqlite")
    for manager in managers:
        store.heartbeat_worker(manager.process_id, now=manager._now())
    started: list[str] = []
    guard = threading.Lock()
    release = threading.Event()

    errors: list[BaseException] = []

    def plan(n: int) -> None:
        try:
            _plan(n)
        except BaseException as exc:  # surfaced by the assertion below
            errors.append(exc)

    def _plan(n: int) -> None:
        manager = managers[n % 4]
        job_id = f"job-{n}"
        manager.reserve_slot(job_id, f"user:{n}")
        if manager.wait_for_turn(job_id, timeout_s=30):
            with guard:
                started.append(job_id)
            release.wait(30)
            manager.release_slot(job_id)

    threads = [threading.Thread(target=plan, args=(n,)) for n in range(100)]
    for thread in threads:
        thread.start()
    deadline = 20.0
    while deadline > 0 and store.planning_slot_counts() != (50, 50):
        threading.Event().wait(0.1)
        deadline -= 0.1
    threading.Event().wait(1.5)  # a few polls: nobody else may start while all 50 run
    assert errors == []
    assert len(started) == 50
    assert store.planning_slot_counts() == (50, 50)
    release.set()
    for thread in threads:
        thread.join(60)
    assert len(started) == 100
    assert store.planning_slot_counts() == (0, 0)


def test_several_processes_need_the_shared_database() -> None:
    from api.runtime_config import validate_runtime_config

    def problems(env: dict[str, str]) -> list[str]:
        return [issue.variable for issue in validate_runtime_config(env)]

    assert problems({"TRIPWISE_WEB_WORKERS": "4"}) == ["TRIPWISE_WEB_WORKERS"]
    shared = {"TRIPWISE_WEB_WORKERS": "4", "TRIPWISE_DATABASE_URL": "postgresql://u@h/db"}
    assert problems(shared) == []
    assert problems(shared | {"TRIPWISE_ANONYMOUS_PLANNING": "on"}) == ["TRIPWISE_WEB_WORKERS"]
    assert problems({"TRIPWISE_DATABASE_URL": "sqlite:///x.db"}) == ["TRIPWISE_DATABASE_URL"]
    assert problems({"TRIPWISE_PLANNING_QUEUE_MAX": "0"}) == []
    assert problems({"TRIPWISE_PLANNING_QUEUE_MAX": "-1"}) == ["TRIPWISE_PLANNING_QUEUE_MAX"]
