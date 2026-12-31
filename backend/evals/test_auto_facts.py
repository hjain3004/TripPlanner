"""Card facts added without a person: read by AI, the bank's own words, always labelled.

Execution mode: real staging, evidence checks, decision log, seed files (a scratch copy) and undo.
No model, no network. "Example Bank" and its page are made up.
"""

from __future__ import annotations

import copy
import shutil
from collections.abc import Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
import yaml

from core.db import SEEDS_DIR
from core.models import SpendCategory
from ingestion.auto_facts import AUTO_ID, AutoFactsError, Job, add_facts, undo
from ingestion.contracts import PageKind, SourcePolicyRecord
from ingestion.reading_pack import CardDraft, pack_capture

NOW = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)
URL = "https://www.example-bank.test/cards/gold"
PAGE = """<html><head><title>Example Gold</title></head><body><h1>Example Gold Credit Card</h1>
<p>Annual fee: INR 3,000 plus taxes.</p>
<p>Foreign currency mark-up is 3.5% on every payment abroad.</p>
<p>Earn 2 points for every INR 100 spent on everything else.</p>
<p>Earn 5 points for every INR 100 spent on airline websites, limited to 9,000 points a month.</p>
<p>Earn 7 points for every INR 100 spent on hotel websites.</p>
<p>Payments abroad earn 1 point for every INR 100.</p>
<p>No reward points are earned on international spends.</p>
<p>Each point is worth INR 0.50 on our travel site.</p>
<p>Each point is worth up to INR 0.90 as a voucher.</p>
</body></html>"""
CARD = "example-gold"


def rec(path: str, raw: str, quote: str, table: str = "cards", row: str = CARD) -> dict[str, Any]:
    return {"table": table, "id": row, "field_path": path, "raw_value": raw, "quote": quote}


BASE = "Earn 2 points for every INR 100 spent on everything else."
FAST = "Earn 5 points for every INR 100 spent on airline websites, limited to 9,000 points a month."
HOTEL = "Earn 7 points for every INR 100 spent on hotel websites."
CARD_RECORDS = [
    rec("annual_fee_minor", "INR 3,000", "Annual fee: INR 3,000 plus taxes."),
    rec("forex_markup_bp", "3.5%", "Foreign currency mark-up is 3.5% on every payment abroad."),
    rec("base_earn.points", "2", BASE),
    rec("base_earn.per_amount_minor", "INR 100", BASE),
]
CARD_ROW = {
    "issuer": "Example Bank",
    "name": "Example Gold",
    "country": "IN",
    "network": "visa",
    "fee_currency": "INR",
    "base_earn": {"currency": "INR"},
    "forex_markup_tax_bp": 1800,
}
CARD_INSERT = {"table": "cards", "id": CARD, "row": CARD_ROW}
WORTH = f"{CARD}-travel"
WORTH_QUOTE = "Each point is worth INR 0.50 on our travel site."
WORTH_RECORD = rec(
    "value_micro_major_per_point", "INR 0.50", WORTH_QUOTE, "point_valuations", WORTH
)
WORTH_ROW = {"card_id": CARD, "currency": "INR", "path": "portal_flights"}
WORTH_INSERT = {"table": "point_valuations", "id": WORTH, "row": WORTH_ROW}
ALL_RECORDS = [*CARD_RECORDS, WORTH_RECORD]
ALL_INSERTS = [CARD_INSERT, WORTH_INSERT]
BOTH = [f"cards/{CARD}", f"point_valuations/{WORTH}"]


def rule(row_id: str, quote: str, points: str, category: str, cap: str | None) -> tuple[Any, Any]:
    records = [
        rec("earn.points", points, quote, "reward_rules", row_id),
        rec("earn.per_amount_minor", "INR 100", quote, "reward_rules", row_id),
    ]
    row: dict[str, Any] = {
        "card_id": CARD,
        "description": "More points",
        "earn": {"currency": "INR"},
        "categories": [category],
    }
    if cap is not None:
        records.append(rec("cap.max_points", cap, quote, "reward_rules", row_id))
        row["cap"] = {"period": "calendar_month"}
    return records, {"table": "reward_rules", "id": row_id, "row": row}


class Bench:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.url = URL
        self.seeds = root / "seeds"
        shutil.copytree(SEEDS_DIR, self.seeds)
        self.capture = root / "gold.html"
        self.capture.write_text(PAGE, encoding="utf-8")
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

    def outside(self) -> None:
        """From here on the saved copy is a card review site's, not the bank's."""
        self.url = "https://www.pickmycard.in/cards/example-gold"
        site = {"domain": "www.pickmycard.in", "source_url": self.url, "owner": "PickMyCard"}
        self.policy = self.policy.model_copy(update={"policy_id": "pickmycard", **site})

    def draft(self, who: str, records: Any = None, inserts: Any = None) -> CardDraft:
        pack = pack_capture(
            self.capture,
            policy=self.policy,
            document_class=PageKind.CARD_PAGE,
            cards={CARD: "Example Gold"},
        )
        return CardDraft.model_validate(
            {
                "schema": "tripwise.card-draft/v1",
                "drafted_by": f"assistant:{who}",
                "text_sha256": pack.text_sha256,
                "records": copy.deepcopy(ALL_RECORDS if records is None else records),
                "inserts": copy.deepcopy(ALL_INSERTS if inserts is None else inserts),
            }
        )

    def add(self, first: CardDraft, second: CardDraft | None = None, **over: Any) -> Any:
        job = Job(
            capture=self.capture,
            url=self.url,
            policy=self.policy,
            document_class=PageKind.CARD_PAGE,
            captured_at=over.pop("captured_at", NOW),
            cards={CARD: "Example Gold"},
            first=first,
            second=second,
            shown_as=over.pop("shown_as", {}),
        )
        return add_facts([job], seeds_dir=self.seeds, data_dir=self.root / "data", now=lambda: NOW)

    def rows(self, name: str) -> dict[str, Any]:
        return {row["id"]: row for row in yaml.safe_load((self.seeds / name).read_text())}

    def bytes(self) -> dict[str, bytes]:
        return {path.name: path.read_bytes() for path in self.seeds.iterdir()}


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    return Bench(tmp_path)


