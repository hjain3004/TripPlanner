"""New tests use places other than the ten prepared cities, and testing can switch those ten off."""

from __future__ import annotations

import pytest

from agents.places import search_places, what_place
from evals.prepared_cities import (
    ABOUT_THE_RULE,
    NO_PREPARED_CITIES,
    REPO,
    every_test,
    names_one_of_the_ten,
    older_tests,
    uses_the_ten,
)
from gateway.catalog.regions import get_region, listed_regions, prepared_regions


def _on_the_ten() -> set[str]:
    named = {str(path.relative_to(REPO)) for path in every_test() if uses_the_ten(path)}
    return named - ABOUT_THE_RULE


def test_no_new_test_uses_one_of_the_ten() -> None:
    added = sorted(_on_the_ten() - older_tests())
    assert not added, f"use another place, such as Tokyo, Timbuktu or Cusco, in: {added}"


def test_the_list_of_older_tests_only_gets_shorter() -> None:
    gone = sorted(older_tests() - _on_the_ten())
    assert not gone, f"these no longer use the ten, so take them off the list: {gone}"


@pytest.mark.parametrize("text", ["a trip to Lake Como", "'LHR'", "DEL to SIN ", '"XIN"'])
def test_the_rule_sees_names_codes_and_airports(text: str) -> None:
    assert names_one_of_the_ten(text)


@pytest.mark.parametrize("text", ["Tokyo", '"HND"', "a NEW LINE", "Comorin", "the MIL scale"])
def test_the_rule_leaves_other_words_alone(text: str) -> None:
    assert not names_one_of_the_ten(text)


def test_switched_off_the_ten_cannot_be_planned(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(NO_PREPARED_CITIES, "1")
    assert listed_regions() == {}
    for code, region in prepared_regions().items():
        assert get_region(code) is None
        answer = what_place(region.city_name)
        assert answer.code is None and "left out while testing" in (answer.problem or "")
        assert code not in search_places(region.city_name)
    assert what_place("Tokyo").code == "G1850147"
