"""A request that names no place gets real places to choose from, never a silent guess."""

from __future__ import annotations

from agents.destination_ideas import IDEAS_NODE, names_a_destination
from agents.intake import run_intake
from agents.llm import ScriptedLLMClient
from core.db import load_kb
from gateway.catalog.regions import get_region

WISH = "From Bangalore, somewhere warm and quiet by the sea in March, 10 to 17 March 2027"


def _reading(destination: str) -> dict[str, object]:
    return {
        "home_country": "IN",
        "origin_city": "BLR",
        "destination_city": destination,
        "start_date": "2027-03-10",
        "end_date": "2027-03-17",
        "travelers": 1,
        "style": "balanced",
        "wallet": {"card_ids": []},
    }


def _ideas(*places: tuple[str, str]) -> dict[str, object]:
    return {
        "ideas": [{"place": p, "country": c, "why": "Warm and calm in March."} for p, c in places]
    }


def test_a_wish_without_a_place_gets_places_to_choose() -> None:
    llm = ScriptedLLMClient(
        {
            "intake": [_reading("HKT")],
            IDEAS_NODE: [
                _ideas(("Hoi An", "Vietnam"), ("Galle", "Sri Lanka"), ("Nowhere-at-all", ""))
            ],
        }
    )
    result = run_intake(WISH, load_kb(), llm)
    assert result.needs_clarification and result.trip_spec is None
    names = [idea.name for idea in result.destination_ideas]
    assert len(names) == 2, names  # the made-up name is dropped, never guessed
    assert "Hoi An" in names[0] and "Galle" in names[1]
    for idea in result.destination_ideas:
        assert get_region(idea.code) is not None
        assert idea.why == "Warm and calm in March."
    assert "These places fit what you asked for" in result.unresolved[0]


def test_a_named_place_is_planned_without_a_question() -> None:
    llm = ScriptedLLMClient({"intake": [_reading("G1857910")]})
    result = run_intake("Bangalore to Kyoto, 10 to 17 March 2027", load_kb(), llm)
    assert result.trip_spec is not None and not result.destination_ideas


def test_no_ideas_still_asks_where_to_go() -> None:
    llm = ScriptedLLMClient({"intake": [_reading("HKT")]})
    result = run_intake(WISH, load_kb(), llm)
    assert result.needs_clarification and not result.destination_ideas
    assert result.unresolved[0].startswith("Where would you like to go?")


def test_a_place_is_named_by_name_code_or_other_name() -> None:
    assert names_a_destination("a week in Kyoto please", "G1857910")
    assert names_a_destination("fly me to hkt", "HKT")
    assert not names_a_destination("somewhere warm", "HKT")
    assert not names_a_destination("anything", None)


def test_the_picked_place_is_planned() -> None:
    picked = "G1857910"  # Kyoto, one of the places offered
    llm = ScriptedLLMClient({"intake": [_reading("HKT")]})
    result = run_intake(WISH, load_kb(), llm, destination=picked)
    assert result.trip_spec is not None
    assert result.trip_spec.destination_city == picked
