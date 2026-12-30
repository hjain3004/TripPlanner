"""Lounge visits are a whole number or the word "unlimited", however the bank prints them."""

from __future__ import annotations

from typing import Any

import pytest

from core.models import Card
from ingestion.insert_validation import type_guide
from ingestion.parsing import UnresolvedValueError, parse_field_value

FIELD = "lounge_intl_visits_per_year"


@pytest.mark.parametrize("current", [type_guide(Card, FIELD), None, 12, "unlimited"])
@pytest.mark.parametrize(("raw", "value"), [("4", 4), ("Unlimited", "unlimited"), (8, 8)])
def test_a_count_is_a_number_and_unlimited_is_one_word(current: Any, raw: Any, value: Any) -> None:
    parsed = parse_field_value(FIELD, raw, expected=current)
    assert (parsed, type(parsed)) == (value, type(value))


@pytest.mark.parametrize("raw", ["4 or more", "-1", "2.5"])
def test_anything_else_is_refused(raw: str) -> None:
    with pytest.raises(UnresolvedValueError):
        parse_field_value(FIELD, raw, expected=None)