def test_two_matching_readings_add_a_card_labelled_as_unchecked(bench: Bench) -> None:
    before = bench.bytes()
    result = bench.add(bench.draft("one"), bench.draft("two"))
    assert result.added == BOTH
    row = bench.rows("cards.yaml")[CARD]
    assert (row["annual_fee_minor"], row["forex_markup_bp"]) == (300000, 350)
    assert row["base_earn"] == {"points": 2, "per_amount_minor": 10000, "currency": "INR"}
    label = row["provenance"]
    assert (label["verified_by"], label["needs_verification"]) == ("UNVERIFIED", True)
    assert "Not checked by a person" in label["notes"]
    assert (label["source_url"], label["source_type"]) == (URL, "official_page")
    after = (bench.seeds / "cards.yaml").read_bytes()
    assert after.startswith(before["cards.yaml"].rstrip())  # every earlier line is untouched


def test_adding_can_be_undone_exactly(bench: Bench) -> None:
    before = bench.bytes()
    result = bench.add(bench.draft("one"), bench.draft("two"))
    assert bench.bytes() != before
    undo(result.apply_id, data_dir=bench.root / "data", now=lambda: NOW)
    assert bench.bytes() == before


def test_one_reading_adds_a_card_and_says_so(bench: Bench) -> None:
    result = bench.add(bench.draft("one"))
    assert result.added == BOTH
    label = bench.rows("cards.yaml")[CARD]["provenance"]
    assert (label["verified_by"], label["needs_verification"]) == ("UNVERIFIED", True)
    assert "one AI reading" in label["notes"] and "Not checked by a person" in label["notes"]
    assert "agreed" not in label["notes"]


def test_the_same_reader_twice_counts_as_one_reading(bench: Bench) -> None:
    assert bench.add(bench.draft("one"), bench.draft("one")).added == BOTH
    assert "one AI reading" in bench.rows("cards.yaml")[CARD]["provenance"]["notes"]


def test_a_card_only_one_reader_named_goes_in_from_that_reader(bench: Bench) -> None:
    for drafts in (
        (bench.draft("one"), bench.draft("two", CARD_RECORDS, [])),
        (bench.draft("two", CARD_RECORDS, []), bench.draft("one")),
    ):
        result = bench.add(*drafts)
        assert result.added == BOTH
        undo(result.apply_id, data_dir=bench.root / "data", now=lambda: NOW)


def test_one_reader_fills_a_fact_the_other_missed(bench: Bench) -> None:
    no_fee = [r for r in ALL_RECORDS if r["field_path"] != "annual_fee_minor"]
    assert bench.add(bench.draft("one", no_fee), bench.draft("two")).added == BOTH
    assert bench.rows("cards.yaml")[CARD]["annual_fee_minor"] == 300000


def test_a_reader_without_the_card_can_still_contradict_it(bench: Bench) -> None:
    other = copy.deepcopy(CARD_RECORDS)
    other[2] |= {"raw_value": "5", "quote": FAST}
    result = bench.add(bench.draft("one"), bench.draft("two", other, []))
    assert result.added == []
    assert any("says something different" in line for line in result.left_out)


def test_a_required_value_the_readers_disagree_on_keeps_the_card_out(bench: Bench) -> None:
    other = copy.deepcopy(ALL_RECORDS)
    other[2]["raw_value"] = "100"
    before = bench.bytes()
    result = bench.add(bench.draft("one"), bench.draft("two", other))
    assert result.added == []
    assert any("base_earn" in line and "disagree" in line for line in result.left_out)
    assert bench.bytes() == before


def test_the_same_value_written_differently_is_agreement(bench: Bench) -> None:
    other = copy.deepcopy(ALL_RECORDS)
    other[0]["raw_value"] = "3,000"
    assert bench.add(bench.draft("one"), bench.draft("two", other)).added


def test_a_quote_that_is_not_on_the_page_refuses_the_reading(bench: Bench) -> None:
    other = copy.deepcopy(ALL_RECORDS)
    other[0]["quote"] = "Annual fee: INR 3,000 for ever."
    bad = bench.draft("two", other)
    result = bench.add(bad)
    assert result.added == []
    assert any("not in the document" in line for line in result.left_out)
    assert bench.add(bench.draft("one"), bad).added == BOTH  # the good reading is enough


def test_a_limited_rate_is_matched_even_when_readers_name_it_differently(bench: Bench) -> None:
    drafts = []
    for who, row_id in (("one", f"{CARD}-air"), ("two", f"{CARD}-airline-sites")):
        records, insert = rule(row_id, FAST, "5", "flights", "9,000")
        drafts.append(bench.draft(who, ALL_RECORDS + records, [*ALL_INSERTS, insert]))
    result = bench.add(*drafts)
    assert result.added == [
        f"cards/{CARD}",
        f"reward_rules/{CARD}-air",
        f"point_valuations/{WORTH}",
    ]
    assert bench.rows("reward_rules.yaml")[f"{CARD}-air"]["cap"]["max_points"] == 9000


def test_a_limit_only_one_reader_saw_is_kept_with_the_rate(bench: Bench) -> None:
    drafts = []
    for who, cap in (("one", None), ("two", "9,000")):
        records, insert = rule(f"{CARD}-air", FAST, "5", "flights", cap)
        drafts.append(bench.draft(who, ALL_RECORDS + records, [*ALL_INSERTS, insert]))
    for first, second in (drafts, drafts[::-1]):
        result = bench.add(first, second)
        assert bench.rows("reward_rules.yaml")[f"{CARD}-air"]["cap"]["max_points"] == 9000
        undo(result.apply_id, data_dir=bench.root / "data", now=lambda: NOW)


def test_a_rate_with_no_stated_limit_on_a_card_page_is_left_out(bench: Bench) -> None:
    records, insert = rule(f"{CARD}-hotel", HOTEL, "7", "hotels", None)
    drafts = [
        bench.draft(who, ALL_RECORDS + records, [*ALL_INSERTS, insert]) for who in ("one", "two")
    ]
    result = bench.add(*drafts)
    assert result.added == BOTH
    assert any("no limit" in line for line in result.left_out)


