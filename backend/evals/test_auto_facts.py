"""Card facts added without a person: two readings, the bank's own words, always labelled.

Execution mode: real staging, evidence checks, decision log, seed files (a scratch copy) and undo.
No model, no network. "Example Bank" and its page are made up.
"""

from __future__ import annotations

import copy
import shutil
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
import yaml

from core.db import SEEDS_DIR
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

    def add(self, first: CardDraft, second: CardDraft, **over: Any) -> Any:
        job = Job(
            capture=self.capture,
            url=URL,
            policy=self.policy,
            document_class=PageKind.CARD_PAGE,
            captured_at=over.pop("captured_at", NOW),
            cards={CARD: "Example Gold"},
            first=first,
            second=second,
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


def test_the_same_reader_twice_is_not_two_readings(bench: Bench) -> None:
    before = bench.bytes()
    result = bench.add(bench.draft("one"), bench.draft("one"))
    assert (result.added, result.apply_id) == ([], None)
    assert "two different readers" in result.left_out[0]
    assert bench.bytes() == before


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
    result = bench.add(bench.draft("one"), bench.draft("two", other))
    assert result.added == []
    assert any("not in the document" in line for line in result.left_out)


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


def test_a_limit_only_one_reader_saw_keeps_the_rate_out(bench: Bench) -> None:
    drafts = []
    for who, cap in (("one", None), ("two", "9,000")):
        records, insert = rule(f"{CARD}-air", FAST, "5", "flights", cap)
        drafts.append(bench.draft(who, ALL_RECORDS + records, [*ALL_INSERTS, insert]))
    result = bench.add(*drafts)
    assert result.added == BOTH
    assert any(f"{CARD}-air" in line for line in result.left_out)


def test_a_rate_with_no_stated_limit_on_a_card_page_is_left_out(bench: Bench) -> None:
    records, insert = rule(f"{CARD}-hotel", HOTEL, "7", "hotels", None)
    drafts = [
        bench.draft(who, ALL_RECORDS + records, [*ALL_INSERTS, insert]) for who in ("one", "two")
    ]
    result = bench.add(*drafts)
    assert result.added == BOTH
    assert any("no limit" in line for line in result.left_out)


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


def test_two_models_from_one_maker_are_not_two_readers(bench: Bench) -> None:
    result = bench.add(bench.draft("one-small"), bench.draft("one-4-large"))
    assert result.added == []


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


def test_a_card_with_no_agreed_value_for_its_points_is_left_out(bench: Bench) -> None:
    drafts = [bench.draft(who, CARD_RECORDS, [CARD_INSERT]) for who in ("one", "two")]
    result = bench.add(*drafts)
    assert result.added == [] and "no agreed value" in result.left_out[0]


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


def test_a_fee_in_a_web_table_whose_cells_run_together_is_read(bench: Bench) -> None:
    table = "<table><tr><td>Annual Fee</td><td>3000</td></tr></table>"
    bench.capture.write_text(PAGE.replace("<p>Annual fee: INR 3,000 plus taxes.</p>", table))
    records = copy.deepcopy(ALL_RECORDS)
    records[0] |= {"raw_value": "3000", "quote": "Annual Fee3000"}
    result = bench.add(bench.draft("one", records), bench.draft("two", records))
    assert result.added == BOTH, result.left_out
