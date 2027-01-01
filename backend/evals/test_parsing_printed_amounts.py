"""How banks print a fee of nothing, a cashback rate and the worth of a point."""

from __future__ import annotations

import pytest

from ingestion.auto_facts import unreadable_values
from ingestion.countries import other_money
from ingestion.parsing import (
    UnresolvedValueError,
    cashback_rate,
    parse_field_value,
    parse_rate_micro,
)
from ingestion.staging import EXTRACTION_SCHEMA, CuratorExtraction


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
    assert parse_rate_micro("1,000 Reward Points will be equivalent to ₹100") == 100_000
    assert parse_rate_micro("1.5 reward points = INR 1") == 666_666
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


def test_a_list_that_opens_with_cashback_lends_the_word_to_its_later_rates() -> None:
    opening = "6% cashback on dining spends (max AED 90 per statement), "
    assert cashback_rate(opening + "2% on grocery spends") == cashback_rate("2% cashback")
    assert cashback_rate(opening + "3% on fuel and 0.5% on all other spends") == (1, 20_000)
    broken = (
        opening.replace("per statement", "per\nstatement")
        + "3% on fuel\nand 0.5% on all\nother spends"
    )
    assert cashback_rate(broken) == (1, 20_000)


@pytest.mark.parametrize(
    "raw",
    [
        "0.5% on all other spends",  # says nothing about cashback
        "6% cashback on dining. 2% on grocery spends",  # another sentence
        "6% cashback on dining, up to 2% on grocery spends",
        "up to 6% cashback on dining, 2% on grocery spends",
        "6% cashback on dining, 2 points on fuel and 2% on grocery spends",
        "6% cashback on dining, 10% off at hotels and 2% on grocery spends",
        "6% cashback on dining, 2% on grocery spends (max AED 90)",
    ],
)
def test_a_list_that_leaves_any_doubt_is_not_read_as_cashback(raw: str) -> None:
    assert cashback_rate(raw) is None


@pytest.mark.parametrize(
    ("raw", "points", "amount"),
    [
        ("1.5 Example Points per AED 100", 3, 20_000),
        ("3.5 Example Rewards /  1 Spend", 7, 200),
        ("0.5 Example Rewards per 1 spent", 1, 200),
        ("2 Points for every AED 1,000 spent", 2, 100_000),
        ("1.25 miles per USD 1", 5, 400),
        ("0.5 Example Reward for every d 1 spent", 1, 200),
        ("For every  1 spend in the UAE (local currency)3.5Example rewards", 7, 200),
        ("For every AED 100 spent, earn 1.5 points", 3, 20_000),
    ("2.5 Reward points on every INR 100", 5, 20_000),
    ("For every `100 spent on your Card, you get 1.5 Reward Points", 3, 20_000),
    ("1% back as CRED Reward Points", 1, 10_000),
    ],
)
def test_a_part_point_becomes_whole_points_on_a_larger_amount(
    raw: str, points: int, amount: int
) -> None:
    assert parse_field_value("base_earn.points", raw, expected=0, currency="AED") == points
    assert parse_field_value("earn.per_amount_minor", raw, expected=0, currency="AED") == amount


@pytest.mark.parametrize(
    "raw",
    [
        "1.5",  # the amount is missing, so half a point cannot be stored
        "up to 1.5 Points per AED 100",
        "0.4% Points per AED 100",
        "0 Points per AED 100",
        "1.5 Points per AED 0",
        "1.5 Points per AED 100 on weekends",
        "For every 1 spend abroad Up to 1.5 points",
        "For every 1 spend above 5,000 1.5 points",
    ],
)
def test_an_unclear_part_point_is_refused(raw: str) -> None:
    with pytest.raises(UnresolvedValueError):
        parse_field_value("base_earn.points", raw, expected=0, currency="AED")


def test_the_dirham_sign_a_pdf_copies_as_d_is_read_only_for_an_aed_card() -> None:
    field = "value_micro_major_per_point"
    raw = "400,000 Example Rewards (d 1,000)"
    assert parse_field_value(field, raw, expected=0, currency="AED") == 2_500
    with pytest.raises(UnresolvedValueError):
        parse_field_value(field, raw, expected=0, currency="USD")


def test_a_calculator_that_answers_what_points_buy_in_cashback_gives_their_worth() -> None:
    field = "value_micro_major_per_point"
    raw = "50,000 Example Rewards?\n 200 Cashback"
    assert parse_field_value(field, raw, expected=0, currency="AED") == 4_000
    with pytest.raises(UnresolvedValueError):  # no currency printed, so only the bank's own
        parse_field_value(field, raw, expected=0, currency="INR")
    with pytest.raises(UnresolvedValueError):
        parse_field_value(field, "50,000 Example Rewards? 200 Shopping", expected=0, currency="AED")


@pytest.mark.parametrize("sign", ["\u20c3", "\ueadf"])
def test_the_new_dirham_sign_counts_as_aed(sign: str) -> None:
    fee = parse_field_value("annual_fee_minor", f"{sign} 1,200", expected=0, currency="AED")
    rate = f"1.5 Example Points per {sign}1 spent"
    worth = f"50,000 Example Rewards?\n{sign} 200 Cashback"
    field = "value_micro_major_per_point"
    assert fee == 120_000
    assert parse_field_value("base_earn.points", rate, expected=0, currency="AED") == 3
    assert parse_field_value(field, worth, expected=0, currency="AED") == 4_000
    assert other_money(f"{sign}1,200", "IN") == other_money(f"{sign}1,200", "US") == "AED"
    assert other_money(f"{sign}1,200", "AE") is None


