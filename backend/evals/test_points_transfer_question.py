"""Plain-English questions about moving card points to a hotel program."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import pytest

from agents.concierge import (
    AdvisorKBContext,
    ConciergeIntent,
    ConciergeResult,
    load_advisor_kb_context,
    run_concierge,
)
from agents.llm import ScriptedLLMClient
from core.db import load_kb, seed_database

HYATT_NIGHT = "How many Chase points do I need for a 15000 point Hyatt night?"


@pytest.fixture(scope="module")
def context(tmp_path_factory: pytest.TempPathFactory) -> AdvisorKBContext:
    db_path: Path = tmp_path_factory.mktemp("kb") / "seed.sqlite"
    seed_database(db_path=db_path)
    return load_advisor_kb_context(load_kb(db_path), card_bank_path="")


def ask(context: AdvisorKBContext, question: str, **extra: Any) -> ConciergeResult:
    result = run_concierge(question, kb_ctx=context, today=date(2026, 12, 23), **extra)
    assert result.groundedness_ok
    return result


def options(result: ConciergeResult) -> dict[str, dict[str, Any]]:
    assert result.intent_kind == "points_transfer", result.summary_markdown
    return {o["source_program_id"]: o for o in result.computed_result["options"]}


def test_points_needed_for_a_hotel_night(context: AdvisorKBContext) -> None:
    result = ask(context, HYATT_NIGHT)
    assert options(result)["chase-ur"]["source_points_needed"] == 20_000
    assert "20,000" in result.summary_markdown
    assert "VERIFY (blocking):" in result.summary_markdown
    assert "Reserve" in result.summary_markdown
    assert "cash" not in result.summary_markdown.lower()
    assert "transfer_edge:ref-chase-ur-hyatt:needs_verification" in result.provenance_warnings


@pytest.mark.parametrize(("balance", "short"), [(15_000, 5_000), (20_000, 0)])
def test_the_wallet_balance_is_compared(
    context: AdvisorKBContext, balance: int, short: int
) -> None:
    result = ask(context, HYATT_NIGHT, points_balances={"chase-ur": balance})
    assert options(result)["chase-ur"]["shortfall"] == short


@pytest.mark.parametrize(
    ("question", "needed", "received"),
    [
        ("How many Hyatt points do I get for 20,000 Chase points?", None, 15_000),
        ("Transfer 20k points from Chase to Hyatt", None, 15_000),
        ("If I convert 21,500 Sapphire points to Hyatt, what do I get?", None, 15_750),
        ("I have 60k Chase points, is that enough for a 45k Hyatt night?", 60_000, 45_000),
        ("Should I transfer Chase points to World of Hyatt? I need 15000 points", 20_000, None),
        ("I have 5,000 Hyatt points and need 15,000. How many Chase points?", 20_000, None),
        ("What is the Chase to Hyatt transfer ratio?", None, None),
    ],
)
def test_amounts_are_read_the_right_way_round(
    context: AdvisorKBContext, question: str, needed: int | None, received: int | None
) -> None:
    option = options(ask(context, question))["chase-ur"]
    assert (option["ratio_from"], option["ratio_to"]) == (4, 3)
    assert option["source_points_needed"] == needed
    assert option["points_received"] == received


def test_every_card_named_is_answered(context: AdvisorKBContext) -> None:
    found = options(ask(context, "How many Chase or Bilt points for a 15,000 point Hyatt night?"))
    assert set(found) == {"chase-ur", "bilt-rewards"}


def test_a_card_that_cannot_transfer_is_said_plainly(context: AdvisorKBContext) -> None:
    result = ask(context, "How many Citi points do I need for a 15000 point Hyatt night?")
    option = options(result)["citi-typ"]
    assert option["route_found"] is False
    assert option["source_points_needed"] is None
    assert "no transfer rate" in result.summary_markdown
    assert "Check with the card issuer" in result.summary_markdown


def test_a_missing_hotel_price_is_asked_for(context: AdvisorKBContext) -> None:
    question = "How many Chase points do I need for a Hyatt in Tokyo?"
    result = ask(context, question, points_balances={"chase-ur": 20_000})
    assert "how many points the night costs" in result.summary_markdown
    assert "how many points the night costs" not in ask(context, HYATT_NIGHT).summary_markdown


def test_a_several_night_total_is_flagged(context: AdvisorKBContext) -> None:
    result = ask(context, "How many Chase points for 3 nights at Hyatt at 15,000 points?")
    assert options(result)["chase-ur"]["source_points_needed"] == 20_000
    assert "per night" in result.summary_markdown


@pytest.mark.parametrize(
    "question",
    [
        "Hyatt for 5 nights at $450 a night, cash or Chase points?",
        "Is it better to pay cash or transfer Chase points to Hyatt?",
        "Hilton free night certificate or points for 5 nights?",
        "Infinia SmartBuy split stay at Accor for 4 nights",
    ],
)
def test_price_comparisons_still_get_a_comparison(
    context: AdvisorKBContext, question: str
) -> None:
    assert ask(context, question).intent_kind == "hotel_arbitrage"


def test_a_model_reading_without_a_card_asks_for_one(context: AdvisorKBContext) -> None:
    intent = ConciergeIntent(intent_kind="points_transfer", miles_required=15_000)
    llm = ScriptedLLMClient({"concierge_parse": [intent]})
    result = ask(context, "points for Hyatt?", use_llm=True, llm=llm)
    assert result.computed_result["options"] == []
    assert "which card" in result.summary_markdown.lower()