ABROAD = "Payments abroad earn 1 point for every INR 100."
NOTHING = "No reward points are earned on international spends."
EVERYTHING = [category.value for category in SpendCategory]


def abroad(points: str, quote: str) -> tuple[Any, Any]:
    records, insert = rule(f"{CARD}-abroad", quote, points, "dining", None)
    records[1]["quote"] = quote if "INR 100" in quote else BASE
    insert["row"] |= {"categories": EVERYTHING, "channels": ["pos_abroad"]}
    return records, insert


def test_a_lower_rate_abroad_needs_no_stated_limit(bench: Bench) -> None:
    records, insert = abroad("1", ABROAD)
    drafts = [
        bench.draft(who, ALL_RECORDS + records, [*ALL_INSERTS, insert]) for who in ("one", "two")
    ]
    result = bench.add(*drafts)
    assert f"reward_rules/{CARD}-abroad" in result.added
    row = bench.rows("reward_rules.yaml")[f"{CARD}-abroad"]
    assert row["earn"]["points"] == 1 and row["channels"] == ["pos_abroad"]
    assert row["description"] == "1 points per INR 100 on all spending paid abroad"


def test_a_card_that_earns_nothing_abroad_is_stored_as_earning_nothing(bench: Bench) -> None:
    records, insert = abroad("No reward points", NOTHING)
    result = bench.add(bench.draft("one", ALL_RECORDS + records, [*ALL_INSERTS, insert]))
    assert f"reward_rules/{CARD}-abroad" in result.added, result.left_out
    row = bench.rows("reward_rules.yaml")[f"{CARD}-abroad"]
    assert row["earn"]["points"] == 0
    assert row["description"] == "No points on all spending paid abroad"


def test_a_card_whose_page_prints_no_yearly_fee_says_so(bench: Bench) -> None:
    records = [r for r in ALL_RECORDS if r["field_path"] != "annual_fee_minor"]
    result = bench.add(bench.draft("one", records))
    assert result.added == BOTH, result.left_out
    row = bench.rows("cards.yaml")[CARD]
    assert row["annual_fee_minor"] is None
    assert "yearly fee was not found" in row["provenance"]["notes"]


def test_a_lounge_count_without_a_quote_is_dropped_and_the_card_kept(bench: Bench) -> None:
    typed = {**CARD_INSERT, "row": {**CARD_ROW, "lounge_intl_visits_per_year": 6}}
    result = bench.add(bench.draft("one", inserts=[typed, WORTH_INSERT]))
    assert result.added == BOTH, result.left_out
    assert bench.rows("cards.yaml")[CARD]["lounge_intl_visits_per_year"] is None


def test_a_lower_rate_abroad_goes_in_when_only_one_reader_saw_it(bench: Bench) -> None:
    records, insert = abroad("1", ABROAD)
    careful = bench.draft("one", ALL_RECORDS + records, [*ALL_INSERTS, insert])
    for drafts in ((careful, bench.draft("two")), (bench.draft("two"), careful)):
        result = bench.add(*drafts)
        assert f"reward_rules/{CARD}-abroad" in result.added
        undo(result.apply_id, data_dir=bench.root / "data", now=lambda: NOW)


def test_a_value_the_page_only_promises_up_to_is_left_out(bench: Bench) -> None:
    records, inserts = list(CARD_RECORDS), [CARD_INSERT]
    for row_id, path, raw, quote in (
        (
            "travel",
            "portal_flights",
            "INR 0.50",
            "Each point is worth INR 0.50 on our travel site.",
        ),
        ("shop", "voucher", "INR 0.90", "Each point is worth up to INR 0.90 as a voucher."),
    ):
        key = f"{CARD}-{row_id}"
        records.append(rec("value_micro_major_per_point", raw, quote, "point_valuations", key))
        row = {"card_id": CARD, "currency": "INR", "path": path}
        inserts.append({"table": "point_valuations", "id": key, "row": row})
    result = bench.add(bench.draft("one", records, inserts), bench.draft("two", records, inserts))
    assert result.added == [f"cards/{CARD}", f"point_valuations/{CARD}-travel"]
    assert any(f"{CARD}-shop" in line and "up to" in line for line in result.left_out)


@pytest.mark.parametrize(
    ("next_line", "goes_in"),
    [
        ("Airmiles conversion up to 0.5 airmiles", True),
        ("Air miles conversion up to 0.5 air miles", True),
        ("Products and vouchers up to 0.5", False),
        ("Products and vouchers up to INR 0.5", False),
    ],
)
def test_a_limit_in_airmiles_is_not_about_a_rupee_value(
    bench: Bench, next_line: str, goes_in: bool
) -> None:
    """HDFC prints a point's rupee worth just above "up to 0.5 airmiles"."""
    quote = f"Flights and hotel bookings INR 0.5 {next_line}"
    bench.capture.write_text(PAGE.replace("</body>", f"<p>{quote}</p></body>"), encoding="utf-8")
    key = f"{CARD}-flights"
    worth = rec("value_micro_major_per_point", "INR 0.5", quote, "point_valuations", key)
    row = {"card_id": CARD, "currency": "INR", "path": "portal_flights"}
    records = [*CARD_RECORDS, worth]
    inserts = [CARD_INSERT, {"table": "point_valuations", "id": key, "row": row}]
    result = bench.add(bench.draft("one", records, inserts), bench.draft("two", records, inserts))
    assert (f"point_valuations/{key}" in result.added) is goes_in, result.left_out


def test_a_rates_words_come_from_its_stored_numbers_not_from_a_reader(bench: Bench) -> None:
    records, insert = rule(f"{CARD}-air", FAST, "5", "flights", "9,000")
    insert["row"]["description"] = "50 points on everything"
    drafts = [
        bench.draft(who, ALL_RECORDS + records, [*ALL_INSERTS, insert]) for who in ("one", "two")
    ]
    bench.add(*drafts)
    words = bench.rows("reward_rules.yaml")[f"{CARD}-air"]["description"]
    assert words == "5 points per INR 100 on flights, up to 9,000 points a calendar month"


