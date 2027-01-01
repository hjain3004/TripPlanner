"""Made-up US and UAE cards, from the bank's page to a plan.

Execution mode: real reading checks, seed files (a scratch copy), database and optimizer.
No model, no network. "Example Bank" and its pages are made up.
"""

from __future__ import annotations

import shutil
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
import yaml

from core.db import SEEDS_DIR, load_kb, seed_database
from core.home_currency import in_home_currency
from core.models import Channel, CostedTrip, SpendCategory, SpendLineItem, UserWallet
from core.optimizer import optimize
from evals.test_cp4_recompute import _spec, seed_report
from ingestion.auto_facts import Job, add_facts
from ingestion.contracts import PageKind, SourcePolicyRecord
from ingestion.countries import Country
from ingestion.parsing import cashback_rate, parse_field_value, spending_limit
from ingestion.reading_pack import CardDraft, pack_capture
from ingestion.validation import _sanity_findings

NOW = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)
URL = "https://www.example-bank.test/cards/one"

US_POINTS = {
    "fee": ("$95", "The annual fee is $95."),
    "abroad": ("No foreign transaction fees", "No foreign transaction fees."),
    "points": ("1", "Earn 1 point per dollar on all other purchases."),
    "amount": ("dollar", "Earn 1 point per dollar on all other purchases."),
    "worth": ("1 cent", "Each point is worth 1 cent when you book travel with us."),
}
UAE_POINTS = {
    "fee": ("AED 1,050", "Annual fee: AED 1,050 including VAT."),
    "abroad": ("2.99%", "Foreign currency transactions carry a fee of 2.99%."),
    "points": ("2", "Earn 2 points for every AED 1 spent."),
    "amount": ("AED 1", "Earn 2 points for every AED 1 spent."),
    "worth": ("1 fils", "Each point is worth 1 fils on our travel site."),
}
US_CASH = {
    "fee": ("$0", "The annual fee is $0."),
    "abroad": ("3%", "The foreign transaction fee is 3% of each purchase."),
    "points": ("1.5% cash back", "Earn 1.5% cash back on every purchase."),
    "amount": ("1.5% cash back", "Earn 1.5% cash back on every purchase."),
}
UAE_CASH = ("1.5% cashback", "Get 1.5% cashback on every purchase.")


