"""Red-team phase three: accounts, request checking and safe repeats (AUTH-02..09, API-01..14)."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from accounts.models import User
from accounts.store import AccountStore, DuplicateEmailError
from api.auth import CSRF_COOKIE, CSRF_HEADER, SESSION_COOKIE, get_store, now_utc
from api.main import app, get_llm
from evals.a4_support import (
    PlanningKit,
    confirm,
    csrf,
    finished_plan,
    set_job_fields,
    signed_in_client,
    wait_for_job,
)

PASSWORD = "correct horse battery"
TRIP = {
    "origin": "DEL",
    "destination": "SIN",
    "start_date": "2026-11-01",
    "end_date": "2026-11-05",
    "travelers": 2,
}


@pytest.fixture
def store(tmp_path: Path) -> Any:
    opened = AccountStore.open(tmp_path / "accounts.sqlite")
    app.dependency_overrides[get_store] = lambda: opened
    yield opened
    app.dependency_overrides.clear()


def _client() -> TestClient:
    return TestClient(app, base_url="https://testserver")


def _join(email: str) -> TestClient:
    client = _client()
    body = {"email": email, "password": PASSWORD}
    assert client.post("/auth/register", json=body).status_code == 201
    assert client.post("/auth/login", json=body).status_code == 200
    return client


def _user(store: AccountStore, email: str) -> User:
    user = store.get_user_by_email(email)
    assert user is not None
    return user


# --- accounts ---------------------------------------------------------------------------- #


def test_a_disabled_account_cannot_sign_in(store: AccountStore) -> None:
    from sqlalchemy.orm import Session

    from accounts.db import UserRow

    _join("off@example.com")
    user = _user(store, "off@example.com")
    with Session(store._engine) as db:
        row = db.get(UserRow, user.id)
        assert row is not None
        row.payload = user.model_copy(update={"status": "disabled"}).model_dump_json()
        db.commit()
    client = _client()
    answer = client.post("/auth/login", json={"email": user.email, "password": PASSWORD})
    assert (answer.status_code, answer.json()) == (401, {"detail": "Invalid credentials"})
    assert not client.cookies


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/places/search", {"destination": "SIN"}),
        ("/advisor/ask", {"question": "audit my wallet"}),
        ("/advisor/deals", {}),
        ("/opt/optimize-v2", {}),
        ("/plan/recompute", {}),
        ("/plan/refresh-prose", {}),
    ],
)
def test_open_routes_check_the_token_once_signed_in(
    store: AccountStore, path: str, body: dict[str, Any]
) -> None:
    client = _join("csrf@example.com")
    assert client.post(path, json=body).status_code == 403
    assert client.post(path, json=body, headers={CSRF_HEADER: "x"}).status_code == 403
    assert client.post(path, json=body, headers=csrf(client)).status_code != 403
    assert _client().post(path, json=body).status_code != 403


def test_the_token_belongs_to_one_session(store: AccountStore) -> None:
    alice, bob = _join("alice@example.com"), _join("bob@example.com")
    session = alice.cookies[SESSION_COOKIE]
    for planted in (bob.cookies[CSRF_COOKIE], "x"):
        thief = _client()
        thief.cookies.set(SESSION_COOKIE, session)
        thief.cookies.set(CSRF_COOKIE, planted)
        assert thief.post("/account/export", headers={CSRF_HEADER: planted}).status_code == 403
    assert alice.post("/account/export", headers=csrf(alice)).status_code == 200


def test_an_older_session_gets_its_own_token(store: AccountStore) -> None:
    client = _join("older@example.com")
    old = _client()
    old.cookies.set(SESSION_COOKIE, client.cookies[SESSION_COOKIE])
    assert old.get("/auth/me").status_code == 200
    assert old.cookies[CSRF_COOKIE] == client.cookies[CSRF_COOKIE]


def test_a_taken_address_takes_as_long_to_refuse(store: AccountStore) -> None:
    taken: list[float] = []
    for _ in range(2):
        started = time.perf_counter()
        client = _client()
        client.post("/auth/register", json={"email": "same@example.com", "password": PASSWORD})
        taken.append(time.perf_counter() - started)
    assert taken[1] > taken[0] / 3


def test_clearing_cookies_keeps_their_protection(store: AccountStore) -> None:
    client = _join("out@example.com")
    answer = client.post("/auth/logout", headers=csrf(client))
    cleared = {c.split("=")[0]: c.lower() for c in answer.headers.get_list("set-cookie")}
    assert "secure" in cleared[SESSION_COOKIE] and "httponly" in cleared[SESSION_COOKIE]
    assert "secure" in cleared[CSRF_COOKIE]


def test_signing_in_again_ends_the_session_it_replaces(store: AccountStore) -> None:
    client = _join("again@example.com")
    first = client.cookies[SESSION_COOKIE]
    client.post("/auth/login", json={"email": "again@example.com", "password": PASSWORD})
    assert store.session_for_token(first, now=now_utc()) is None
    assert client.get("/auth/me").status_code == 200


@pytest.mark.parametrize(
    ("email", "password"),
    [
        ("a\u200bb@example.com", PASSWORD),
        ("a\u202eb@example.com", PASSWORD),
        ("dot@..c", PASSWORD),
        ("ok@example.com", " " * 12),
        ("ok@example.com", "\x00" * 12),
    ],
)
def test_unusable_addresses_and_passwords_are_refused(
    store: AccountStore, email: str, password: str
) -> None:
    answer = _client().post("/auth/register", json={"email": email, "password": password})
    assert answer.status_code == 422


def test_one_address_has_one_spelling(store: AccountStore) -> None:
    _join("cafe\u0301@example.com")
    again = {"email": "caf\u00e9@example.com", "password": PASSWORD}
    assert _client().post("/auth/register", json=again).status_code == 409
    assert _client().post("/auth/login", json=again).status_code == 200


def test_a_failed_sign_up_leaves_nothing_behind(
    store: AccountStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    from accounts import store as module

    def fails(*_: Any, **__: Any) -> Any:
        raise OSError("no space left on device")

    with monkeypatch.context() as patch:
        patch.setattr(module, "UserCredentialRow", fails)
        with pytest.raises(OSError):
            store.register_user(email="half@example.com", password=PASSWORD, now=now_utc())
    store.register_user(email="half@example.com", password=PASSWORD, now=now_utc())
    with pytest.raises(DuplicateEmailError):
        store.register_user(email="half@example.com", password=PASSWORD, now=now_utc())


# --- request checking -------------------------------------------------------------------- #


def test_whole_number_fields_take_whole_numbers_only(store: AccountStore) -> None:
    client = _join("numbers@example.com")
    card = {"card_id": "axis-atlas", "nickname": "Atlas"}
    bad: list[tuple[str, dict[str, Any]]] = [
        ("/account/wallet", {**card, "statement_day": True}),
        ("/account/wallet", {**card, "statement_day": 1.0}),
        ("/account/wallet", {**card, "statement_day": "15"}),
        ("/account/wallet", {**card, "points_balances": {"axis-atlas": True}}),
        ("/places/search", {"destination": "SIN", "limit": True}),
        ("/advisor/ask", {"question": "audit", "points_balances": {"axis-atlas": 2**53}}),
        (
            "/opt/diagnose-infeasibility",
            {
                "kind": "transfer",
                "target_program_id": "lionmiles",
                "required_miles": True,
                "wallet": {"card_ids": ["hdfc-infinia"]},
            },
        ),
    ]
    for path, body in bad:
        answer = client.post(path, json=body, headers=csrf(client))
        assert answer.status_code == 422, (path, body, answer.text)
    good = client.post("/account/wallet", json={**card, "statement_day": 15}, headers=csrf(client))
    assert good.status_code == 201


def test_every_request_body_refuses_loose_numbers() -> None:
    from typing import get_args

    from fastapi.routing import APIRoute

    from core.strict import WholeNumbers

    def routes(found: Any) -> Any:
        for route in found:
            if isinstance(route, APIRoute):
                yield route
            elif hasattr(route, "original_router"):
                yield from routes(route.original_router.routes)

    checked = 0
    for route in routes(app.routes):
        if route.body_field is not None:
            body = route.body_field.field_info.annotation
            for model in get_args(body) or (body,):
                assert issubclass(model, WholeNumbers), route.path
                checked += 1
    assert checked > 30


@pytest.mark.parametrize("name", ["A\x00B", "A\r\nB", "A\x1b[31m", "A\x7f"])
def test_a_card_name_has_no_control_characters(store: AccountStore, name: str) -> None:
    client = _join("names@example.com")
    body = {"card_id": "axis-atlas", "nickname": name}
    assert client.post("/account/wallet", json=body, headers=csrf(client)).status_code == 422


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/auth/register", {"email": "x@example.com", "password": PASSWORD, "is_admin": True}),
        ("/plan", {"raw_request": "Delhi to Singapore", "discount_minor": 1}),
        ("/places/search", {"destination": "SIN", "extra": True}),
    ],
)
def test_unknown_fields_are_refused(store: AccountStore, path: str, body: dict[str, Any]) -> None:
    assert _client().post(path, json=body).status_code == 422


def test_absurd_rates_and_amounts_are_refused(store: AccountStore) -> None:
    stay = {
        "kind": "luxury_stay",
        "program_id": "marriott-bonvoy",
        "nightly_cash_rates_minor": [20_000],
        "nightly_points": [10_000],
        "hotel_point_value_micro_major": 7_000,
    }
    fare = {
        "origin": "JFK",
        "destination": "LHR",
        "travel_date": "2027-06-01",
        "cash_fare_minor": 100_000,
    }
    client = _client()
    for path, body in (
        ("/advisor/hotel-arbitrage", {**stay, "cash_taxes_bp": 10_001}),
        ("/advisor/hotel-arbitrage", {**stay, "nightly_cash_rates_minor": [10**13]}),
        ("/advisor/award-roadmap", {**fare, "transfer_bonus_bp": 10_001}),
        ("/advisor/award-roadmap", {**fare, "cash_fare_minor": 10**35}),
    ):
        assert client.post(path, json=body).status_code == 422, body
    assert client.post("/advisor/hotel-arbitrage", json=stay).status_code == 200


def test_a_refused_question_names_no_internal_model(store: AccountStore) -> None:
    body = {"question": "audit my wallet", "points_balances": {"hdfc-infinia": -999}}
    answer = _client().post("/advisor/ask", json=body)
    assert answer.status_code == 422
    assert "HeldCardPointsConfig" not in answer.text and "-999" not in answer.text


# --- plans and interviews ---------------------------------------------------------------- #


def test_the_wallet_never_holds_more_than_its_limit(store: AccountStore) -> None:
    from api.wallet import MAX_WALLET_ENTRIES

    client = _join("full@example.com")
    user = _user(store, "full@example.com")
    for n in range(MAX_WALLET_ENTRIES - 2):
        store.add_wallet_entry(
            user_id=user.id, card_id="axis-atlas", nickname=str(n), now=now_utc()
        )
    body = {"card_id": "axis-atlas", "nickname": "race"}
    with ThreadPoolExecutor(8) as pool:
        codes = list(
            pool.map(
                lambda _: client.post(
                    "/account/wallet", json=body, headers=csrf(client)
                ).status_code,
                range(8),
            )
        )
    assert codes.count(201) == 2 and codes.count(409) == 6
    assert len(store.wallet_entries(user.id)) == MAX_WALLET_ENTRIES


def test_an_event_id_cannot_mean_two_things(store: AccountStore) -> None:
    client = _join("event@example.com")
    session = client.post("/planning/sessions", headers=csrf(client)).json()
    base = f"/planning/sessions/{session['id']}"

    def answer(destination: str, version: int) -> Any:
        return client.post(
            f"{base}/answers",
            json={
                "question_id": "trip_essentials",
                "expected_version": version,
                "payload": {**TRIP, "destination": destination},
                "client_event_id": "one",
            },
            headers=csrf(client),
        )

    assert answer("SIN", session["version"]).status_code == 200
    assert answer("SIN", session["version"]).status_code == 200  # a plain retry
    changed = answer("BKK", session["version"])
    assert (changed.status_code, changed.json()["detail"]["code"]) == (409, "IDEMPOTENCY_CONFLICT")
    back = client.post(
        f"{base}/back",
        json={"expected_version": session["version"] + 1, "client_event_id": "one"},
        headers=csrf(client),
    )
    assert back.status_code == 409


def test_interview_lists_are_bounded() -> None:
    from pydantic import ValidationError

    from planning.answers import (
        ExperiencesFoodPayload,
        HardConstraintsPayload,
        PurposePartyPayload,
        StayPreferencesPayload,
    )

    many, long = ["x"] * 51, ["x" * 501]
    for model, fields, name in (
        (StayPreferencesPayload, {"location_price_tradeoff": "balanced"}, "lodging_styles"),
        (ExperiencesFoodPayload, {"iconic_local_balance": "balanced"}, "interests"),
        (HardConstraintsPayload, {"has_constraints": True}, "dietary"),
    ):
        for value in (many, long):
            with pytest.raises(ValidationError):
                model.model_validate({**fields, name: value})
    with pytest.raises(ValidationError):
        PurposePartyPayload.model_validate(
            {"purpose": "family", "adults": 1, "children_ages": [5] * 21}
        )


@pytest.fixture
def planned(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Any:
    kit = PlanningKit(monkeypatch, tmp_path)
    client, store = signed_in_client(tmp_path)
    session, job = finished_plan(client, kit)
    yield kit, client, store, session, job
    app.dependency_overrides.clear()


def test_the_summary_describes_amounts_worked_out_here(planned: Any) -> None:
    kit, client, _, _, job = planned
    kit.queue_run()
    app.dependency_overrides[get_llm] = lambda: kit.llm
    report = job["report"]
    kernel = {"optimizer_result": report["optimizer_result"], "transfers": []}
    forged = {
        **kernel["optimizer_result"],
        "discounts_minor": 99_999_999,
        "effective_cost_minor": 0,
    }
    body = {
        "job_id": None,
        "trip_spec": report["trip_spec"],
        "itinerary": report["itinerary"],
        "kernel_result": {**kernel, "optimizer_result": forged},
    }
    answer = client.post("/plan/refresh-prose", json=body, headers=csrf(client))
    assert answer.status_code == 200, answer.text
    result = answer.json()["optimizer_result"]
    assert result["discounts_minor"] != 99_999_999 and result["effective_cost_minor"] > 0
    fresh = {
        "budget": "fresh",
        "payment_strategy": "fresh",
        "itinerary": "fresh",
        "prose": "fresh",
        "critic_verdict": "fresh",
        "edit_count": -1,
    }
    body["previous_freshness"] = fresh
    assert client.post("/plan/refresh-prose", json=body, headers=csrf(client)).status_code == 422


def test_a_revision_number_too_large_to_store_is_refused(planned: Any) -> None:
    _, client, _, session, _ = planned
    base = f"/planning/sessions/{session['id']}"
    for number in (2**63, 10**40):
        assert client.get(f"/account/trips/none/revisions/{number}").status_code == 422
        body = {"source": "saved_revision", "trip_id": "t", "revision": number}
        opened = client.post(f"{base}/workspace", json=body, headers=csrf(client))
        assert opened.status_code == 422


def test_an_export_hides_which_server_ran_the_job(planned: Any) -> None:
    _, client, store, session, _ = planned
    exported = client.post("/account/export", headers=csrf(client)).json()
    assert exported["planning_jobs"][0]["job_id"] == session["job_id"]
    process = store.planning_jobs(exported["user"]["id"])[0].process_id
    assert "process_id" not in exported["planning_jobs"][0]
    assert process not in client.post("/account/export", headers=csrf(client)).text


def test_confirming_again_after_a_crash_starts_a_new_job(planned: Any) -> None:
    kit, client, store, session, _ = planned
    set_job_fields(store, session["job_id"], status="interrupted", report_json=None)
    kit.queue_run()
    current = client.get(f"/planning/sessions/{session['id']}").json()
    again = confirm(client, {**session, "version": current["version"]}, event="confirm-2")
    assert again["job_id"] != session["job_id"]
    assert wait_for_job(client, session["id"])["status"] == "complete"
    replay = confirm(client, {**session, "version": current["version"]}, event="confirm-2")
    assert replay["job_id"] == again["job_id"]
