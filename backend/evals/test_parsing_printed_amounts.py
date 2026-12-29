"""How banks print a fee of nothing, a cashback rate and the worth of a point."""

from __future__ import annotations

import pytest

from ingestion.parsing import (
    UnresolvedValueError,
    cashback_rate,
    parse_field_value,
    parse_rate_micro,
)


@pytest.mark.parametrize(
    "raw",
    [
        "lifetime-free",
        "Lifetime free credit card",
        "Zero annual fee",
        "no Joining/ Membership/ Annual fee",
        "Zero Joining & Annual Fees",
    ],
)
def test_a_fee_printed_as_no_charge_is_zero(raw: str) -> None:
    assert parse_field_value("annual_fee_minor", raw, expected=1) == 0


@pytest.mark.parametrize(
    "raw", ["Zero joining fee", "Zero annual fee on spends of ₹1 lakh", "lifetime-free add-on card"]
)
def test_a_fee_free_only_in_part_is_not_read_as_zero(raw: str) -> None:
    with pytest.raises(UnresolvedValueError):
        parse_field_value("annual_fee_minor", raw, expected=1)


def test_cashback_is_read_with_a_footnote_mark_or_with_the_rate_last() -> None:
    assert cashback_rate("1%* Cashback") == cashback_rate("1% cashback") == (1, 10_000)
    assert cashback_rate("cashback of 0.75%") == cashback_rate("0.75% cashback")
    assert cashback_rate("cashback of up to 7%") is None
    assert cashback_rate("up to 7%* cashback") is None


def test_a_points_worth_is_read_as_banks_print_it() -> None:
    assert parse_rate_micro("25p/point") == parse_rate_micro("25 paise per reward point") == 250_000
    assert parse_rate_micro("1 Travel Credit = Rs. 0.50") == 500_000
    assert parse_rate_micro("1 Reward Point = 1 Rupee") == 1_000_000
    assert parse_rate_micro("4 Travel Credits = Re. 1") == 250_000
    with pytest.raises(UnresolvedValueError):
        parse_rate_micro("up to 25p/point")


def test_dollars_and_dirhams_are_read_as_banks_print_them() -> None:
    for raw, minor in {
        "$95": 9_500,
        "US$1": 100,
        "AED 1,050": 105_000,
        "Dhs. 1,050": 105_000,
        "1,050 dirhams": 105_000,
        "dollar": 100,
        "every dollar": 100,
        "$0": 0,
    }.items():
        assert parse_field_value("annual_fee_minor", raw, expected=1) == minor, raw
    assert parse_field_value("forex_markup_bp", "No foreign transaction fees", expected=1) == 0
    assert parse_rate_micro("1 cent") == parse_rate_micro("100 points = $1") == 10_000
    assert parse_rate_micro("1 point = 1.25 cents") == parse_rate_micro("1.25¢ per point") == 12_500
    assert parse_rate_micro("1 fils") == 10_000
    assert cashback_rate("1.5% cash back") is not None
