"""Wrong advice found by the 27 December 2026 red-team review, and the good cases beside it."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

import agents.explainer as explainer
from agents.concierge import (
    AdvisorKBContext,
    ConciergeSummaryOutput,
    load_advisor_kb_context,
    render_grounded_summary,
    verify_numeric_groundedness,
)
from agents.llm import ScriptedLLMClient
from api.advisor import get_advisor_date, get_advisor_kb_ctx
from api.main import app
from api.opt_v2 import get_kb
from core.awards.global_charts import GLOBAL_PARTNER_CHARTS
from core.db import SEEDS_DIR, load_kb, seed_database
from core.loyalty import AVIOS_BRIDGE_EDGES, load_loyalty_reference_catalog, resolve_program_id

TODAY = date(2026, 12, 27)


@pytest.fixture(scope="module")
def ctx(tmp_path_factory: pytest.TempPathFactory) -> AdvisorKBContext:
    db_path: Path = tmp_path_factory.mktemp("redteam") / "tripwise.sqlite"
    seed_database(SEEDS_DIR, db_path)
    return load_advisor_kb_context(load_kb(db_path), card_bank_path="")


@pytest.fixture
def client(ctx: AdvisorKBContext) -> Iterator[TestClient]:
    app.dependency_overrides[get_advisor_kb_ctx] = lambda: ctx
    app.dependency_overrides[get_advisor_date] = lambda: TODAY
    app.dependency_overrides[get_kb] = lambda: ctx.kb
    try:
        yield TestClient(app, raise_server_exceptions=False)
    finally:
        for dependency in (get_advisor_kb_ctx, get_advisor_date, get_kb):
            app.dependency_overrides.pop(dependency, None)


def _post(client: TestClient, path: str, body: dict[str, Any]) -> dict[str, Any]:
    response = client.post(path, json=body)
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    return result


# --- Flight options: Avios move through British Airways ----------------------------------------


def _deals(
    client: TestClient, origin: str, destination: str, wallet: dict[str, int]
) -> list[dict[str, Any]]:
    body = {
        "origin_or_region": origin,
        "destination_or_region": destination,
        "cabin": "business",
        "travel_date": "2027-05-10",
        "wallet_balances": wallet,
        "include_buy_points": False,
    }
    deals: list[dict[str, Any]] = _post(client, "/advisor/deals", body)["deal_result"]["deals"]
    return deals


def test_every_avios_link_has_british_airways_at_one_end() -> None:
    pairs = {(e.from_id, e.to_id) for e in AVIOS_BRIDGE_EDGES}
    assert ("finnair-avios", "ba-avios") in pairs
    assert ("ba-avios", "qatar-avios") in pairs
    assert all("ba-avios" in pair for pair in pairs)


def test_finnair_points_reach_qatar_only_through_british_airways(client: TestClient) -> None:
    paths = [
        d["funding_path"]
        for d in _deals(client, "JFK", "DOH", {"finnair-avios": 200_000})
        if d["program_id"] == "qatar-avios"
    ]
    assert paths == [["finnair-avios", "ba-avios", "qatar-avios"]]


# --- Flight options: one name per program -------------------------------------------------------


def test_american_points_find_american_flights(client: TestClient) -> None:
    by_name = _deals(client, "LAX", "NRT", {"American AAdvantage": 80_000})
    by_code = _deals(client, "LAX", "NRT", {"aa-aadvantage": 80_000})
    assert by_code
    assert by_name == by_code


@pytest.mark.parametrize(
    ("name", "program"),
    [
        ("American AAdvantage", "aa-aadvantage"),
        ("american-aadvantage", "aa-aadvantage"),
        ("aa-aadvantage", "aa-aadvantage"),
        ("Turkish Miles&Smiles", "turkish-miles-and-smiles"),
        ("turkish-miles-smiles", "turkish-miles-and-smiles"),
    ],
)
def test_old_and_new_names_lead_to_the_program_with_the_chart(name: str, program: str) -> None:
    assert resolve_program_id(name) == program
    assert program in GLOBAL_PARTNER_CHARTS


def test_card_points_that_move_to_turkish_reach_its_award_chart() -> None:
    targets = {e.to_id for e in load_loyalty_reference_catalog().transfer_edges}
    assert "turkish-miles-smiles" not in targets
    assert "turkish-miles-and-smiles" in targets


# --- Award plan: the program that was asked for, and points that are really held ---------------


def _plan(client: TestClient, **body: Any) -> dict[str, Any]:
    request = {
        "travel_date": "2027-05-10",
        "currency": "USD",
        "cash_fare_minor": 900_000,
        **body,
    }
    plan: dict[str, Any] = _post(client, "/advisor/award-roadmap", request)["roadmap"]
    return plan


def test_a_question_about_emirates_is_answered_about_emirates(client: TestClient) -> None:
    plan = _plan(
        client,
        origin="JFK",
        destination="DXB",
        cabin="first",
        booking_program_id="emirates-skywards",
        operating_carrier="EK",
        source_program_id="chase-ur",
        wallet_source_balances={"chase-ur": 250_000},
    )
    assert plan["booking_program_id"] == "emirates-skywards"
    assert plan["operating_carrier"] == "EK"
    assert plan["miles_required"] == 186_000
    assert plan["recommended_funding_mode"] == "CASH"
    assert any("DEAD_ROUTE" in risk for risk in plan["risks_and_gotchas"])


def test_a_named_airline_is_kept_when_no_program_is_named(client: TestClient) -> None:
    plan = _plan(client, origin="JFK", destination="DXB", cabin="business", operating_carrier="EK")
    assert plan["operating_carrier"] == "EK"
    assert "EK" in GLOBAL_PARTNER_CHARTS[plan["booking_program_id"]].operating_carriers


def test_a_program_without_a_price_asks_for_the_miles(client: TestClient) -> None:
    body = {
        "origin": "JFK",
        "destination": "LHR",
        "cabin": "business",
        "travel_date": "2027-05-10",
        "cash_fare_minor": 300_000,
        "booking_program_id": "cathay-asia-miles",
    }
    response = client.post("/advisor/award-roadmap", json=body)
    assert response.status_code == 422
    assert "miles_required" in response.text


def test_a_typed_question_keeps_the_airline_or_asks_for_the_miles(client: TestClient) -> None:
    def ask(question: str) -> dict[str, Any]:
        return _post(client, "/advisor/ask", {"question": question, "use_llm": False})

    jal = ask("Move Capital One miles and book JAL business from SFO to HND")
    assert jal["computed_result"]["booking_program_id"] == "jal-mileage-bank"

    unpriced = ask("Economy with Emirates Skywards miles on May 10 2027, SIN to JFK")
    assert unpriced["intent_kind"] == "award_roadmap"
    assert unpriced["computed_result"] == {
        "origin": "SIN",
        "destination": "JFK",
        "cabin": "economy",
        "travel_date": "2027-05-10",
        "booking_program_id": "emirates-skywards",
        "operating_carrier": "EK",
        "missing_details": ["miles_required"],
    }
    assert "Tell me how many miles" in unpriced["summary_markdown"]


@pytest.mark.parametrize("wallet", [{}, {"chase-ur": 10_000}])
def test_points_the_traveler_does_not_have_are_never_transferred(
    client: TestClient, wallet: dict[str, int]
) -> None:
    plan = _plan(
        client,
        origin="DEL",
        destination="SIN",
        cabin="business",
        cash_fare_minor=350_000,
        booking_program_id="krisflyer",
        miles_required=43_000,
        taxes_yq_minor=7_500,
        source_program_id="chase-ur",
        wallet_source_balances=wallet,
    )
    assert plan["recommended_funding_mode"] == "CASH"
    assert plan["source_points_needed"] == 0
    assert plan["effective_cash_outlay_minor"] == 350_000
    funding = plan["steps"][2]["detail"]
    assert "43,000" in funding
    assert f"{wallet.get('chase-ur', 0):,}" in funding
    assert "does not beat cash" not in funding
    assert plan["steps"][0]["detail"].startswith("VERIFY (blocking):")


def test_miles_already_in_the_program_are_used_first(client: TestClient) -> None:
    plan = _plan(
        client,
        origin="DEL",
        destination="SIN",
        cabin="business",
        cash_fare_minor=350_000,
        booking_program_id="krisflyer",
        miles_required=43_000,
        taxes_yq_minor=7_500,
        source_program_id="chase-ur",
        wallet_source_balances={"chase-ur": 25_000, "krisflyer": 20_000},
    )
    assert plan["recommended_funding_mode"] == "TRANSFER_EXISTING"
    assert plan["source_points_needed"] == 23_000


def test_points_the_traveler_has_are_still_transferred(client: TestClient) -> None:
    plan = _plan(
        client,
        origin="DEL",
        destination="SIN",
        cabin="business",
        cash_fare_minor=350_000,
        booking_program_id="krisflyer",
        miles_required=43_000,
        taxes_yq_minor=7_500,
        source_program_id="chase-ur",
        wallet_source_balances={"chase-ur": 60_000},
    )
    assert plan["recommended_funding_mode"] == "TRANSFER_EXISTING"
    assert plan["source_points_needed"] == 43_000


# --- Hotels: free nights only for people who qualify --------------------------------------------


def _stay(client: TestClient, program: str, points: list[int], **extra: Any) -> dict[str, Any]:
    body = {
        "kind": "luxury_stay",
        "program_id": program,
        "nightly_cash_rates_minor": [40_000] * len(points),
        "nightly_points": points,
        "hotel_point_value_micro_major": 5_000,
        **extra,
    }
    stay: dict[str, Any] = _post(client, "/advisor/hotel-arbitrage", body)["luxury_stay"]
    return stay


def _option(stay: dict[str, Any], kind: str) -> dict[str, Any]:
    found: dict[str, Any] = next(o for o in stay["options"] if o["option_kind"] == kind)
    return found


@pytest.mark.parametrize(
    ("program", "nights", "needs"), [("hilton-honors", 5, "Silver"), ("ihg-one-rewards", 4, "card")]
)
def test_a_free_night_that_needs_status_is_not_assumed(
    client: TestClient, program: str, nights: int, needs: str
) -> None:
    prices = [60_000] * nights
    unstated = _stay(client, program, prices)
    assert _option(unstated, "points")["free_nights_waived"] == 0
    assert _option(unstated, "points")["points_spent"] == sum(prices)
    assert any("ELIGIBILITY_NOT_STATED" in w and needs in w for w in unstated["warnings"])

    qualifies = _stay(client, program, prices, user_has_award_eligibility=True)
    assert _option(qualifies, "points")["free_nights_waived"] == 1
    assert not any("ELIGIBILITY_NOT_STATED" in w for w in qualifies["warnings"])

    does_not = _stay(client, program, prices, user_has_award_eligibility=False)
    assert _option(does_not, "points")["free_nights_waived"] == 0
    assert not any("ELIGIBILITY_NOT_STATED" in w for w in does_not["warnings"])


def test_a_free_night_that_needs_nothing_is_still_given(client: TestClient) -> None:
    stay = _stay(client, "marriott-bonvoy", [50_000] * 5)
    assert _option(stay, "points")["free_nights_waived"] == 1
    assert stay["warnings"] == []


def test_a_typed_hilton_question_does_not_assume_status(client: TestClient) -> None:
    question = "Hilton 5 nights at $400 a night or 60,000 points a night, cash or points?"
    answer = _post(client, "/advisor/ask", {"question": question, "use_llm": False})
    assert _option(answer["computed_result"], "points")["points_spent"] == 300_000
    assert "Silver" in answer["summary_markdown"]


def test_a_certificate_stay_does_not_also_get_the_fifth_night_free(client: TestClient) -> None:
    stay = _stay(
        client,
        "marriott-bonvoy",
        [40_000, 40_000, 50_000, 40_000, 40_000, 40_000],
        resort_fee_per_night_minor=5_000,
        fnc_option={
            "program_id": "marriott-bonvoy",
            "cert_count": 1,
            "max_points_per_night": 50_000,
        },
    )
    mixed = _option(stay, "points_plus_fnc")
    assert mixed["free_nights_waived"] == 0
    assert mixed["points_spent"] == 200_000
    assert mixed["fnc_broke_nth_night_free"] is True
    assert mixed["resort_fees_paid_minor"] == 30_000
    assert any("RESORT_FEES_NOT_WAIVED" in w for w in mixed["warnings"])
    assert _option(stay, "points")["free_nights_waived"] == 1


# --- Text written by an AI model ----------------------------------------------------------------

PLAN: dict[str, Any] = {
    "origin": "JFK",
    "destination": "LHR",
    "cabin": "business",
    "travel_date": "2027-05-10",
    "booking_program_id": "virgin-atlantic",
    "operating_carrier": "VS",
    "recommended_funding_mode": "CASH",
    "currency": "USD",
    "miles_required": 47_500,
    "taxes_yq_minor": 15_000,
    "cash_fare_minor": 50_000,
    "net_savings_minor": -40_000,
    "active_bonus_bp": 3_000,
    "steps": [{"step_number": 1, "detail": "VERIFY (blocking): Check live space first."}],
    "risks_and_gotchas": ["Opens at T-355d; transfers can take 48h."],
}


@pytest.mark.parametrize(
    "text",
    [
        "Save USD999999 today.",
        "You get 999999miles.",
        "Worth $500M.",
        "Earn 500k bonus miles.",
        "Earn 500 k bonus miles.",
        "Earn 5 million miles.",
        "That is 5 lakh rupees.",
        "This saves $400 against cash.",
        "You need only 475 miles.",
        "Costs 99,999pts.",
    ],
)
def test_an_invented_figure_is_caught_however_it_is_written(text: str) -> None:
    assert verify_numeric_groundedness(text, PLAN) is False


@pytest.mark.parametrize(
    "text",
    [
        "You need 47,500 miles, or 47.5k miles, and $150 in taxes.",
        "The cash fare is USD500, on 2027-05-10.",
        "- 47,500miles with a 30% bonus; the net is -$400.",
        "Seats open at T-355d and points can take 48h.",
    ],
)
def test_figures_copied_from_the_result_still_pass(text: str) -> None:
    assert verify_numeric_groundedness(text, PLAN) is True


def _written(text: str) -> tuple[str, bool]:
    llm = ScriptedLLMClient(
        {"concierge_explain": [ConciergeSummaryOutput(headline="Plan", summary_markdown=text)]}
    )
    markdown, grounded, _ = render_grounded_summary("award_roadmap", PLAN, llm=llm)
    return markdown, grounded


def test_the_check_before_transferring_is_put_back_when_the_text_drops_it() -> None:
    markdown, grounded = _written("Pay the $500 fare.")
    assert grounded is True
    assert "Pay the $500 fare." in markdown
    assert "VERIFY (blocking): Check live space first." in markdown
    assert markdown.index("VERIFY (blocking)") < markdown.index("Pay the $500 fare.")


def _invented_in_trip_summary(text: str) -> list[str]:
    return explainer.find_ungrounded_figures(
        text, amounts={1_000}, points={8_000}, percents={"12.5"}, currency="INR"
    )


def test_the_check_before_transferring_is_not_repeated() -> None:
    markdown, _ = _written("VERIFY (blocking): Check live space first. Then pay the $500 fare.")
    assert markdown.count("VERIFY (blocking)") == 1


@pytest.mark.parametrize(
    "text",
    [
        "Costs INR 999,999.",
        "Costs INR999999.",
        "Costs Rs. 500,000.",
        "Costs 500,000 rupees.",
        "Costs $12,000.",
        "Costs USD 12,000.",
        "Costs ₹5 lakh.",
        "Costs ₹1,000k.",
        "Earns 888,888 miles.",
        "Earns 888,888 bonus points.",
        "Earns 9k points.",
        "That is 75% off.",
        "That is 75 percent off.",
    ],
)
def test_the_trip_summary_check_catches_every_kind_of_figure(text: str) -> None:
    assert _invented_in_trip_summary(text)


def test_the_trip_summary_check_lets_real_figures_through() -> None:
    text = (
        "The trip costs ₹1,000, that is INR 1,000 or Rs. 1000 or 1,000 rupees. Move 8,000 points "
        "(8k miles). You save 12.5%. 3 nights for 2 travelers, 4 points of interest a day."
    )
    assert _invented_in_trip_summary(text) == []


# --- Diagnosing an impossible transfer ----------------------------------------------------------


@pytest.mark.parametrize("field", ["max_transfers", "max_transfer_hours"])
def test_a_huge_limit_is_refused_not_a_server_error(client: TestClient, field: str) -> None:
    body = {
        "kind": "transfer",
        "target_program_id": "krisflyer",
        "required_miles": 100_000,
        "wallet": {"card_ids": ["hdfc-infinia"], "points_balances": {"hdfc-infinia": 10_000}},
        field: 10**30,
    }
    assert client.post("/opt/diagnose-infeasibility", json=body).status_code == 422
    assert client.post("/opt/diagnose-infeasibility", json={**body, field: 2}).status_code == 200
