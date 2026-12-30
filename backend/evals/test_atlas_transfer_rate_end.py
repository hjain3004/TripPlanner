"""Axis Atlas transfer rates change on 1 January 2027; the old ones must stop being used then.

Most tests here leave out the bank's own list, so the older rates end and nothing follows them. The
last ones use the list the app ships, which has the rates for both sides of the change.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from agents.concierge import AdvisorKBContext, load_advisor_kb_context
from api.advisor import get_advisor_date, get_advisor_kb_ctx
from api.main import app
from core.db import SEEDS_DIR, load_kb, seed_database

LAST_DAY = date(2026, 12, 31)
CHANGE_DAY = date(2027, 1, 1)
PARTNERS = {"krisflyer", "accor-all", "marriott-bonvoy"}


def _context(folder: Path) -> AdvisorKBContext:
    seed_database(SEEDS_DIR, folder / "tripwise.sqlite")
    return load_advisor_kb_context(load_kb(folder / "tripwise.sqlite"), card_bank_path="")


@pytest.fixture(scope="module")
def ctx(tmp_path_factory: pytest.TempPathFactory) -> AdvisorKBContext:
    return _context(tmp_path_factory.mktemp("atlas"))


@pytest.fixture
def listed(ctx: AdvisorKBContext) -> Iterator[TestClient]:
    """The app as shipped, with the bank's own list."""
    app.dependency_overrides[get_advisor_kb_ctx] = lambda: ctx
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_advisor_kb_ctx, None)
        app.dependency_overrides.pop(get_advisor_date, None)


@pytest.fixture
def client(listed: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """The app without the bank's own list."""
    no_list = tmp_path / "bank_transfer_rates.yaml"
    no_list.write_text("programs: []\ntransfer_edges: []\n", encoding="utf-8")
    monkeypatch.setattr("core.loyalty.catalog_loader.BANK_RATES_PATH", no_list)
    return listed


def _post(client: TestClient, path: str, body: dict[str, Any], today: date) -> dict[str, Any]:
    app.dependency_overrides[get_advisor_date] = lambda: today
    response = client.post(path, json=body)
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    return result


def _ask(client: TestClient, question: str, today: date) -> dict[str, Any]:
    body = {
        "question": question,
        "wallet_cards": ["axis-atlas"],
        "points_balances": {"axis-atlas": 40_000},
        "home_currency": "INR",
        "use_llm": False,
    }
    return _post(client, "/advisor/ask", body, today)


@pytest.mark.parametrize("hotel", ["Marriott Bonvoy", "Accor"])
def test_points_question_uses_the_old_rate_only_until_31_december(
    client: TestClient, hotel: str
) -> None:
    question = f"How many Axis Atlas points do I need for 60,000 {hotel} points?"
    (before,) = _ask(client, question, LAST_DAY)["computed_result"]["options"]
    (after,) = _ask(client, question, CHANGE_DAY)["computed_result"]["options"]
    assert before["route_found"] is True
    assert before["source_points_needed"] == 30_000
    assert after["route_found"] is False
    assert after["ratio_to"] is None
    assert after["source_points_needed"] is None


def test_wallet_check_drops_the_three_partners(client: TestClient) -> None:
    body = {
        "held_cards": [
            {"card_id": "axis-atlas", "points_balance": 40_000, "card_hurdle_micro": 800_000}
        ],
        "home_currency": "INR",
        "fx_to_home_micro": {"EUR": 90_000_000},
    }

    def partners(today: date) -> set[str]:
        audit = _post(client, "/advisor/wallet-audit", body, today)["audit"]
        return {partner for partner in PARTNERS if f"'{partner}'" in str(audit)}

    assert partners(LAST_DAY)
    assert partners(CHANGE_DAY) == set()


def test_award_roadmap_does_not_fall_back_to_a_guessed_rate(client: TestClient) -> None:
    body = {
        "origin": "DEL",
        "destination": "SIN",
        "cabin": "business",
        "travel_date": "2027-03-10",
        "cash_fare_minor": 12_000_000,
        "currency": "INR",
        "operating_carrier": "SQ",
        "booking_program_id": "krisflyer",
        "miles_required": 43_000,
        "taxes_yq_minor": 300_000,
        "source_program_id": "axis-atlas",
        "wallet_source_balances": {"axis-atlas": 60_000},
        "user_home_country": "IN",
    }
    before = _post(client, "/advisor/award-roadmap", body, LAST_DAY)["roadmap"]
    after = _post(client, "/advisor/award-roadmap", body, CHANGE_DAY)["roadmap"]
    assert before["recommended_funding_mode"] == "TRANSFER_EXISTING"
    assert before["source_points_needed"] == 21_500
    assert after["recommended_funding_mode"] != "TRANSFER_EXISTING"
    assert not any("axis-atlas points" in step["detail"] for step in after["steps"])


def test_deals_stop_spending_atlas_points(client: TestClient) -> None:
    body = {
        "origin_or_region": "DEL",
        "destination_or_region": "SIN",
        "cabin": "business",
        "travel_date": "2027-03-10",
        "wallet_balances": {"axis-atlas": 200_000},
        "home_currency": "INR",
        "cash_benchmark_minor": 12_000_000,
        "include_buy_points": False,
    }

    def uses_atlas(today: date) -> bool:
        deals = _post(client, "/advisor/deals", body, today)["deal_result"]["deals"]
        return "axis-atlas" in str(deals)

    assert uses_atlas(LAST_DAY) is True
    assert uses_atlas(CHANGE_DAY) is False


def test_a_later_booking_date_counts_even_before_the_change(client: TestClient) -> None:
    body = {
        "question": "How many Axis Atlas points do I need for 60,000 Marriott Bonvoy points?",
        "wallet_cards": ["axis-atlas"],
        "home_currency": "INR",
        "use_llm": False,
        "booking_date": "2027-01-05",
    }
    (option,) = _post(client, "/advisor/ask", body, LAST_DAY)["computed_result"]["options"]
    assert option["route_found"] is False


def test_other_cards_keep_their_rates(client: TestClient) -> None:
    question = "How many HDFC Infinia points do I need for 60,000 Accor points?"
    results = [_ask(client, question, day)["computed_result"] for day in (LAST_DAY, CHANGE_DAY)]
    assert results[0] == results[1]
    assert results[0]["options"][0]["route_found"] is True


@pytest.mark.parametrize(
    ("partner", "before", "after"),
    [
        ("Hilton Honors", 30_000, 60_000),
        ("Accor", 120_000, 120_000),
        ("Marriott Bonvoy", None, None),  # not on the bank's list, so the older rate is not used
    ],
)
def test_the_banks_own_list_gives_the_rate_on_each_side_of_the_change(
    listed: TestClient,
    partner: str,
    before: int | None,
    after: int | None,
) -> None:
    question = f"How many Axis Atlas points do I need for 60,000 {partner} points?"
    for day, needed in ((LAST_DAY, before), (CHANGE_DAY, after)):
        (option,) = _ask(listed, question, day)["computed_result"]["options"]
        assert (option["route_found"], option["source_points_needed"]) == (
            needed is not None,
            needed,
        )