def test_a_second_rate_for_the_same_payment_is_left_out(bench: Bench) -> None:
    one, two = (rule(f"{CARD}-{n}", FAST, "5", "flights", "9,000") for n in ("air", "fly"))
    two[1]["row"]["channels"] = ["direct_airline"]
    records, inserts = ALL_RECORDS + one[0] + two[0], [*ALL_INSERTS, one[1], two[1]]
    result = bench.add(bench.draft("one", records, inserts), bench.draft("two", records, inserts))
    assert result.added == BOTH
    assert any("overlaps" in line for line in result.left_out)


def partner_rates(
    bench: Bench, *rates: tuple[str, str, list[str] | None], category: str = "flights"
) -> Any:
    """One reading of a page that prints these rates: (points, words, partners)."""
    records, inserts, lines = [*ALL_RECORDS], [*ALL_INSERTS], ""
    for number, (points, words, brands) in enumerate(rates):
        quote = (
            f"Earn {points} points for every INR 100 {words}, limited to {number + 2},000 points."
        )
        lines += f"<p>{quote}</p>"
        more, insert = rule(f"{CARD}-{number}", quote, points, category, f"{number + 2},000")
        if brands is not None:
            insert["row"]["brands"] = brands
        records, inserts = records + more, [*inserts, insert]
    bench.capture.write_text(PAGE.replace("</body>", f"{lines}</body>"), encoding="utf-8")
    return bench.add(bench.draft("one", records, inserts))


def test_a_partner_bonus_is_stored_with_its_airline_beside_the_travel_rate(bench: Bench) -> None:
    result = partner_rates(
        bench, ("7", "spent on IndiGo", ["indigo"]), ("3", "spent on travel", None)
    )
    rows = bench.rows("reward_rules.yaml")
    assert rows[f"{CARD}-0"]["brands"] == ["indigo"], result.left_out
    assert rows[f"{CARD}-0"]["description"].startswith(
        "7 points per INR 100 on flights with IndiGo, up to"
    )
    assert rows[f"{CARD}-1"]["brands"] is None


def test_bonuses_for_two_airlines_do_not_overlap(bench: Bench) -> None:
    result = partner_rates(
        bench, ("7", "spent on IndiGo", ["indigo"]), ("5", "spent on Air India", ["air_india"])
    )
    assert {f"reward_rules/{CARD}-0", f"reward_rules/{CARD}-1"} <= set(result.added)


def test_a_partner_rate_below_the_general_one_is_left_out(bench: Bench) -> None:
    result = partner_rates(
        bench, ("3", "spent on IndiGo", ["indigo"]), ("7", "spent on travel", None)
    )
    assert any("overlaps" in line for line in result.left_out)


def test_a_partner_the_bank_does_not_name_is_left_out(bench: Bench) -> None:
    result = partner_rates(bench, ("7", "spent on airline websites", ["indigo"]))
    assert f"reward_rules/{CARD}-0" not in result.added
    assert any("does not name IndiGo" in line for line in result.left_out), result.left_out


def test_two_models_from_one_maker_count_as_one_reading(bench: Bench) -> None:
    assert bench.add(bench.draft("gemini-4"), bench.draft("gemini-4-pro")).added == BOTH
    assert "one AI reading" in bench.rows("cards.yaml")[CARD]["provenance"]["notes"]


def test_undo_refuses_to_lose_a_later_change(bench: Bench) -> None:
    result = bench.add(bench.draft("one"), bench.draft("two"))
    path = bench.seeds / "cards.yaml"
    path.write_text(path.read_text() + "# a later note\n")
    with pytest.raises(AutoFactsError, match="changed after"):
        undo(result.apply_id, data_dir=bench.root / "data", now=lambda: NOW)


def test_an_existing_cards_fee_is_updated_and_the_rest_kept(bench: Bench) -> None:
    bench.add(bench.draft("one"), bench.draft("two"))
    bench.capture.write_text(PAGE.replace("INR 3,000 plus", "INR 4,000 plus"), encoding="utf-8")
    fee = [rec("annual_fee_minor", "INR 4,000", "Annual fee: INR 4,000 plus taxes.")]
    old = bench.rows("cards.yaml")
    result = bench.add(bench.draft("one", fee, []), bench.draft("two", fee, []))
    assert result.added == [f"cards/{CARD}"]
    new = bench.rows("cards.yaml")
    assert new[CARD]["annual_fee_minor"] == 400000
    assert {k: v for k, v in new.items() if k != CARD} == {
        k: v for k, v in old.items() if k != CARD
    }


def test_nothing_is_written_when_the_app_already_says_the_same(bench: Bench) -> None:
    bench.add(bench.draft("one"), bench.draft("two"))
    before = bench.bytes()
    result = bench.add(bench.draft("one"), bench.draft("two"))
    assert (result.added, result.apply_id) == ([], None)
    assert bench.bytes() == before


def test_an_older_copy_of_the_page_never_replaces_a_newer_fact(bench: Bench) -> None:
    bench.add(bench.draft("one"), bench.draft("two"))
    bench.capture.write_text(PAGE.replace("INR 3,000 plus", "INR 1,000 plus"), encoding="utf-8")
    fee = [rec("annual_fee_minor", "INR 1,000", "Annual fee: INR 1,000 plus taxes.")]
    result = bench.add(
        bench.draft("one", fee, []),
        bench.draft("two", fee, []),
        captured_at=datetime(2026, 11, 1, tzinfo=UTC),
    )
    assert result.added == []
    assert any("newer" in line for line in result.left_out)


