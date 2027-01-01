"""Hotel questions use the prices the visitor gave, and ask when one is missing."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import pytest

from agents.concierge import (
    AdvisorKBContext,
    ConciergeIntent,
    ConciergeResult,
    _extract_cash_minor,
    load_advisor_kb_context,
    run_concierge,
)
from agents.llm import ScriptedLLMClient
from core.db import load_seeded_kb

STAY = "Compare 5 nights at a Hyatt hotel on points vs cash"


@pytest.fixture(scope="module")
def context(tmp_path_factory: pytest.TempPathFactory) -> AdvisorKBContext:
    db_path: Path = tmp_path_factory.mktemp("kb") / "seed.sqlite"
    return load_advisor_kb_context(load_seeded_kb(db_path), card_bank_path="")


def ask(context: AdvisorKBContext, question: str, **extra: Any) -> ConciergeResult:
    extra.setdefault("home_currency", "INR")
    result = run_concierge(question, kb_ctx=context, today=date(2026, 12, 27), **extra)
    assert result.intent_kind == "hotel_arbitrage", result.summary_markdown
    assert result.groundedness_ok, result.summary_markdown
    return result


def costs(result: ConciergeResult) -> dict[str, int]:
    return {
        o["option_kind"]: o["net_effective_cost_minor"] for o in result.computed_result["options"]
    }


@pytest.mark.parametrize("currency", ["INR", "USD", "SGD"])
@pytest.mark.parametrize(
    ("question", "missing"),
    [
        (STAY, ["nightly_cash", "nightly_points"]),
        (STAY + " at ₹45,000 a night", ["nightly_points"]),
        (STAY + ", 25,000 points a night", ["nightly_cash"]),
        ("Infinia SmartBuy split stay at Accor for 4 nights", ["nightly_cash"]),
        (STAY + " at S$450 a night or 25,000 points", ["nightly_cash"]),
        (STAY + " at ₹0 a night or 0 points", ["nightly_cash", "nightly_points"]),
        ("I have 60,000 points. Hyatt for 5 nights at $450 a night?", ["nightly_points"]),
    ],
)
def test_a_missing_price_is_asked_for_and_never_invented(
    context: AdvisorKBContext, question: str, missing: list[str], currency: str
) -> None:
    result = ask(context, question, home_currency=currency)
    assert result.computed_result["missing_details"] == missing
    assert "options" not in result.computed_result
    assert "minor" not in result.summary_markdown
    assert "Tell me" in result.summary_markdown


@pytest.mark.parametrize(
    "price",
    [
        "₹45,000 per night", "INR 45000/night", "INR45000 a night", "Rs 45,000 a night",
        "Rs.45,000 a night", "45000 rupees per night", "45,000 INR a night", "₹45k a night",
        "₹0.45 lakh a night",
    ],
)
def test_rupee_prices_are_read_however_they_are_written(
    context: AdvisorKBContext, price: str
) -> None:
    result = ask(context, f"{STAY}. Cash is {price}, or 25,000 points a night")
    # 5 x 45,000 rupees; 5 x 25,000 points at 1.50 rupees. In paise.
    assert costs(result) == {"cash": 22_500_000, "points": 18_750_000}
    assert result.computed_result["currency"] == "INR"
    assert "INR 45,000 and 25,000 points a night for 5 nights" in result.summary_markdown


def test_dollar_prices_stay_in_dollars(context: AdvisorKBContext) -> None:
    question = f"{STAY} at $450 a night or 25,000 points. Show it in INR"
    result = ask(context, question)
    assert result.computed_result["currency"] == "USD"
    # The value is printed in rupees, so the dollar amount moves with the exchange rate.
    assert costs(result)["cash"] == 225_000
    assert 150_000 < costs(result)["points"] < 225_000


def test_nothing_the_visitor_did_not_say_is_added(context: AdvisorKBContext) -> None:
    result = ask(context, f"{STAY} at $450 a night or 25,000 points")
    assert all(o["resort_fees_paid_minor"] == 0 for o in result.computed_result["options"])
    assert "Amex Fine Hotels" not in str(result.computed_result)
    assert "not included" in result.summary_markdown
    assert "assumed" in result.summary_markdown


@pytest.mark.parametrize(
    ("question", "missing"),
    [
        (STAY + ": $2,250 or 125,000 points total", ["nightly_cash", "nightly_points"]),
        (STAY + ": $450 a night or 125,000 points for the stay", ["nightly_points"]),
        ("Hyatt cash or points: a total of $2,250 for 5 nights, or 25,000 points a night",
         ["nightly_cash"]),
    ],
)
def test_a_total_for_the_stay_is_not_multiplied_by_the_nights(
    context: AdvisorKBContext, question: str, missing: list[str]
) -> None:
    assert ask(context, question).computed_result["missing_details"] == missing


def test_a_stay_without_nights_is_compared_for_one_night(context: AdvisorKBContext) -> None:
    result = ask(context, "Hyatt hotel at $450 or 25,000 points?")
    assert costs(result)["cash"] == 45_000
    assert 30_000 < costs(result)["points"] < 45_000


def test_a_hotel_in_a_country_is_a_hotel_question(context: AdvisorKBContext) -> None:
    question = "5 nights at a Marriott hotel in India at Rs 20,000 a night or 30,000 points"
    result = ask(context, question)
    # Marriott gives the fifth night free on points: 4 x 30,000 points at 0.50 rupees, in paise.
    assert costs(result) == {"cash": 10_000_000, "points": 6_000_000}


def test_a_split_stay_uses_the_price_given(context: AdvisorKBContext) -> None:
    question = "Infinia SmartBuy split stay at Accor for 4 nights at Rs 25,000 a night"
    result = ask(context, question, home_currency="USD")
    assert result.computed_result["currency"] == "INR"
    assert result.computed_result["recommendation"] == "SPLIT_STAY"
    in_dollars = ask(context, "SmartBuy split stay at Accor for 4 nights at $300 a night")
    assert in_dollars.computed_result["missing_details"] == ["nightly_cash"]
    assert "rupees" in in_dollars.summary_markdown


def test_a_model_is_not_asked_to_word_a_missing_price(context: AdvisorKBContext) -> None:
    intent = ConciergeIntent(intent_kind="hotel_arbitrage", currency="INR")
    llm = ScriptedLLMClient({"concierge_parse": [intent]})
    result = ask(context, STAY, use_llm=True, llm=llm)
    assert result.computed_result["missing_details"] == ["nightly_cash", "nightly_points"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("fare of $1.5k", (150_000, "USD")), ("US$450", (45_000, "USD")),
        ("450 dollars", (45_000, "USD")), ("USD 450", (45_000, "USD")),
        ("₹1.5 lakh", (15_000_000, "INR")), ("5 nights, Rs 900", (90_000, "INR")),
        ("HK$450", (None, "EUR")), ("4 hrs 30", (None, "EUR")), ("5 nights", (None, "EUR")),
    ],
)
def test_amounts_and_their_currency(text: str, expected: tuple[int | None, str]) -> None:
    assert _extract_cash_minor(text, "EUR") == expected