def test_a_reader_is_told_about_values_in_the_cards_own_currency() -> None:
    raw = "50,000 Example Rewards?\n200 Cashback"
    extraction = CuratorExtraction.model_validate(
        {
            "schema_version": EXTRACTION_SCHEMA,
            "curator_id": "example",
            "records": [
                {
                    "table": "point_valuations",
                    "id": "example-all-cashback-val",
                    "field_path": "value_micro_major_per_point",
                    "raw_value": raw,
                    "quote": raw,
                }
            ],
        }
    )
    assert unreadable_values(extraction, "AE") == []
    assert unreadable_values(extraction, "IN")


@pytest.mark.parametrize(
    ("raw", "rate"),
    [
        ("3% Reward Points", (3, 10_000)),
        ("1.5% back as NeuCoins", (3, 20_000)),
        ("1% CashPoint", (1, 10_000)),
        ("10% rewards", (10, 10_000)),
        ("2% ICICI Bank reward points", (2, 10_000)),
        ("Rewards points earned on every transaction\n3%", (3, 10_000)),
        ("Earn Points on every spend 2.5% On International Spend 2%", (2, 10_000)),
        ("Earn Points on every ₹100 spend 4 On International Spend 2 On Domestic", (2, 10_000)),
        (
            "Earn Emirates Skywards miles on every ₹100 spend\n1.5\nOn International Spend\n"
            "1.5\nOn Domestic",
            (3, 20_000),
        ),
    ],
)
def test_a_rate_printed_as_a_percentage_or_in_a_list_is_read(
    raw: str, rate: tuple[int, int]
) -> None:
    points = parse_field_value("base_earn.points", raw, expected=0)
    amount = parse_field_value("base_earn.per_amount_minor", raw, expected=0)
    assert (points, amount) == rate


@pytest.mark.parametrize(
    "raw",
    ["up to 3% Reward Points", "3%", "3% off", "Earn Points on every ₹100 spend 2", "0% points"],
)
def test_a_percentage_that_is_not_plainly_a_points_rate_is_refused(raw: str) -> None:
    with pytest.raises(UnresolvedValueError):
        parse_field_value("base_earn.points", raw, expected=0)


@pytest.mark.parametrize(
    "printed", ["excluded from Reward Points", "are excluded from earning reward points"]
)
def test_spending_the_bank_excludes_from_points_earns_none(printed: str) -> None:
    """AU's ixigo page: "International transactions are excluded from Reward Points"."""
    assert parse_field_value("earn.points", printed, expected=0) == 0


def test_an_exclusion_from_something_else_is_not_a_rate_of_nothing() -> None:
    with pytest.raises(UnresolvedValueError):
        parse_field_value("earn.points", "excluded from lounge access", expected=0)


@pytest.mark.parametrize(
    ("raw", "points", "amount"),
    [
        ("1.5 points per dollar spent", 3, 200),
        ("1.5x miles for every dollar", 3, 200),
        ("2X miles per dollar", 2, 100),
        ("2 Example® miles for every $1", 2, 100),
        ("2 Example ® miles for every $1", 2, 100),
        ("1.5 points for every $1 you spend", 3, 200),
    ],
)
def test_points_for_each_dollar_are_read(raw: str, points: int, amount: int) -> None:
    assert parse_field_value("base_earn.points", raw, expected=1, currency="USD") == points
    assert (
        parse_field_value("base_earn.per_amount_minor", raw, expected=1, currency="USD") == amount
    )


def test_cash_rewards_are_read_as_cashback() -> None:
    assert cashback_rate("2% cash rewards") == cashback_rate("2% cash back") == (2, 10_000)


@pytest.mark.parametrize(
    "raw",
    [
        "25,000 online bonus points offer (a $250 value)",
        "60,000 online bonus points offer — a $600 value",
        "52,800 miles per year, that’s $ 528",
        "10,000 ThankYou® Points for a $100 direct deposit",
        "10,000 bonus miles (equal to $100 towards travel)",
        "540,000 miles in your first year, a $5,400 value",
        "20,000 bonus points after spending $1,000 in the first 3 months of account opening, "
        "redeemable for $200 in gift cards",
        "60,000 bonus points after spending $4,000 in the first 3 months of account opening, "
        "redeemable for $600 in gift cards or travel rewards",
    ],
)
def test_a_number_of_points_with_its_dollar_value_gives_the_worth(raw: str) -> None:
    assert parse_rate_micro(raw) == 10_000


@pytest.mark.parametrize(
    "raw",
    [
        "75,000 bonus points, up to a $750 value",
        "75,000 bonus points and a $300 credit, a $1,050 value",
        "60,000 points after $4,000 in purchases — a $600 value",
        "60,000 bonus points after spending $4,000, redeemable for up to $600 in gift cards",
        "60,000 bonus points redeemable for $600 in onboard credit",
    ],
)
def test_a_value_that_is_a_limit_or_covers_more_is_not_read(raw: str) -> None:
    with pytest.raises(UnresolvedValueError):
        parse_rate_micro(raw)


@pytest.mark.parametrize("raw", ["Foreign Transaction None", "Foreign Purchase Transaction None"])
def test_a_fee_table_that_prints_none_for_foreign_payments_means_no_fee(raw: str) -> None:
    assert parse_field_value("forex_markup_bp", raw, expected=1) == 0


def test_none_alone_is_not_read_as_no_fee() -> None:
    with pytest.raises(UnresolvedValueError):
        parse_field_value("forex_markup_bp", "None", expected=1)