def test_a_fact_a_person_checked_is_never_replaced(bench: Bench) -> None:
    bench.add(bench.draft("one"), bench.draft("two"))
    path = bench.seeds / "cards.yaml"
    rows = yaml.safe_load(path.read_text())
    for row in rows:
        if row["id"] == CARD:
            row["annual_fee_minor"] = 1
            row["provenance"] |= {"needs_verification": False, "verified_by": "alice"}
            row["provenance"]["last_verified"] = date(2026, 12, 1)
    path.write_text(yaml.safe_dump(rows, sort_keys=False))
    result = bench.add(bench.draft("one"), bench.draft("two"))
    assert result.added == []
    assert any("a person checked" in line for line in result.left_out)


def test_the_decision_is_logged_under_its_own_name_not_a_persons(bench: Bench) -> None:
    from ingestion.storage import FinancialIngestionStore

    bench.add(bench.draft("one"), bench.draft("two"))
    store = FinancialIngestionStore(bench.root / "data" / "ingestion.sqlite")
    curator = store.get_curator(AUTO_ID)
    assert curator is not None and "no person" in curator.display_name
    log = (bench.root / "data" / "history.jsonl").read_text()
    assert "assistant:one" in log and "assistant:two" in log and "INR 3,000" in log


def test_the_command_adds_then_undoes(bench: Bench, capsys: pytest.CaptureFixture[str]) -> None:
    from scripts.card_facts import main

    for who in ("one", "two"):
        (bench.root / f"{who}.json").write_text(bench.draft(who).model_dump_json(by_alias=True))
    (bench.root / "policies.yaml").write_text(
        yaml.safe_dump([bench.policy.model_dump(mode="json")])
    )
    job = {
        "capture": "gold.html",
        "url": URL,
        "policy_id": "example-cards",
        "document_class": "card_page",
        "captured_at": NOW.isoformat(),
        "cards": {CARD: "Example Gold"},
        "first": "one.json",
        "second": "two.json",
    }
    (bench.root / "jobs.yaml").write_text(yaml.safe_dump([job]))
    before, data = bench.bytes(), ["--data-dir", str(bench.root / "data")]
    files = ["--jobs", str(bench.root / "jobs.yaml")]
    files += ["--policies", str(bench.root / "policies.yaml")]
    assert main(["add", *files, "--seeds-dir", str(bench.seeds), *data]) == 0
    shown = capsys.readouterr().out
    assert f"Added    cards/{CARD}" in shown and bench.bytes() != before
    assert main(["undo", "--apply-id", shown.split()[-1], *data]) == 0
    assert bench.bytes() == before


def test_a_card_whose_bank_gives_no_worth_for_its_points_says_so(bench: Bench) -> None:
    result = bench.add(bench.draft("one", CARD_RECORDS, [CARD_INSERT]))
    assert result.added == [f"cards/{CARD}"]
    assert not [
        row for row in bench.rows("point_valuations.yaml").values() if row["card_id"] == CARD
    ]
    notes = bench.rows("cards.yaml")[CARD]["provenance"]["notes"]
    assert "No worth for its points was found" in notes


def test_a_worth_found_later_takes_that_note_off_the_card(bench: Bench) -> None:
    bench.add(bench.draft("one", CARD_RECORDS, [CARD_INSERT]))
    before = bench.rows("cards.yaml")
    result = bench.add(bench.draft("one", [WORTH_RECORD], [WORTH_INSERT]))
    assert result.added == [f"point_valuations/{WORTH}"], result.left_out
    after = bench.rows("cards.yaml")
    assert "No worth for its points" not in after[CARD]["provenance"]["notes"]
    after[CARD]["provenance"]["notes"] = before[CARD]["provenance"]["notes"]
    assert after == before


def test_a_card_whose_bank_prints_no_foreign_fee_says_so(bench: Bench) -> None:
    records = [r for r in ALL_RECORDS if r["field_path"] != "forex_markup_bp"]
    result = bench.add(bench.draft("one", records))
    assert result.added == BOTH, result.left_out
    row = bench.rows("cards.yaml")[CARD]
    assert row["forex_markup_bp"] is None
    assert "fee on payments abroad was not found" in row["provenance"]["notes"]


def test_a_review_site_fills_a_blank_and_is_named_beside_the_banks_page(bench: Bench) -> None:
    bench.add(bench.draft("one", [CARD_RECORDS[0], *CARD_RECORDS[2:]], [CARD_INSERT]))
    bench.outside()
    result = bench.add(bench.draft("one", [CARD_RECORDS[1], WORTH_RECORD], [WORTH_INSERT]))
    assert result.added == BOTH, result.left_out
    row = bench.rows("cards.yaml")[CARD]
    assert row["forex_markup_bp"] == 350
    label = row["provenance"]
    assert (label["source_url"], label["source_type"]) == (URL, "official_page")
    assert f"forex_markup_bp from PickMyCard, not the bank: {bench.url}" in label["notes"]
    assert "fee on payments abroad was not found" not in label["notes"]
    worth = bench.rows("point_valuations.yaml")[WORTH]["provenance"]
    assert (worth["source_url"], worth["source_type"]) == (bench.url, "crawl_draft")
    assert "PickMyCard, a card review site, not the bank" in worth["notes"]
    assert "bank's own page" not in worth["notes"]


def test_a_review_site_never_replaces_what_the_app_already_says(bench: Bench) -> None:
    bench.add(bench.draft("one"))
    before = bench.bytes()
    bench.outside()
    bench.capture.write_text(PAGE.replace("mark-up is 3.5%", "mark-up is 2.5%"), encoding="utf-8")
    quote = "Foreign currency mark-up is 2.5% on every payment abroad."
    result = bench.add(bench.draft("one", [rec("forex_markup_bp", "2.5%", quote)], []))
    assert result.added == []
    assert any("PickMyCard only fills blanks" in line for line in result.left_out)
    assert bench.bytes() == before


def test_only_the_spending_both_readers_named_gets_the_rate(bench: Bench) -> None:
    drafts = []
    for who, kinds in (("one", ["flights"]), ("two", ["flights", "hotels"])):
        records, insert = rule(f"{CARD}-air", FAST, "5", "flights", "9,000")
        insert["row"]["categories"] = kinds
        drafts.append(bench.draft(who, ALL_RECORDS + records, [*ALL_INSERTS, insert]))
    for first, second in (drafts, drafts[::-1]):
        result = bench.add(first, second)
        assert bench.rows("reward_rules.yaml")[f"{CARD}-air"]["categories"] == ["flights"]
        undo(result.apply_id, data_dir=bench.root / "data", now=lambda: NOW)