class Bank:
    def __init__(self, root: Path) -> None:
        self.root, self.seeds = root, root / "seeds"
        shutil.copytree(SEEDS_DIR, self.seeds)
        self.policy = SourcePolicyRecord.model_validate(
            {
                "policy_id": "example-cards",
                "name": "Example",
                "owner": "Example Bank",
                "domain": "www.example-bank.test",
                "source_url": URL,
                "terms_url": "https://www.example-bank.test/terms",
                "terms_read_on": "2026-12-01",
                "automated_access_permitted": True,
                "manual_only": False,
                "allowed_page_classes": ["card_page"],
                "minimum_delay_seconds": 30,
                "reviewed_on": "2026-12-01",
                "reviewed_by": "alice",
            }
        )

    def add(
        self,
        card_id: str,
        country: Country,
        says: dict[str, tuple[str, str]],
        more: Any = None,
        url: str = URL,
        limits_checked: str = "",
    ) -> Any:
        """Two readers answer the page. Neither is trusted for the country or the currency."""
        extra_text, extra_records, extra_inserts = more or ("", [], [])
        capture = self.root / f"{card_id}.html"
        lines = "".join(f"<p>{quote}</p>" for quote in dict.fromkeys(q for _, q in says.values()))
        capture.write_text(
            f"<html><body><h1>Example One Card</h1>{lines}{extra_text}</body></html>", "utf-8"
        )
        cards = {card_id: "Example One"}
        pack = pack_capture(
            capture, policy=self.policy, document_class=PageKind.CARD_PAGE, cards=cards
        )

        def record(path: str, key: str, table: str = "cards", row: str = card_id) -> Any:
            raw, quote = says[key]
            return dict(table=table, id=row, field_path=path, raw_value=raw, quote=quote)

        records = [
            record("annual_fee_minor", "fee"),
            record("forex_markup_bp", "abroad"),
            record("base_earn.points", "points"),
            record("base_earn.per_amount_minor", "amount"),
        ]
        inserts: list[Any] = [
            {
                "table": "cards",
                "id": card_id,
                "row": {
                    "issuer": "Example Bank",
                    "name": "Example One",
                    "country": "IN",
                    "fee_currency": "INR",
                    "base_earn": {"currency": "INR"},
                    "forex_markup_tax_bp": 1800,
                },
            }
        ]
        if "worth" in says:
            worth = f"{card_id}-travel"
            records.append(
                record("value_micro_major_per_point", "worth", "point_valuations", worth)
            )
            row = {"card_id": card_id, "currency": "INR", "path": "portal_flights"}
            inserts.append({"table": "point_valuations", "id": worth, "row": row})

        def draft(who: str) -> CardDraft:
            return CardDraft.model_validate(
                {
                    "schema": "tripwise.card-draft/v1",
                    "drafted_by": f"assistant:{who}",
                    "text_sha256": pack.text_sha256,
                    "records": records + extra_records,
                    "inserts": inserts + extra_inserts,
                }
            )

        job = Job(
            capture=capture,
            url=url,
            policy=self.policy,
            document_class=PageKind.CARD_PAGE,
            captured_at=NOW,
            cards=cards,
            first=draft("one"),
            second=draft("two"),
            issuer="Example Bank",
            country=country,
            limits_checked=limits_checked,
        )
        return add_facts([job], seeds_dir=self.seeds, data_dir=self.root / "data", now=lambda: NOW)

    def row(self, name: str, row_id: str) -> dict[str, Any]:
        rows = yaml.safe_load((self.seeds / name).read_text("utf-8"))
        return next(row for row in rows if row["id"] == row_id)

    def spend(self, card_id: str, amount_minor: int, currency: str) -> Any:
        """The plan's own steps: seed the database, convert, optimize one payment."""
        database = self.root / "kb.db"
        seed_database(self.seeds, database)
        kb, notes = in_home_currency(load_kb(database), currency, [card_id])
        line = SpendLineItem(
            id="dinner",
            label="Dinner",
            category=SpendCategory.DINING,
            amount_minor=amount_minor,
            currency=currency,
            available_channels=[Channel.POS_DOMESTIC],
        )
        trip = CostedTrip(
            id="trip",
            origin="DEL",
            destination="SIN",
            home_currency=currency,
            booking_date=date(2026, 8, 1),
            trip_start_date=date(2026, 9, 1),
            lines=[line],
        )
        return optimize(trip, UserWallet(card_ids=[card_id]), kb).assignments[0], notes


@pytest.fixture
def bank(tmp_path: Path) -> Bank:
    return Bank(tmp_path)


def test_a_us_card_is_stored_in_dollars_whatever_the_readers_wrote(bank: Bank) -> None:
    assert "cards/us-one" in bank.add("us-one", "US", US_POINTS).added
    row = bank.row("cards.yaml", "us-one")
    assert (row["country"], row["fee_currency"], row["annual_fee_minor"]) == ("US", "USD", 9_500)
    assert (row["forex_markup_bp"], row["forex_markup_tax_bp"]) == (0, 0)
    assert row["base_earn"] == {"points": 1, "per_amount_minor": 100, "currency": "USD"}
    worth = bank.row("point_valuations.yaml", "us-one-travel")
    assert (worth["value_micro_major_per_point"], worth["currency"]) == (10_000, "USD")


