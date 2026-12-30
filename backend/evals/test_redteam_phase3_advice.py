"""Advice, welcome-offer timing and typed-in totals: regressions from the red-team review."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agents.concierge import load_advisor_kb_context, parse_concierge_intent
from api.main import app
from core.db import load_kb, seed_database
from core.loyalty.card_bank_loader import parse_transfer_ratio
from core.loyalty.wallet_audit import (
    HeldCardPointsConfig,
    PartnerValuationSpec,
    audit_wallet_transfers,
)
from core.models import Channel
from evals.a4_support import PlanningKit, csrf, finished_plan, signed_in_client
from evals.test_acquisition_core import (
    BOOKING_DATE,
    CANDIDATE_CARD,
    _flat_offer,
    _make_stored_plan,
)
from welcome.acquisition import compute_acquisition_assessment
from welcome.catalog import OfferCatalog
from welcome.models import AcquisitionAssessmentIn, PaymentTimingIn

TODAY = date(2026, 12, 27)


@pytest.fixture(autouse=True)
def _clear_overrides() -> Any:
    yield
    app.dependency_overrides.clear()


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture(scope="module")
def kb(tmp_path_factory: pytest.TempPathFactory) -> Any:
    path = tmp_path_factory.mktemp("kb") / "seed.sqlite3"
    seed_database(db_path=path)
    return load_kb(path)


def _intent(question: str) -> Any:
    return parse_concierge_intent(question, llm=None, today=TODAY)[0]


# --- questions about a route ------------------------------------------------ #


@pytest.mark.parametrize(
    ("question", "route"),
    [
        ("Delhi to Tokyo business class award", ("DEL", "NRT")),
        ("business award to Tokyo from Delhi", ("DEL", "NRT")),
        ("Book a business award from Mumbai to London on May 10 2027", ("BOM", "LHR")),
        ("JFK to LHR business award", ("JFK", "LHR")),
        ("Fly Singapore Airlines from Delhi to Sydney in business", ("DEL", "SYD")),
    ],
)
def test_city_names_are_read_as_their_airports(question: str, route: tuple[str, str]) -> None:
    intent = _intent(question)
    assert (intent.origin, intent.destination) == route


@pytest.mark.parametrize(
    "question",
    ["Lucknow to Tokyo business class award", "Delhi to Timbuktu business class award"],
)
def test_an_unknown_city_is_asked_about_instead_of_replaced(
    client: TestClient, question: str
) -> None:
    response = client.post("/advisor/ask", json={"question": question, "use_llm": False})
    assert response.status_code == 422
    assert "two cities or airports" in response.json()["detail"]


@pytest.mark.parametrize(
    "question",
    [
        "Find me the best business class deals from JFK to CDG on Air France",
        "find deals LAX to DOH business Qatar",
    ],
)
def test_a_deals_question_with_an_airline_is_not_read_as_someone_elses_booking(
    question: str,
) -> None:
    assert _intent(question).intent_kind == "find_deals"


def test_how_someone_booked_a_flight_is_still_explained() -> None:
    question = "how did someone book LAX to CDG Air France business for 60000 miles"
    assert _intent(question).intent_kind == "reverse_engineer"


# --- transfer rates --------------------------------------------------------- #


def test_an_ambiguous_ratio_uses_the_worse_rate() -> None:
    parsed = parse_transfer_ratio("1:1 or 4:3**")
    assert parsed is not None
    assert parsed[:2] == (4, 3)


def _reference_edges(kb: Any) -> list[Any]:
    return list(load_advisor_kb_context(kb).kb.transfer_edges())


def test_ended_transfer_rates_are_left_out_of_a_wallet_audit(kb: Any) -> None:
    ended = next(e for e in _reference_edges(kb) if getattr(e, "last_day", None))

    def partners(day: date) -> list[str]:
        audit = audit_wallet_transfers(
            held_cards=[
                HeldCardPointsConfig(
                    card_id=ended.from_id, points_balance=100_000, card_hurdle_micro=1
                )
            ],
            transfer_edges=[ended],
            partner_valuations=[
                PartnerValuationSpec(program_id=ended.to_id, point_value_micro_home=1_000_000)
            ],
            bridge_edges=[],
            audit_date=day,
        )
        return [e.target_program_id for e in audit.evaluations]

    assert partners(ended.last_day) == [ended.to_id]
    assert partners(ended.last_day + timedelta(days=1)) == []


def test_ordinary_magnus_and_burgundy_have_their_own_unverified_rates(kb: Any) -> None:
    rates = {
        (e.from_id, e.to_id): e
        for e in _reference_edges(kb)
        if e.from_id.startswith("axis-magnus")
    }
    assert rates
    for partner in {to for _, to in rates}:
        ordinary = rates["axis-magnus", partner]
        burgundy = rates["axis-magnus-burgundy", partner]
        assert (ordinary.ratio_from, ordinary.ratio_to) == (5, 2)
        assert (burgundy.ratio_from, burgundy.ratio_to) == (5, 4)
        for edge in (ordinary, burgundy):
            assert edge.provenance.needs_verification
            assert edge.provenance.verified_by == "UNVERIFIED"


def test_a_wallet_audit_knows_the_euro_rate_without_being_told(client: TestClient) -> None:
    from core.db import load_reference_fx_rates

    eur_inr = next(
        rate.rate_micro
        for rate in load_reference_fx_rates()
        if (rate.base, rate.quote) == ("EUR", "INR")
    )
    card = {"card_id": "axis-atlas", "points_balance": 50_000, "card_hurdle_micro": 1_000_000}
    body = {"held_cards": [card]}
    without = client.post("/advisor/wallet-audit", json={**body, "home_currency": "INR"})
    told = client.post(
        "/advisor/wallet-audit",
        json={**body, "home_currency": "INR", "fx_to_home_micro": {"EUR": eur_inr}},
    )
    assert without.status_code == told.status_code == 200, without.text
    assert "accor" in told.text.lower()
    assert without.json() == told.json()


# --- a new card's spending window ------------------------------------------- #


def test_spending_abroad_after_the_window_closes_does_not_earn_the_bonus(kb: Any) -> None:
    plan = _make_stored_plan(kb, held_cards=[])
    lines = [
        line.model_copy(update={"available_channels": [Channel.POS_ABROAD]})
        for line in plan.costed_trip.lines
    ]
    plan = replace(plan, costed_trip=plan.costed_trip.model_copy(update={"lines": lines}))
    # Closes on the first days of the trip; the counter payments run to its last day.
    offer = _flat_offer(approval_days=1, in_hand_days=1, window_days=8)
    report = compute_acquisition_assessment(
        trip_id=plan.trip_id,
        revision=plan.revision,
        as_of=BOOKING_DATE,
        kb=kb,
        catalog=OfferCatalog([offer]),
        plan=plan,
        user_held_card_ids=set(),
        payload=AcquisitionAssessmentIn(
            candidate_card_id=CANDIDATE_CARD,
            payment_timing=PaymentTimingIn(
                booking_date=BOOKING_DATE, first_bookable_spend_date=date(2026, 10, 28)
            ),
        ),
    )
    assert [r.reason for r in report.refusals] == ["SPEND_WINDOW_EXCEEDED"]


# --- a hotel or flight total the traveler types in -------------------------- #


def _own_total(domain: str, currency: str = "INR") -> dict[str, Any]:
    return {
        "kind": f"{domain}_selection",
        "source": "user_provided_total",
        "amount_minor": 9_000_000,
        "currency": currency,
        "covers": "two rooms, taxes included" if domain == "hotel" else "all travelers",
        "payment_channel": "direct_hotel" if domain == "hotel" else "direct_airline",
        "assumptions": ["typed in by the traveler"],
        **({"amount_scope": "party_total"} if domain == "flight" else {}),
    }


def _preview(
    client: TestClient, session_id: str, domain: str, selection: dict[str, Any], event: str
) -> Any:
    return client.post(
        f"/planning/sessions/{session_id}/{domain}-selection/preview",
        headers=csrf(client),
        json={
            "client_event_id": event,
            "expected_session_version": client.get(
                f"/planning/sessions/{session_id}"
            ).json()["version"],
            "expected_workspace_version": client.get(
                f"/planning/sessions/{session_id}/workspace"
            ).json()["version"],
            "selection": selection,
        },
    )


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[TestClient, str]:
    client, _store = signed_in_client(tmp_path, email="own-total@example.com")
    session, _job = finished_plan(client, PlanningKit(monkeypatch, tmp_path))
    started = client.post(
        f"/planning/sessions/{session['id']}/workspace",
        headers=csrf(client),
        json={"source": "job"},
    )
    assert started.status_code == 200, started.text
    return client, session["id"]


@pytest.mark.parametrize("domain", ["hotel", "flight"])
def test_an_own_total_needs_no_found_prices(
    workspace: tuple[TestClient, str], monkeypatch: pytest.MonkeyPatch, domain: str
) -> None:
    import api.post_plan as routes

    def none_kept(_loaded: Any) -> Any:
        raise routes._error("INVENTORY_UNAVAILABLE", "nothing was kept", 409)

    monkeypatch.setattr(routes, f"_{domain}_snapshot", none_kept)
    client, session_id = workspace
    response = _preview(client, session_id, domain, _own_total(domain), "own-total")
    assert response.status_code == 200, response.text
    assert response.json()["preview"]["after"][f"{domain}_amount_minor"] == 9_000_000


def test_a_plan_without_a_hotel_line_gains_one(workspace: tuple[TestClient, str]) -> None:
    from agents.models import FinalReport
    from agents.post_plan_execution import _with_choice
    from core.models import SpendCategory

    client, session_id = workspace
    report = FinalReport.model_validate(
        client.get(f"/planning/sessions/{session_id}/workspace").json()["report"]
    )
    hotel = next(x for x in report.costed_trip.lines if x.category is SpendCategory.HOTELS)
    others = [x for x in report.costed_trip.lines if x is not hotel]
    lines = _with_choice(others, hotel)
    assert lines.count(hotel) == 1
    assert len(lines) == len(others) + 1


def test_a_hotel_currency_without_a_rate_is_refused_plainly(
    workspace: tuple[TestClient, str],
) -> None:
    client, session_id = workspace
    response = _preview(client, session_id, "hotel", _own_total("hotel", "ISK"), "no-rate")
    assert response.status_code == 422, response.text
    assert response.json()["detail"]["code"] == "HOTEL_FX_UNAVAILABLE"