def test_a_condition_only_one_reader_saw_is_still_shown(bench: Bench) -> None:
    noted = copy.deepcopy(WORTH_INSERT)
    noted["row"]["conditions"] = "Only on weekdays, says one reader"
    bench.add(bench.draft("one"), bench.draft("two", None, [CARD_INSERT, noted]))
    shown = bench.rows("point_valuations.yaml")[WORTH]["conditions"]
    assert "conditions" in shown and "weekdays" not in shown


def test_a_fee_in_a_web_table_is_read(bench: Bench) -> None:
    table = "<table><tr><td>Annual Fee</td><td>3000</td></tr></table>"
    bench.capture.write_text(PAGE.replace("<p>Annual fee: INR 3,000 plus taxes.</p>", table))
    records = copy.deepcopy(ALL_RECORDS)
    records[0] |= {"raw_value": "3000", "quote": "Annual Fee 3000"}
    result = bench.add(bench.draft("one", records), bench.draft("two", records))
    assert result.added == BOTH, result.left_out


CASH_PAGE = """<html><body><h1>Example Gold Credit Card</h1>
<p>Annual fee: Nil</p>
<p>Foreign currency mark-up is 3.5% on every payment abroad.</p>
<p>Get 1.5% cashback on all other spends.</p>
<p>Get 5% cashback on hotel bookings, up to ₹500 a month.</p>
</body></html>"""


def _cash_draft() -> tuple[list[Any], list[Any]]:
    base, fast = "Get 1.5% cashback on all other spends.", "Get 5% cashback on hotel bookings"
    fast += ", up to ₹500 a month."
    records = [
        rec("annual_fee_minor", "Nil", "Annual fee: Nil"),
        CARD_RECORDS[1],
        rec("base_earn.points", "1.5% cashback", base),
        rec("base_earn.per_amount_minor", "1.5% cashback", base),
    ]
    more, insert = rule(f"{CARD}-hotels", fast, "5% cashback", "hotels", "₹500")
    more[1]["raw_value"] = "5% cashback"
    return records + more, [CARD_INSERT, insert]


def test_a_cashback_card_is_stored_as_rupee_points_worked_out_by_code(bench: Bench) -> None:
    bench.capture.write_text(CASH_PAGE, encoding="utf-8")
    records, inserts = _cash_draft()
    result = bench.add(
        bench.draft("gemini-4", records, inserts), bench.draft("claude-opus", records, inserts)
    )
    assert result.left_out == []
    card = bench.rows("cards.yaml")[CARD]
    assert card["annual_fee_minor"] == 0
    assert card["base_earn"] == {"points": 3, "per_amount_minor": 20_000, "currency": "INR"}
    fast = bench.rows("reward_rules.yaml")[f"{CARD}-hotels"]
    assert (fast["earn"]["points"], fast["earn"]["per_amount_minor"]) == (5, 10_000)
    assert fast["cap"]["max_points"] == 500
    worth = bench.rows("point_valuations.yaml")[f"{CARD}-cashback-val"]
    assert (worth["path"], worth["value_micro_major_per_point"]) == ("cashback", 1_000_000)


def test_cashback_and_points_are_never_mixed_on_one_card(bench: Bench) -> None:
    bench.capture.write_text(PAGE.replace("</body>", "<p>5% cashback on hotels.</p></body>"))
    more, insert = rule(f"{CARD}-hotels", "5% cashback on hotels.", "5% cashback", "hotels", None)
    more[1]["raw_value"] = "5% cashback"
    drafts = [
        bench.draft(who, [*ALL_RECORDS, *more], [*ALL_INSERTS, insert])
        for who in ("gemini-4", "claude-opus")
    ]
    result = bench.add(*drafts)
    assert result.added == BOTH
    assert any("limit" in line or "mixed" in line for line in result.left_out)


TERMS = """<html><body><h1>Example Bank general terms</h1>
<p>Foreign currency mark-up on all credit cards: 3.5%.</p>
<p>1 point = INR 0.25 on our travel site.</p></body></html>"""
EVERY = "example-all"


def _with_terms(
    bench: Bench,
    *,
    kind: str = "point",
    second_fee: str = "3.5%",
    exception: Sequence[str] = (),
    lounge: bool = False,
    second_rate: str | None = None,
) -> Any:
    """The card's page has no foreign currency fee and no worth; the bank's terms state both."""
    records = [r for r in CARD_RECORDS if r["field_path"] != "forex_markup_bp"]
    short = [
        {**r, "quote": second_rate} if second_rate and "base_earn" in r["field_path"] else r
        for r in records
    ]
    page = [
        bench.draft("gemini-4", records, [CARD_INSERT]),
        bench.draft("claude-opus", short, [CARD_INSERT]),
    ]
    terms = bench.root / "terms.html"
    named = {EVERY: kind, CARD: "Example Gold"}
    terms.write_text(
        TERMS.replace("3.5%.", f"3.5%. Prepaid cards: {second_fee}x. {EXCEPTION} {VISITS}"), "utf-8"
    )
    pack = pack_capture(terms, policy=bench.policy, document_class=PageKind.CARD_PAGE, cards=named)
    worth = f"{EVERY}-travel-val"

    def read(who: str, fee: str) -> CardDraft:
        return CardDraft.model_validate(
            {
                "schema": "tripwise.card-draft/v1",
                "drafted_by": f"assistant:{who}",
                "text_sha256": pack.text_sha256,
                "records": [
                    *([rec("forex_markup_bp", "1%", EXCEPTION)] if who in exception else []),
                    rec(
                        "forex_markup_bp",
                        fee,
                        TERMS_FEE if fee == "3.5%" else "Prepaid cards: 2%",
                        row=EVERY,
                    ),
                    rec(
                        "value_micro_major_per_point",
                        "1 point = INR 0.25",
                        "1 point = INR 0.25 on our travel site.",
                        "point_valuations",
                        worth,
                    ),
                    *([rec("lounge_intl_visits_per_year", "6", VISITS)] if lounge else []),
                ],
                "inserts": [
                    {
                        "table": "point_valuations",
                        "id": worth,
                        "row": {"card_id": EVERY, "currency": "INR", "path": "portal_flights"},
                    }
                ],
            }
        )

    base: dict[str, Any] = {
        "policy": bench.policy,
        "document_class": PageKind.CARD_PAGE,
        "captured_at": NOW,
    }
    jobs = [
        Job(
            bench.capture, URL, cards={CARD: "Example Gold"}, first=page[0], second=page[1], **base
        ),
        Job(
            terms,
            f"{URL}/terms",
            cards=named,
            first=read("gemini-4", "3.5%"),
            second=read("claude-opus", second_fee),
            **base,
        ),
    ]
    return add_facts(jobs, seeds_dir=bench.seeds, data_dir=bench.root / "data", now=lambda: NOW)


