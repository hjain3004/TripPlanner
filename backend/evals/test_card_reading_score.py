"""Scoring an AI's reading of a card against values a person already checked."""

from __future__ import annotations

from evals.card_reading_score import score

KNOWN = {
    "id": "example-gold",
    "annual_fee_minor": 250000,
    "forex_markup_bp": 350,
    "base_earn": {"points": 4, "per_amount_minor": 15000},
    "lounge_intl_visits_per_year": None,
    "provenance": {"confidence": 0.5},
}


def test_each_value_is_correct_blank_or_wrong() -> None:
    draft = {
        "annual_fee_minor": 250000,
        "base_earn": {"points": 5},
        "provenance": {"confidence": 0.0},
    }
    result = score(draft, KNOWN)
    assert result.correct == ("annual_fee_minor",)
    assert result.wrong == ("base_earn.points",)
    assert result.blank == ("base_earn.per_amount_minor", "forex_markup_bp")


def test_a_value_we_do_not_hold_is_reported_as_extra_not_as_right() -> None:
    result = score({"lounge_intl_visits_per_year": 6}, KNOWN)
    assert result.extra == ("lounge_intl_visits_per_year",)
    assert result.correct == ()


def test_equal_numbers_of_different_kinds_are_not_the_same_value() -> None:
    assert score({"annual_fee_minor": True}, {"annual_fee_minor": 1}).wrong == ("annual_fee_minor",)