def test_a_us_card_earns_the_same_in_a_dollar_trip_and_a_rupee_trip(bank: Bank) -> None:
    bank.add("us-one", "US", US_POINTS)
    dollars, notes = bank.spend("us-one", 100_000, "USD")
    assert (dollars.points_earned, dollars.points_value_minor, notes) == (1_000, 1_000, [])
    rate = next(
        row
        for row in yaml.safe_load((SEEDS_DIR / "fx_rates.yaml").read_text("utf-8"))
        if (row["base"], row["quote"]) == ("USD", "INR")
    )["rate_micro"]
    rupees, notes = bank.spend("us-one", 100_000 * rate // 1_000_000, "INR")
    assert rupees.points_earned == 1_000
    assert "earns in USD" in notes[0]


def test_a_uae_card_is_stored_in_dirhams_and_works_in_a_dirham_trip(bank: Bank) -> None:
    assert "cards/uae-one" in bank.add("uae-one", "AE", UAE_POINTS).added
    row = bank.row("cards.yaml", "uae-one")
    assert (row["country"], row["fee_currency"], row["annual_fee_minor"]) == ("AE", "AED", 105_000)
    assert (row["forex_markup_bp"], row["forex_markup_tax_bp"]) == (299, 500)
    paid, notes = bank.spend("uae-one", 50_000, "AED")
    assert (paid.points_earned, paid.points_value_minor, notes) == (1_000, 1_000, [])


def test_a_uae_card_is_left_out_of_a_rupee_trip_and_named(bank: Bank) -> None:
    bank.add("uae-one", "AE", UAE_POINTS)
    paid, notes = bank.spend("uae-one", 50_000, "INR")
    assert paid.card_id == "cash_only"
    assert "Example Bank Example One is not used" in notes[0]


@pytest.mark.parametrize(
    ("country", "currency", "says", "unit"),
    [
        ("US", "USD", US_CASH, "cent"),
        ("AE", "AED", UAE_POINTS | {"points": UAE_CASH, "amount": UAE_CASH}, "fils"),
    ],
)
def test_cash_back_outside_india_counts_small_payments(
    bank: Bank, country: Country, currency: str, says: dict[str, tuple[str, str]], unit: str
) -> None:
    bank.add("cash-one", country, {k: v for k, v in says.items() if k != "worth"})
    worth = bank.row("point_valuations.yaml", "cash-one-cashback-val")
    assert (worth["value_micro_major_per_point"], worth["currency"]) == (10_000, currency)
    assert f"one {unit}" in worth["conditions"]
    small, _ = bank.spend("cash-one", 9_900, currency)
    assert small.points_value_minor == 147  # 1.5% of 99 is 1.485; whole steps of 2 are counted
    large, _ = bank.spend("cash-one", 1_000_000, currency)
    assert large.points_value_minor == 15_000


RATE = "Earn 5% cash back on dining."
LIMIT = "Dining cash back is limited to $50 a month."


def test_a_us_cash_back_limit_in_dollars_is_kept_in_the_same_unit(bank: Bank) -> None:
    more = dining(
        [("earn.points", "5% cash back", RATE), ("earn.per_amount_minor", "5% cash back", RATE)],
        f"<p>{RATE}</p><p>{LIMIT}</p>",
        cap=("$50", LIMIT),
    )
    assert bank.add("us-one", "US", US_CASH, more).left_out == []
    paid, _ = bank.spend("us-one", 200_000, "USD")
    # USD 50 on the first USD 1,000, then the ordinary 1.5% on the other USD 1,000.
    assert paid.points_value_minor == 5_000 + 1_500


def dining(
    quoted: list[tuple[str, str, str]], page: str, cap: tuple[str, str] | None = None
) -> tuple[str, list[Any], list[Any]]:
    """A higher rate on dining for the card "us-one"."""
    if cap is not None:
        quoted = [*quoted, ("cap.max_points", *cap)]
    rule = "us-one-dining"
    records = [
        dict(table="reward_rules", id=rule, field_path=path, raw_value=raw, quote=said)
        for path, raw, said in quoted
    ]
    row: dict[str, Any] = {
        "card_id": "us-one",
        "description": "Dining",
        "earn": {"currency": "INR"},
        "categories": ["dining"],
    }
    if cap is not None:
        row["cap"] = {"period": "calendar_month"}
    return page, records, [{"table": "reward_rules", "id": rule, "row": row}]


THREE = "Restaurants give you 3 points for each $1."
NOT_COUNTED = (
    "Example Bank does not count some payments (including, but not limited to, gift vouchers), "
    "and these won't earn points."
)


def three(page: str) -> tuple[str, list[Any], list[Any]]:
    return dining([("earn.points", "3", THREE), ("earn.per_amount_minor", "$1", THREE)], page)


CHECKED = "the bank's page and an independent review name none"


@pytest.mark.parametrize("country", ["US", "IN"])
def test_a_reader_who_looked_for_a_limit_and_found_none_can_say_where(
    bank: Bank, country: Country
) -> None:
    rupees = {
        "fee": ("Rs. 500", "The annual fee is Rs. 500."),
        "abroad": ("3.5%", "Foreign currency mark-up: 3.5%."),
        "points": ("1", "Earn 1 point for every Rs. 100 on other purchases."),
        "amount": ("Rs. 100", "Earn 1 point for every Rs. 100 on other purchases."),
        "worth": ("Rs. 0.25", "Each point is worth Rs. 0.25 on our travel site."),
    }
    amount = "$1" if country == "US" else "Rs. 100"
    rate = f"Restaurants give you 3 points for each {amount}."
    quoted = [("earn.points", "3", rate), ("earn.per_amount_minor", amount, rate)]
    says = US_POINTS if country == "US" else rupees
    more = dining(quoted, f"<p>{rate}</p>")
    result = bank.add("us-one", country, says, more, limits_checked=CHECKED)
    assert result.left_out == []
    notes = bank.row("reward_rules.yaml", "us-one-dining")["provenance"]["notes"]
    assert f"No limit was found for this rate: {CHECKED}." in notes


def test_saying_there_is_no_limit_does_not_hide_one_beside_the_rate(bank: Bank) -> None:
    rate = "Restaurants give you 3 points for each $1, on up to $500 a month."
    quoted = [("earn.points", "3", rate), ("earn.per_amount_minor", "$1", rate)]
    more = dining(quoted, f"<p>{rate}</p>")
    result = bank.add("us-one", "US", US_POINTS, more, limits_checked=CHECKED)
    assert "reward_rules/us-one-dining" not in result.added


def test_a_yearly_limit_on_spending_is_stored_in_points(bank: Bank) -> None:
    rate = "Restaurants give you 4 points for each $1, on up to $50,000 in purchases per year."
    quoted = [("earn.points", "4", rate), ("earn.per_amount_minor", "$1", rate)]
    page, records, inserts = dining(quoted, f"<p>{rate}</p>", (rate[21:-10], rate))
    inserts[0]["row"]["cap"]["period"] = "calendar_year"
    result = bank.add("us-one", "US", US_POINTS, (page, records, inserts))
    assert result.left_out == []
    cap = bank.row("reward_rules.yaml", "us-one-dining")["cap"]
    assert (cap["max_points"], cap["period"]) == (200_000, "calendar_year")
    paid, _ = bank.spend("us-one", 5_100_000, "USD")  # $1,000 of it earns the ordinary 1 point
    assert paid.points_earned == 201_000


@pytest.mark.parametrize(
    ("raw", "limit"),
    [
        ("8 Hotel Points per ₹150 up to a monthly spend threshold of INR 10 Lakh", (8, 15_000)),
        # The words of the next column, as they come out of the file.
        (
            "4 on Travel & Points per Fun ₹150 up to a monthly spend threshold of INR 5 Lakh",
            (4, 15_000),
        ),
        ("4 Points per ₹150 spent on Travel up to a monthly spend of INR 5 Lakh", None),
        (
            "8 Points per ₹150 and 2 Points per ₹150 up to a monthly spend threshold of INR 1 Lakh",
            None,
        ),
    ],
)
def test_a_limit_on_rupees_spent_is_read_only_beside_its_own_rate(
    raw: str, limit: tuple[int, int] | None
) -> None:
    lakh = 10_000_000
    found = spending_limit(raw)
    assert found == (limit and (*limit, (10 if "10 Lakh" in raw else 5) * lakh))


@pytest.mark.parametrize(
    ("field", "raw", "value"),
    [
        ("forex_markup_bp", "does not have foreign transaction fees", 0),
        ("forex_markup_bp", "without incurring foreign transaction fees", 0),
        ("earn.points", "1.5% back on everyday spend as Tata NeuCoins", 3),
        ("cap.max_points", "4X points at cafes (up to $15,000 in combined purchases", 60_000),
    ],
)
def test_wordings_of_airline_and_hotel_cards_are_read(field: str, raw: str, value: int) -> None:
    assert parse_field_value(field, raw, expected=0, currency="USD") == value


def test_a_card_can_say_it_pays_no_cashback_somewhere() -> None:
    assert cashback_rate("0% cashback") == (0, 10_000)


def test_a_us_rate_in_the_pages_own_earning_terms_needs_no_stated_limit(bank: Bank) -> None:
    result = bank.add("us-one", "US", US_POINTS, three(f"<p>{NOT_COUNTED} {THREE}</p>"))
    assert result.left_out == []
    paid, _ = bank.spend("us-one", 100_000, "USD")
    assert paid.points_earned == 3_000
    note = bank.row("reward_rules.yaml", "us-one-dining")["provenance"]["notes"]
    assert "earning terms printed on the page give no limit for this rate" in note


@pytest.mark.parametrize(
    "page",
    [
        f"<p>{THREE}</p><p>{NOT_COUNTED}</p>",  # an advertisement, not the terms
        f"<p>{NOT_COUNTED} {THREE} Then 1 point after $6,000 is spent.</p>",
        f"<p>{NOT_COUNTED} {THREE} This applies until $1,500 is spent.</p>",
        f"<p>{NOT_COUNTED} {THREE} This applies to the first $1,500.</p>",
        f"<p>{NOT_COUNTED} {THREE} You can earn a maximum of 900 points.</p>",
        f"<p>{NOT_COUNTED} {THREE} Bonus points are capped.</p>",
        f"<p>{NOT_COUNTED} {THREE} The bonus is limited to 900 points.</p>",
        f"<p>{NOT_COUNTED} {THREE} You earn it on $500 each month.</p>",
    ],
)
def test_a_us_rate_stays_out_when_its_terms_are_missing_or_name_a_limit(
    bank: Bank, page: str
) -> None:
    result = bank.add("us-one", "US", US_POINTS, three(page))
    assert "cards/us-one" in result.added
    assert "reward_rules/us-one-dining" not in result.added
    assert any("no limit" in line for line in result.left_out)


UNLIMITED = "Earn unlimited 3 points for every $1 on dining, plus 1 point on the rest."
STATED = "There's no limit to the amount of points you can earn with the card."


def stated(quote: str, page: str) -> tuple[str, list[Any], list[Any]]:
    return dining([("earn.points", "3", quote), ("earn.per_amount_minor", "$1", quote)], page)


@pytest.mark.parametrize(
    ("quote", "page"),
    [
        ("unlimited 3 points for every $1 on dining", f"<p>{UNLIMITED}</p>"),
        ("unlimited 3 points for every $1 on dining", f"<p>1% with no limits. {UNLIMITED}</p>"),
        (THREE, f"<p>{THREE}</p><p>{STATED}</p>"),
        (THREE, f"<p>{THREE}</p><p>{STATED}</p><p>Up to $120 in statement credits.</p>"),
    ],
)
def test_a_us_rate_the_bank_calls_unlimited_needs_no_other_terms(
    bank: Bank, quote: str, page: str
) -> None:
    result = bank.add("us-one", "US", US_POINTS, stated(quote, page))
    assert result.left_out == []
    note = bank.row("reward_rules.yaml", "us-one-dining")["provenance"]["notes"]
    assert "the page give no limit for this rate" in note


@pytest.mark.parametrize(
    ("quote", "page"),
    [
        # Only the other rate is called unlimited.
        (THREE, f"<p>Earn unlimited 1 point on everything. {THREE}</p>"),
        # A limit in the same sentence, or anywhere on a page that says "no limit" in general.
        ("unlimited 3 points for every $1 on dining", f"<p>{UNLIMITED} First $1,500 only.</p>"),
        (THREE, f"<p>{THREE}</p><p>{STATED}</p><p>3 points on up to $500 a month.</p>"),
        (THREE, f"<p>{THREE}</p><p>{STATED}</p><p>On the first $2,500 each quarter.</p>"),
        (THREE, f"<p>{THREE}</p><p>{STATED}</p><p>3% back as a credit on up to $900.</p>"),
    ],
)
def test_no_limit_on_one_rate_says_nothing_about_a_limited_one(
    bank: Bank, quote: str, page: str
) -> None:
    result = bank.add("us-one", "US", US_POINTS, stated(quote, page))
    assert "reward_rules/us-one-dining" not in result.added


TERMS_URL = "https://www.example-bank.test/cards/displayterms?card=one"
LATE = "Late payment: up to $41."
HOTEL = "Once a year, enjoy up to $300 off a hotel stay of 2 nights."
POSTED = "Earn 1 point for every $1 of purchases charged to the card each billing cycle."


@pytest.mark.parametrize(
    ("page", "url", "goes_in"),
    [
        (f"<p>{THREE}</p><p>{NOT_COUNTED}</p><p>{LATE}</p>", TERMS_URL, True),
        (f"<p>{THREE}</p><p>{NOT_COUNTED}</p><p>{HOTEL}</p>", TERMS_URL, True),
        (f"<p>{POSTED} {THREE}</p><p>{NOT_COUNTED}</p>", TERMS_URL, True),
        (f"<p>{POSTED} {THREE} 900 points a month.</p><p>{NOT_COUNTED}</p>", TERMS_URL, False),
        (f"<p>{THREE}</p><p>{NOT_COUNTED}</p>", URL, False),  # an advertisement
        (f"<p>{THREE}</p>", TERMS_URL, False),  # says nothing about what earns nothing
        (f"<p>{THREE}</p><p>{NOT_COUNTED}</p><p>On up to $6,000 spent.</p>", TERMS_URL, False),
        (f"<p>{THREE}</p><p>{NOT_COUNTED}</p><p>First $6,000 in purchases.</p>", TERMS_URL, False),
        (
            f"<p>{THREE}</p><p>{NOT_COUNTED}</p><p>Up to a maximum of $900 in points.</p>",
            TERMS_URL,
            False,
        ),
    ],
)
def test_a_us_banks_separate_terms_page_shows_there_is_no_limit(
    bank: Bank, page: str, url: str, goes_in: bool
) -> None:
    result = bank.add("us-one", "US", US_POINTS, three(page), url=url)
    assert ("reward_rules/us-one-dining" in result.added) is goes_in


@pytest.mark.parametrize(
    "rate",
    [
        "2X miles per dollar",
        "2X Hilton Honors Bonus Points for each dollar",
        "2X Membership Rewards points per dollar",
    ],
)
def test_a_multiple_printed_per_dollar_needs_no_other_line(bank: Bank, rate: str) -> None:
    line = f"Earn unlimited {rate} on every purchase."
    says = US_POINTS | {"points": (rate, line)}
    says["amount"] = says["points"]
    assert "cards/us-one" in bank.add("us-one", "US", says).added
    earn = {"points": 2, "per_amount_minor": 100, "currency": "USD"}
    assert bank.row("cards.yaml", "us-one")["base_earn"] == earn


SEASONAL = (
    "5 points at seasonal shops: Seasonal shops give you 5 points for each $1 until $900 is spent "
    "at seasonal shops each month. After $900 is spent at seasonal shops, you get 1 point."
)


def in_parts(*parts: str) -> str:
    return f"<p>{' '.join((NOT_COUNTED, '1 point: Other payments give you 1 point.', *parts))}</p>"


def test_a_limit_on_one_named_rate_does_not_keep_the_others_out(bank: Bank) -> None:
    page = in_parts(f"3 points at restaurants: {THREE}", SEASONAL, "Using points: Book a trip.")
    result = bank.add("us-one", "US", US_POINTS, three(page))
    assert result.left_out == []
    paid, _ = bank.spend("us-one", 100_000, "USD")
    assert paid.points_earned == 3_000


@pytest.mark.parametrize(
    "parts",
    [
        # the limit is on this rate
        (f"3 points at restaurants: {THREE} This is for the first $900.", SEASONAL),
        # a limit that does not say which rate it is about, wherever it stands
        (f"3 points at restaurants: {THREE}", SEASONAL, "After $900 is spent, you get 1 point."),
        (f"3 points at restaurants: {THREE}", SEASONAL, "Bonus points are capped at 900."),
        (f"3 points at restaurants: {THREE}", SEASONAL, "Using points: You get at most 900."),
        ("Bonus points are capped at 900.", f"3 points at restaurants: {THREE}", SEASONAL),
        # one limit for several rates
        (
            f"3 points at restaurants: {THREE}",
            SEASONAL,
            "Seasonal shops and all other rates are capped at 900 points.",
        ),
        (
            f"3 points at restaurants: {THREE}",
            SEASONAL,
            "Seasonal shops and restaurants together are capped at 900 points.",
        ),
        # the rate has no heading of its own
        (THREE, SEASONAL),
    ],
)
def test_a_limit_that_could_be_about_this_rate_keeps_it_out(
    bank: Bank, parts: tuple[str, ...]
) -> None:
    result = bank.add("us-one", "US", US_POINTS, three(in_parts(*parts)))
    assert "cards/us-one" in result.added
    assert "reward_rules/us-one-dining" not in result.added


def test_an_indian_card_page_never_replaces_the_banks_separate_terms(bank: Bank) -> None:
    says = {
        "fee": ("Rs. 500", "The annual fee is Rs. 500."),
        "abroad": ("3.5%", "Foreign currency mark-up: 3.5%."),
        "points": ("1", "Earn 1 point for every Rs. 100 on other purchases."),
        "amount": ("Rs. 100", "Earn 1 point for every Rs. 100 on other purchases."),
        "worth": ("Rs. 0.25", "Each point is worth Rs. 0.25 on our travel site."),
    }
    rate = "Restaurants give you 3 points for every Rs. 100."
    quoted = [("earn.points", "3", rate), ("earn.per_amount_minor", "Rs. 100", rate)]
    result = bank.add("us-one", "IN", says, dining(quoted, f"<p>{NOT_COUNTED} {rate}</p>"))
    assert "cards/us-one" in result.added
    assert "reward_rules/us-one-dining" not in result.added


def test_a_higher_us_rate_printed_as_3x_is_read_with_its_dollar_limit(bank: Bank) -> None:
    quote = "Earn 3X points on dining, on up to $5,000 a month; other purchases earn 1X."
    limit = "Dining bonus points are limited to 15,000 points a month."
    rule = "us-one-dining"

    def record(path: str, raw: str, said: str) -> Any:
        return dict(table="reward_rules", id=rule, field_path=path, raw_value=raw, quote=said)

    more = (
        f"<p>{quote}</p><p>{limit}</p>",
        [
            record("earn.points", "3X", quote),
            record("earn.per_amount_minor", "dollar", US_POINTS["amount"][1]),
            record("cap.max_points", "15,000", limit),
        ],
        [
            {
                "table": "reward_rules",
                "id": rule,
                "row": {
                    "card_id": "us-one",
                    "description": "Dining",
                    "earn": {"currency": "INR"},
                    "categories": ["dining"],
                    "cap": {"period": "calendar_month"},
                },
            }
        ],
    )
    result = bank.add("us-one", "US", US_POINTS, more)
    assert result.left_out == []
    paid, _ = bank.spend("us-one", 100_000, "USD")
    assert paid.points_earned == 3_000


@pytest.mark.parametrize(
    ("country", "says"),
    [
        ("US", US_POINTS | {"fee": ("Rs. 500", "The annual fee is Rs. 500.")}),
        ("IN", US_POINTS),
        ("AE", US_POINTS),
    ],
)
def test_a_page_in_another_currency_is_never_stored_as_this_countrys(
    bank: Bank, country: Country, says: dict[str, tuple[str, str]]
) -> None:
    result = bank.add("odd-one", country, says)
    assert result.added == []
    assert any("not this card's currency" in line for line in result.left_out)


@pytest.mark.parametrize(
    ("currency", "points", "allowed"),
    [("INR", 35, True), ("INR", 300, False), ("USD", 300, True), ("USD", 3_600, False)],
)
def test_the_limit_on_a_misread_rate_fits_the_currency(
    currency: str, points: int, allowed: bool
) -> None:
    row = {"earn": {"points": points, "per_amount_minor": 10_000, "currency": currency}}
    found = {finding.code for finding in _sanity_findings("reward_rules", row, today=NOW)}
    assert ("implausible_rate" not in found) is allowed


def test_a_whole_rupee_plan_uses_the_us_card_and_says_which_card_it_left_out(bank: Bank) -> None:
    bank.add("us-one", "US", US_POINTS)
    bank.add("uae-one", "AE", UAE_POINTS)
    database = bank.root / "plan.db"
    seed_database(bank.seeds, database)
    kb = load_kb(database)
    held = ["uae-one", "us-one"]
    report = seed_report(kb, _spec(UserWallet(card_ids=held)))
    result = report.optimizer_result
    assert {a.card_id for a in result.assignments} == {"us-one"}
    # One cent a dollar: the rewards are never worth more than 1% of what was spent.
    assert 0 < result.rewards_value_minor * 100 <= result.gross_minor
    assert all("needs_verification" in str(a.provenance_flags) for a in result.assignments)
    notes = [note for note in report.assumptions if "Example Bank Example One" in note]
    assert ["is not used" in notes[0], "earns in USD" in notes[1]] == [True, True]