EXCEPTION = "Example Gold: 1%"
VISITS = "Example Gold lounge visits abroad: 6"
TERMS_FEE = "Foreign currency mark-up on all credit cards: 3.5%"


def test_the_banks_general_terms_fill_what_the_card_page_leaves_out(bench: Bench) -> None:
    result = _with_terms(bench)
    assert result.added == [f"cards/{CARD}", f"point_valuations/{CARD}-travel-val"]
    card = bench.rows("cards.yaml")[CARD]
    assert card["forex_markup_bp"] == 350
    assert f"forex_markup_bp from {URL}/terms" in card["provenance"]["notes"]
    worth = bench.rows("point_valuations.yaml")[f"{CARD}-travel-val"]
    assert (worth["card_id"], worth["value_micro_major_per_point"]) == (CARD, 250_000)
    assert worth["provenance"]["source_url"] == f"{URL}/terms"


def test_a_lounge_count_from_the_banks_terms_is_kept_with_the_card(bench: Bench) -> None:
    result = _with_terms(bench, lounge=True)
    assert f"cards/{CARD}" in result.added, result.left_out
    card = bench.rows("cards.yaml")[CARD]
    assert card["lounge_intl_visits_per_year"] == 6
    assert "lounge_intl_visits_per_year from" in card["provenance"]["notes"]


def test_a_general_worth_is_not_used_for_another_kind_of_point(bench: Bench) -> None:
    result = _with_terms(bench, kind="Example Bank")
    assert result.added == [f"cards/{CARD}"]
    notes = bench.rows("cards.yaml")[CARD]["provenance"]["notes"]
    assert "No worth for its points was found" in notes


def test_one_reader_naming_the_kind_of_point_is_enough_for_a_general_worth(bench: Bench) -> None:
    result = _with_terms(bench, kind="on", second_rate="2 points for every INR 100")
    assert f"point_valuations/{CARD}-travel-val" in result.added, result.left_out


def test_readers_who_disagree_on_the_general_terms_fill_nothing(bench: Bench) -> None:
    result = _with_terms(bench, second_fee="2%")
    assert result.added == []


def test_a_network_the_readers_disagree_on_is_left_blank(bench: Bench) -> None:
    other = {**CARD_INSERT, "row": {**CARD_ROW, "network": "rupay"}}
    result = bench.add(
        bench.draft("gemini-4"), bench.draft("claude-opus", inserts=[other, WORTH_INSERT])
    )
    assert result.added == BOTH
    assert bench.rows("cards.yaml")[CARD]["network"] is None


def test_a_named_exception_wins_over_the_fee_for_all_cards(bench: Bench) -> None:
    _with_terms(bench, exception=("gemini-4", "claude-opus"))
    assert bench.rows("cards.yaml")[CARD]["forex_markup_bp"] == 100


def test_an_exception_only_one_reader_saw_wins_over_the_general_fee(bench: Bench) -> None:
    _with_terms(bench, exception=("gemini-4",))
    assert bench.rows("cards.yaml")[CARD]["forex_markup_bp"] == 100


@pytest.mark.parametrize("typed", ["3X", "3"])
@pytest.mark.parametrize(
    ("unit", "ok"), [("1X = 1 Point per INR 200 spent.", True), ("Spend INR 200 or more.", False)]
)
def test_a_3x_rate_counts_only_when_the_bank_says_what_1x_is(
    bench: Bench, unit: str, ok: bool, typed: str
) -> None:
    bench.capture.write_text(PAGE.replace("</body>", f"<p>Earn 3X on all spends.</p><p>{unit}</p>"))
    records = [
        *CARD_RECORDS[:2],
        rec("base_earn.points", typed, "Earn 3X on all spends."),
        rec("base_earn.per_amount_minor", "INR 200", unit),
        WORTH_RECORD,
    ]
    result = bench.add(bench.draft("gemini-4", records), bench.draft("claude-opus", records))
    assert result.added == (BOTH if ok else [])
    if ok:
        earn = bench.rows("cards.yaml")[CARD]["base_earn"]
        assert (earn["points"], earn["per_amount_minor"]) == (3, 20_000)


def test_a_card_is_held_back_when_a_notice_gives_a_different_rate(bench: Bench) -> None:
    before = bench.bytes()
    notice = bench.root / "notice.html"
    line = "Example Gold: 2 points for every INR 200"
    notice.write_text(f"<html><body><h1>Revised rates</h1><p>{line}</p></body></html>", "utf-8")
    named = {CARD: "Example Gold"}
    pack = pack_capture(notice, policy=bench.policy, document_class=PageKind.CARD_PAGE, cards=named)

    def read(who: str) -> CardDraft:
        return CardDraft.model_validate(
            {
                "schema": "tripwise.card-draft/v1",
                "drafted_by": f"assistant:{who}",
                "text_sha256": pack.text_sha256,
                "records": [
                    rec("base_earn.points", "2", line),
                    rec("base_earn.per_amount_minor", "INR 200", line),
                ],
            }
        )

    base: dict[str, Any] = {
        "policy": bench.policy,
        "document_class": PageKind.CARD_PAGE,
        "captured_at": NOW,
        "cards": named,
    }
    makers = ("gemini-4", "claude-opus")
    page = [bench.draft(who) for who in makers]
    jobs = [
        Job(bench.capture, URL, first=page[0], second=page[1], **base),
        Job(notice, f"{URL}/notice", first=read(makers[0]), second=read(makers[1]), **base),
    ]
    result = add_facts(jobs, seeds_dir=bench.seeds, data_dir=bench.root / "data", now=lambda: NOW)
    assert result.added == [] and bench.bytes() == before
    assert any("says something different" in text for text in result.left_out)


