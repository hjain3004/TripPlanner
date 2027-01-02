"""Access rules, limits and account controls, with the real limit values."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import Request
from fastapi.testclient import TestClient
from sqlalchemy import inspect

from accounts.store import AccountStore
from agents.claude_client import AnthropicMessagesClient
from agents.llm import HostedFreeTier, ScriptedLLMClient
from api import access, limits, main
from api.auth import CSRF_COOKIE, CSRF_HEADER, SESSION_COOKIE, get_store, now_utc
from api.job_manager import job_manager
from api.limits import RateLimiter, client_address
from api.main import app, get_llm, get_trace_dir
from api.runtime_config import validate_runtime_config

PASSWORD = "correct horse battery"
NEW_PASSWORD = "a different long passphrase"


@pytest.fixture
def store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[AccountStore]:
    opened = AccountStore.open(tmp_path / "accounts.sqlite")
    app.dependency_overrides[get_store] = lambda: opened
    app.dependency_overrides[get_llm] = lambda: ScriptedLLMClient({})
    app.dependency_overrides[get_trace_dir] = lambda: tmp_path / "traces"
    monkeypatch.setenv("TRIPWISE_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("TRIPWISE_MAX_PLANNING_JOBS")
    monkeypatch.delenv("TRIPWISE_MAX_PLANNING_JOBS_PER_USER")
    yield opened
    app.dependency_overrides.clear()


def _client() -> TestClient:
    return TestClient(app, base_url="https://testserver", raise_server_exceptions=False)


def _signed_in(email: str = "a@example.com") -> tuple[TestClient, dict[str, str]]:
    client = _client()
    body = {"email": email, "password": PASSWORD}
    client.post("/auth/register", json=body)
    assert client.post("/auth/login", json=body).status_code == 200
    return client, {CSRF_HEADER: client.cookies[CSRF_COOKIE]}


OPEN_ROUTES = [
    ("/plan", {"raw_request": "x"}),
    ("/places/search", {"destination": "SIN"}),
    ("/plan/recompute", {}),
    ("/plan/refresh-prose", {}),
    *[
        (path, {})
        for path in app.openapi()["paths"]
        if path.startswith(("/advisor/", "/opt/"))
    ],
]


@pytest.mark.parametrize(("path", "body"), OPEN_ROUTES)
def test_production_refuses_signed_out_visitors_unless_allowed(
    store: AccountStore, monkeypatch: pytest.MonkeyPatch, path: str, body: dict[str, Any]
) -> None:
    monkeypatch.setenv("TRIPWISE_ENV", "production")
    refused = _client().post(path, json=body)
    assert refused.status_code == 401
    monkeypatch.setenv("TRIPWISE_ANONYMOUS_PLANNING", "on")
    assert _client().post(path, json=body).status_code != 401


def test_every_other_route_needs_a_session(store: AccountStore) -> None:
    public = {"/health", "/plan/{job_id}", "/auth/register", "/auth/login", "/auth/logout"}
    public |= {"/auth/config", "/auth/clerk"}  # how to sign in; Clerk proves who it is itself
    public |= {"/planning/options", "/planning/places"}  # reference lists only
    public |= {path for path, _body in OPEN_ROUTES}
    for path, operations in app.openapi()["paths"].items():
        if path in public:
            continue
        for method in operations:
            url = path.replace("{revision}", "1").replace("{section}", "flight")
            response = _client().request(method, url, json={})
            assert response.status_code == 401, (method, path)


def test_a_signed_out_visitor_never_gets_a_paid_model(monkeypatch: pytest.MonkeyPatch) -> None:
    paid = AnthropicMessagesClient.__new__(AnthropicMessagesClient)
    assert not isinstance(access.signed_out_llm(paid), AnthropicMessagesClient)
    hosted = HostedFreeTier()
    assert access.signed_out_llm(hosted) is hosted
    monkeypatch.setenv("TRIPWISE_ENV", "production")
    assert not isinstance(access.signed_out_llm(hosted), HostedFreeTier)


def test_a_job_is_readable_only_by_its_owner(
    store: AccountStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(main, "_run_job", lambda *_a, **_k: None)
    owner, csrf = _signed_in()
    assert owner.post("/plan", json={"raw_request": "x"}).status_code == 403  # no CSRF token
    job_id = owner.post("/plan", json={"raw_request": "x"}, headers=csrf).json()["job_id"]
    other, _ = _signed_in("b@example.com")
    assert owner.get(f"/plan/{job_id}").status_code == 200
    assert other.get(f"/plan/{job_id}").status_code == 404
    assert _client().get(f"/plan/{job_id}").status_code == 404


def test_signed_out_results_expire(store: AccountStore, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(main, "_run_job", lambda *_a, **_k: None)
    client = _client()
    job_id = client.post("/plan", json={"raw_request": "x"}).json()["job_id"]
    job_manager.complete(job_id, "failed")
    assert client.get(f"/plan/{job_id}").status_code == 200
    job_manager._memory[job_id].touched_at -= 7 * 3600
    assert client.get(f"/plan/{job_id}").status_code == 404


def test_planning_capacity_per_person_and_in_total(
    store: AccountStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    gate = threading.Event()

    def slow_job(job_id: str, *_a: object, **_k: object) -> None:
        gate.wait(10)
        job_manager.release_slot(job_id)

    monkeypatch.setattr(main, "_run_job", slow_job)
    # Two running and no line: the third person is told it is busy straight away.
    monkeypatch.setenv("TRIPWISE_MAX_PLANNING_JOBS", "2")
    monkeypatch.setenv("TRIPWISE_PLANNING_QUEUE_MAX", "0")
    people = [_signed_in(f"{name}@example.com") for name in "abc"]

    def start(who: int) -> Any:
        client, csrf = people[who]
        return client.post("/plan", json={"raw_request": "x"}, headers=csrf)

    try:
        assert start(0).status_code == 202
        again = start(0)
        assert (again.status_code, again.json()["detail"]["code"]) == (429, "PLANNING_IN_PROGRESS")
        assert start(1).status_code == 202
        busy = start(2)
        assert (busy.status_code, busy.json()["detail"]["code"]) == (503, "PLANNING_BUSY")
        assert int(busy.headers["Retry-After"]) > 0
    finally:
        gate.set()


def test_rate_limits_count_accounts_and_addresses(
    store: AccountStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TRIPWISE_RATE_LIMITS", "on")
    client = _client()
    body = {"email": "x@example.com", "password": PASSWORD}
    codes = [client.post("/auth/login", json=body).status_code for _ in range(11)]
    assert codes == [401] * 10 + [429]
    refused = client.post("/auth/login", json=body)
    assert refused.json()["detail"]["code"] == "RATE_LIMITED"
    assert int(refused.headers["Retry-After"]) > 0
    # A different email from the same address is stopped by the address limit later on.
    others = [
        client.post(
            "/auth/login", json={"email": f"{n}@example.com", "password": PASSWORD}
        ).status_code
        for n in range(21)
    ]
    assert others == [401] * 20 + [429]


def test_limiter_refills_evenly_and_never_half_counts() -> None:
    now = [0.0]
    limiter = RateLimiter(clock=lambda: now[0])
    assert [limiter.check([("k", 2, 10)]) for _ in range(2)] == [None, None]
    assert limiter.check([("fresh", 1, 10), ("k", 2, 10)]) == pytest.approx(5)
    assert limiter.check([("fresh", 1, 10)]) is None  # the refused request took nothing from it
    now[0] = 5.0
    assert limiter.check([("k", 2, 10)]) is None
    assert limiter.check([("k", 2, 10)]) is not None


def _request(peer: str, *forwarded: str) -> Request:
    headers = [(b"x-forwarded-for", value.encode()) for value in forwarded]
    return Request({"type": "http", "client": (peer, 1), "headers": headers})


def test_client_address_ignores_what_the_client_claims(monkeypatch: pytest.MonkeyPatch) -> None:
    assert client_address(_request("9.9.9.9", "1.1.1.1")) == "9.9.9.9"  # no proxy configured
    monkeypatch.setenv("TRIPWISE_BEHIND_PROXY", "1")
    assert client_address(_request("172.18.0.4", "1.1.1.1, 9.9.9.9")) == "9.9.9.9"
    assert client_address(_request("172.18.0.4", "1.1.1.1", "9.9.9.9")) == "9.9.9.9"
    assert client_address(_request("172.18.0.4", "garbage")) == "172.18.0.4"
    a, b = (client_address(_request("::1", f"2001:db8:1:2::{n}")) for n in (1, 2))
    assert a == b == "2001:db8:1:2::/64"


def test_exact_solves_take_turns_and_an_unproven_answer_is_not_a_crash(
    store: AccountStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    from api import opt_v2

    trip = {"booking_date": "2027-01-01", "trip_start_date": "2027-02-01", "lines": []}
    body = {"trip": trip, "wallet": {"card_ids": []}}

    def out_of_time(*_a: object, **_k: object) -> None:
        raise RuntimeError("solver did not prove an optimum: FEASIBLE")

    monkeypatch.setattr(opt_v2, "allocate", out_of_time)
    monkeypatch.setattr(access, "SOLVER_WAIT_S", 0.1)
    unsolved = _client().post("/opt/explain-audit", json=body)
    assert unsolved.status_code == 422 and "No proven answer" in unsolved.text
    assert access._solver.acquire(blocking=False)  # the turn was handed back
    try:
        busy = _client().post("/opt/explain-audit", json=body)
    finally:
        access._solver.release()
    assert (busy.status_code, busy.json()["detail"]["code"]) == (503, "PLANNING_BUSY")


def test_oversized_and_misshapen_bodies_are_refused(store: AccountStore) -> None:
    client = _client()
    big = b'{"raw_request": "' + b"a" * limits.MAX_BODY_BYTES + b'"}'
    json_type = {"content-type": "application/json"}
    assert client.post("/plan", content=big, headers=json_type).status_code == 413
    chunks = (big[i : i + 65536] for i in range(0, len(big), 65536))  # no Content-Length
    assert client.post("/plan", content=chunks, headers=json_type).status_code == 413
    login = b'{"email": "' + b"a" * 20_000 + b'"}'
    assert client.post("/auth/login", content=login, headers=json_type).status_code == 413
    assert client.post("/plan", json={"raw_request": "a" * 9000}).status_code in {413, 422}
    many = {"wallet": {"card_ids": ["x"] * 500}}
    assert client.post("/opt/optimize-v2", json=many).status_code == 413
    # How deep the parser gets depends on the thread's stack: it gives up (400) or reads to the
    # end and finds the body invalid (422). Either way it is refused and nothing crashes.
    for nested in (b"[" * 100_000, b"[" * 100_000 + b"]" * 100_000):
        refused = client.post("/opt/optimize-v2", content=nested, headers=json_type)
        assert refused.status_code in {400, 422}


def test_invalid_credentials_input_is_refused_without_echo(store: AccountStore) -> None:
    client = _client()
    short = client.post("/auth/register", json={"email": "a@example.com", "password": "hunter2"})
    assert short.status_code == 422 and "hunter2" not in short.text
    for email in ("plain", "a@b", "a b@c.d", "a\x00@c.de", "a@c.de\x00", "\ud800@c.de"):
        raw = json.dumps({"email": email, "password": PASSWORD})  # escapes what UTF-8 cannot carry
        answer = client.post(
            "/auth/register", content=raw, headers={"content-type": "application/json"}
        )
        assert answer.status_code == 422, email


# --- account controls --------------------------------------------------------------------- #


def test_account_controls_need_session_csrf_and_password(store: AccountStore) -> None:
    client, csrf = _signed_in()
    bodies: dict[str, dict[str, str]] = {
        "/account/export": {},
        "/account/password": {"current_password": "wrong wrong", "new_password": NEW_PASSWORD},
        "/account/delete": {"password": "wrong wrong"},
    }
    for path, body in bodies.items():
        assert _client().post(path, json=body).status_code == 401
        assert client.post(path, json=body).status_code == 403
        assert client.post(path, json=body, headers={CSRF_HEADER: b"wr\xf6ng"}).status_code == 403
    for path in ("/account/password", "/account/delete"):
        refused = client.post(path, json=bodies[path], headers=csrf)
        assert refused.json()["detail"]["code"] == "PASSWORD_INCORRECT"
    assert client.get("/auth/me").status_code == 200


def test_export_is_a_download_of_the_persons_own_data(store: AccountStore) -> None:
    client, csrf = _signed_in()
    _signed_in("other@example.com")
    client.post("/account/wallet", json={"card_id": "hdfc-infinia", "nickname": "Mine"},
                headers=csrf)
    answer = client.post("/account/export", headers=csrf)
    assert answer.status_code == 200
    assert 'attachment; filename="cardinerary-data-' in answer.headers["content-disposition"]
    assert answer.headers["cache-control"] == "no-store"
    assert [e["nickname"] for e in answer.json()["wallet_entries"]] == ["Mine"]
    assert len(answer.json()["sign_ins"]) == 1
    for secret in ("argon2", "token_hash", "other@example.com"):
        assert secret not in answer.text


def test_changing_the_password_ends_every_other_session(store: AccountStore) -> None:
    here, csrf = _signed_in()
    there, _ = _signed_in()
    old_token = here.cookies[SESSION_COOKIE]
    body = {"current_password": PASSWORD, "new_password": NEW_PASSWORD}
    assert here.post("/account/password", json=body, headers=csrf).status_code == 204
    assert here.get("/auth/me").status_code == 200
    assert there.get("/auth/me").status_code == 401
    assert store.session_for_token(old_token, now=now_utc()) is None
    login = {"email": "a@example.com", "password": PASSWORD}
    assert _client().post("/auth/login", json=login).status_code == 401
    assert _client().post("/auth/login", json=login | {"password": NEW_PASSWORD}).is_success


def test_deleting_the_account_removes_everything_and_stops_its_jobs(
    store: AccountStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    started, resume, ended = threading.Event(), threading.Event(), threading.Event()
    stages: list[int] = []

    def slow_pipeline(*_a: object, on_stage: Any, **_k: object) -> None:
        on_stage(1, "intake")
        started.set()
        resume.wait(10)
        try:
            on_stage(2, "itinerary")
            stages.append(2)
        finally:
            ended.set()

    monkeypatch.setattr(main, "run_pipeline", slow_pipeline)
    client, csrf = _signed_in()
    user_id = client.get("/auth/me").json()["id"]
    client.post("/account/wallet", json={"card_id": "hdfc-infinia", "nickname": "Mine"},
                headers=csrf)
    client.post("/planning/sessions", headers=csrf)
    job_id = client.post("/plan", json={"raw_request": "x"}, headers=csrf).json()["job_id"]
    assert started.wait(10)

    gone = client.post("/account/delete", json={"password": PASSWORD}, headers=csrf)
    assert gone.status_code == 204
    resume.set()
    assert ended.wait(10) and stages == []  # stopped at the next stage
    assert client.get("/auth/me").status_code == 401
    assert job_manager.get_job(job_id, store) is None
    with store._engine.connect() as db:
        for table in inspect(db).get_table_names():
            for row in db.exec_driver_sql(f'SELECT * FROM "{table}"'):
                assert user_id not in str(row) and "a@example.com" not in str(row), table
    if store._engine.dialect.name == "sqlite":
        # Nor is it still readable in the unused pages of the file.
        assert user_id.encode() not in (tmp_path / "accounts.sqlite").read_bytes()


# --- races ----------------------------------------------------------------------------------- #


def test_parallel_wrong_passwords_are_all_counted(store: AccountStore) -> None:
    _signed_in()

    def guess() -> None:
        store.authenticate("a@example.com", "wrong wrong wrong", now=now_utc())

    threads = [threading.Thread(target=guess) for _ in range(10)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert store.authenticate("a@example.com", PASSWORD, now=now_utc()) is None  # locked


def test_a_request_in_flight_cannot_revive_a_revoked_session(
    store: AccountStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _ = _signed_in()
    token = client.cookies[SESSION_COOKIE]
    later = now_utc() + timedelta(minutes=5)
    from accounts import store as store_module

    real_copy = store_module.SessionRecord.model_copy

    def revoke_first(self: Any, **kwargs: Any) -> Any:
        if "last_seen_at" in kwargs.get("update", {}):
            monkeypatch.setattr(store_module.SessionRecord, "model_copy", real_copy)
            store.revoke_session(self.id, now=later)
        return real_copy(self, **kwargs)

    monkeypatch.setattr(store_module.SessionRecord, "model_copy", revoke_first)
    store.session_for_token(token, now=later)
    assert store.session_for_token(token, now=later) is None


def test_production_startup_refuses_unsafe_limit_settings(tmp_path: Path) -> None:
    base = {"TRIPWISE_ENV": "production", "TRIPWISE_DATA_DIR": str(tmp_path)}
    assert validate_runtime_config(base) == []
    for name, value in (
        ("TRIPWISE_RATE_LIMITS", "off"),
        ("TRIPWISE_ANONYMOUS_PLANNING", "yes"),
        ("TRIPWISE_MAX_PLANNING_JOBS", "0"),
        ("TRIPWISE_BEHIND_PROXY", "true"),
    ):
        assert [i.variable for i in validate_runtime_config(base | {name: value})] == [name]