# Offers: the same rules as cards, plus an end date quoted from the page.
OFFER = f"{CARD}-stayeasy"
DEAL = "10% instant discount on StayEasy hotels, maximum INR 2,000, till 31 March 2027."


def offer(quote: str = DEAL, **over: str | None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    values: dict[str, str | None] = {
        "merchant": "StayEasy",
        "discount_bp": "10%",
        "max_discount_minor": "INR 2,000",
        "valid_to": "31 March 2027",
        **over,
    }
    records = [
        rec(path, raw, quote, "offers", OFFER) for path, raw in values.items() if raw is not None
    ]
    row = {
        "card_id": CARD,
        "kind": "instant_discount",
        "channels": ["ota_generic"],
        "categories": ["hotels"],
    }
    return records, {"table": "offers", "id": OFFER, "row": row}


def with_offer(
    bench: Bench, line: str, one: tuple[Any, Any], two: tuple[Any, Any] | None = None
) -> Any:
    bench.capture.write_text(PAGE.replace("</body>", f"<p>{line}</p></body>"), encoding="utf-8")
    drafts = [
        bench.draft(who, ALL_RECORDS + records, [*ALL_INSERTS, insert])
        for who, (records, insert) in (("gemini-4", one), ("claude-opus", two or one))
    ]
    return bench.add(*drafts)


def test_an_offer_with_a_quoted_end_date_goes_in_labelled_as_unchecked(bench: Bench) -> None:
    result = with_offer(bench, DEAL, offer())
    assert f"offers/{OFFER}" in result.added, result.left_out
    row = bench.rows("offers.yaml")[OFFER]
    assert (row["merchant"], row["discount_bp"]) == ("StayEasy", 1000)
    assert (row["max_discount_minor"], row["valid_to"]) == (200_000, date(2027, 3, 31))
    assert (row["card_ids"], row["stacking_class"]) == ([CARD], "bank_offer")
    assert row["title"] == "10% off at StayEasy, at most INR 2,000"
    assert row["provenance"]["verified_by"] == "UNVERIFIED"
    assert "Not checked by a person" in row["provenance"]["notes"]


@pytest.mark.parametrize(
    ("line", "over", "why"),
    [
        (DEAL.replace(", till 31 March 2027", ""), {"valid_to": None}, "valid_to"),
        (DEAL.replace("31 March 2027", "1 June 2026"), {"valid_to": "1 June 2026"}, "ended"),
        (DEAL.replace(", maximum INR 2,000", ""), {"max_discount_minor": None}, "limit"),
        (DEAL.replace("10%", "Up to 10%"), {}, "up to"),
    ],
)
def test_an_offer_without_a_clear_end_limit_or_rate_stays_out(
    bench: Bench, line: str, over: dict[str, str | None], why: str
) -> None:
    result = with_offer(bench, line, offer(line, **over))
    assert OFFER not in bench.rows("offers.yaml")
    assert any(why in text for text in result.left_out), result.left_out
    assert f"cards/{CARD}" in result.added  # one bad offer does not hold back the card


def test_an_offer_the_readers_date_differently_stays_out(bench: Bench) -> None:
    line = DEAL.replace("till 31 March 2027", "from 1 March 2027 till 31 March 2027")
    result = with_offer(bench, line, offer(line), offer(line, valid_to="1 March 2027"))
    assert OFFER not in bench.rows("offers.yaml")
    assert any("disagree on valid_to" in text for text in result.left_out)


@pytest.mark.parametrize(
    ("text", "category", "ok"),
    [
        ("Earn 5 points for every INR 100 on online spends", "shopping", False),
        ("Earn 5 points for every INR 100 on online and offline shopping", "shopping", True),
        ("Earn 5 points for every INR 100 on utility bills", "other", False),
        ("Earn 5 points for every INR 100 on department stores", "shopping", True),
    ],
)
def test_a_rate_wider_than_the_bank_prints_is_left_out(
    bench: Bench, text: str, category: str, ok: bool
) -> None:
    quote = f"{text}, limited to 500 points a month."
    bench.capture.write_text(PAGE.replace("</body>", f"<p>{quote}</p></body>"))
    more, insert = rule(f"{CARD}-extra", quote, "5", category, "500")
    result = bench.add(bench.draft("one", [*ALL_RECORDS, *more], [*ALL_INSERTS, insert]))
    assert (f"reward_rules/{CARD}-extra" in result.added) is ok, result.left_out


def test_an_offer_only_one_reader_gave_goes_in_labelled_as_unchecked(bench: Bench) -> None:
    records, insert = offer()
    bench.capture.write_text(PAGE.replace("</body>", f"<p>{DEAL}</p></body>"), encoding="utf-8")
    result = bench.add(bench.draft("one", ALL_RECORDS + records, [*ALL_INSERTS, insert]))
    assert f"offers/{OFFER}" in result.added, result.left_out
    assert f"cards/{CARD}" in result.added
    row = bench.rows("offers.yaml")[OFFER]
    assert row["provenance"]["verified_by"] == "UNVERIFIED"
    assert "Not checked by a person" in row["provenance"]["notes"]


def test_a_card_can_be_shown_by_a_fuller_name_than_the_document_uses(bench: Bench) -> None:
    result = bench.add(bench.draft("one"), shown_as={CARD: "Example Visa Gold"})
    assert f"cards/{CARD}" in result.added, result.left_out
    assert bench.rows("cards.yaml")[CARD]["name"] == "Example Visa Gold"
