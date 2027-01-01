"""Points-transfer rates added without a person, when two readings of the bank's page agree.

Execution mode: real reading pack, quote checks, rates file (a scratch copy) and undo. No model,
no network. "Example Bank" and its pages are made up; the airline programmes are real names.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest

from core.db import SEEDS_DIR, load_seeded_kb, seed_database
from core.loyalty import kb_with_current_transfer_rates, load_loyalty_overlay_kb
from core.loyalty.catalog_loader import BANK_RATES_PATH, load_bank_transfer_rates
from ingestion.auto_facts import AutoFactsError, undo
from ingestion.auto_transfers import TransferDraft, TransferJob, add_transfers
from ingestion.contracts import PageKind, SourcePolicyRecord
from ingestion.reading_pack import pack_capture

NOW = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)
URL = "https://www.example-bank.test/transfers"
PAGE = """<html><body><h1>Example Gold and Example Blue: points transfer</h1>
<table><tr><th>Partner</th><th>Example Gold</th><th>Example Blue</th></tr>
<tr><td>Aeroplan</td><td>1:2</td><td>5:4</td></tr>
<tr><td>Flying Blue</td><td>1:2</td><td>5:4</td></tr>
<tr><td>Hilton Honors</td><td>1:2</td><td>5:4</td></tr>
<tr><td>Marriott Bonvoy</td><td>2:1</td><td>4:20</td></tr>
<tr><td>Moon Miles</td><td>1:1</td><td>1:1</td></tr></table>
<p>At least 1,000 points must be moved from Example Gold.</p>
<table><tr><th>Group A</th><th>Group B</th></tr>
<tr><td>Aeroplan</td><td>Hilton Honors</td></tr><tr><td>Flying Blue</td><td></td></tr></table>
</body></html>"""
NOTICE = """<html><body><h1>Changes to Example Gold</h1><p>Effective 01-01-2027:</p>
<p>For Group A: 2 Points = 1 Partner Mile</p><p>For Group B: 1 Point = 1 Partner Mile</p>
</body></html>"""
CARDS = {"example-gold": "Example Gold", "example-blue": "Example Blue"}


def rate(partner: str, gold: str, blue: str) -> dict[str, Any]:
    ratios = {"example-gold": gold, "example-blue": blue}
    return {"partner": partner, "ratios": ratios, "quote": f"{partner} {gold} {blue}"}


RATES = [
    rate("Aeroplan", "1:2", "5:4"),
    rate("Flying Blue", "1:2", "5:4"),
    rate("Hilton Honors", "1:2", "5:4"),
    rate("Marriott Bonvoy", "2:1", "4:20"),
    rate("Moon Miles", "1:1", "1:1"),
]
GROUPS = [
    {"group": "Group A", "partner": "Aeroplan", "quote": "Aeroplan Hilton Honors"},
    {"group": "Group B", "partner": "Hilton Honors", "quote": "Aeroplan Hilton Honors"},
    {"group": "Group A", "partner": "Flying Blue", "quote": "Flying Blue"},
]
LEAST = [
    {
        "card_id": "example-gold",
        "points": "1,000",
        "quote": "At least 1,000 points must be moved from Example Gold.",
    }
]
STARTS = {"value": "01-01-2027", "quote": "Effective 01-01-2027:"}
CHANGES = [
    {
        "partner": "Group A",
        "ratios": {"example-gold": "2 Points = 1 Partner Mile"},
        "quote": "For Group A: 2 Points = 1 Partner Mile",
        "starts": STARTS,
    },
    {
        "partner": "Group B",
        "ratios": {"example-gold": "1 Point = 1 Partner Mile"},
        "quote": "For Group B: 1 Point = 1 Partner Mile",
        "starts": STARTS,
    },
]


class Bench:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.rates = root / "loyalty" / "bank_transfer_rates.yaml"
        self.rates.parent.mkdir()
        self.rates.write_text("programs: []\ntransfer_edges: []\n", "utf-8")
        self.policy = SourcePolicyRecord.model_validate(
            {
                "policy_id": "example-transfers",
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
                "retention_policy": "test",
                "attribution_required": False,
                "reviewed_on": "2026-12-01",
                "reviewed_by": "test",
                "terms_version": "test",
            }
        )

    def job(
        self,
        name: str,
        page: str,
        cards: dict[str, str],
        first: dict[str, Any],
        second: dict[str, Any] | None = None,
        makers: tuple[str, str] = ("gemini-4", "claude-opus"),
    ) -> TransferJob:
        capture = self.root / f"{name}.html"
        capture.write_text(page, "utf-8")
        pack = pack_capture(
            capture, policy=self.policy, document_class=PageKind.CARD_PAGE, cards=cards
        )
        drafts = [
            TransferDraft.model_validate(
                {
                    "schema": "tripwise.transfer-draft/v1",
                    "drafted_by": f"assistant:{who}",
                    "text_sha256": pack.text_sha256,
                    **answer,
                }
            )
            for who, answer in zip(makers, (first, second or first), strict=True)
        ]
        return TransferJob(
            capture=capture,
            url=f"{URL}/{name}",
            policy=self.policy,
            document_class=PageKind.CARD_PAGE,
            captured_at=NOW,
            cards=cards,
            issuer="Example Bank",
            first=drafts[0],
            second=drafts[1],
        )

    def table(self, second: dict[str, Any] | None = None, **more: Any) -> TransferJob:
        first = {"rates": RATES, "groups": GROUPS, "minimums": LEAST}
        return self.job("table", PAGE, CARDS, first, second, **more)

    def notice(self) -> TransferJob:
        only = {"example-gold": "Example Gold"}
        return self.job("notice", NOTICE, only, {"rates": CHANGES})

    def add(self, *jobs: TransferJob, sources: tuple[str, ...] = tuple(CARDS)) -> Any:
        return add_transfers(
            jobs,
            rates_path=self.rates,
            data_dir=self.root / "data",
            sources=sources,
            now=lambda: NOW,
        )

    def rows(self) -> dict[tuple[str, str, str | None], tuple[int, int, str | None]]:
        return {
            (e.from_id, e.to_id, e.first_day and e.first_day.isoformat()): (
                e.ratio_from,
                e.ratio_to,
                e.last_day and e.last_day.isoformat(),
            )
            for e in load_bank_transfer_rates(self.rates).transfer_edges
        }


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    return Bench(tmp_path)


def test_agreed_rates_go_in_labelled_as_unchecked(bench: Bench) -> None:
    result = bench.add(bench.table())
    rows = bench.rows()
    assert rows["example-gold", "aeroplan", None] == (1, 2, None)
    assert rows["example-blue", "hilton-honors", None] == (5, 4, None)
    edges = load_bank_transfer_rates(bench.rates).transfer_edges
    edge = next(e for e in edges if e.from_id == "example-gold" and e.to_id == "aeroplan")
    assert edge.min_transfer == 1000
    assert edge.provenance.verified_by == "UNVERIFIED" and edge.provenance.needs_verification
    assert "not checked by a person" in str(edge.provenance.notes).casefold()
    assert any("Moon Miles" in text for text in result.left_out)


def test_a_rate_far_better_than_all_others_is_held_back_as_a_misprint(bench: Bench) -> None:
    result = bench.add(bench.table())
    assert ("example-blue", "marriott-bonvoy", None) not in bench.rows()
    assert ("example-gold", "marriott-bonvoy", None) in bench.rows()
    assert any("far better" in text for text in result.left_out)


def test_a_rate_the_readers_read_differently_stays_out(bench: Bench) -> None:
    wrong = [{**RATES[0], "ratios": {"example-gold": "5:4", "example-blue": "5:4"}}, *RATES[1:]]
    result = bench.add(bench.table({"rates": wrong, "groups": GROUPS, "minimums": LEAST}))
    assert ("example-gold", "aeroplan", None) not in bench.rows()
    assert ("example-blue", "aeroplan", None) in bench.rows()
    assert any("aeroplan" in text and "disagree" in text for text in result.left_out)


def test_an_announced_change_ends_the_old_rate_and_starts_the_new_one(bench: Bench) -> None:
    bench.add(bench.table(), bench.notice())
    rows = bench.rows()
    assert rows["example-gold", "aeroplan", None] == (1, 2, "2026-12-31")
    assert rows["example-gold", "aeroplan", "2027-01-01"] == (2, 1, None)
    assert rows["example-gold", "hilton-honors", "2027-01-01"] == (1, 1, None)
    # Marriott is in neither group, so nobody knows its rate after the change.
    assert rows["example-gold", "marriott-bonvoy", None] == (2, 1, "2026-12-31")
    assert rows["example-blue", "aeroplan", None] == (5, 4, None)


def test_one_reading_adds_a_transfer_rate_and_an_invented_quote_adds_nothing(bench: Bench) -> None:
    before = bench.rates.read_bytes()
    one_only = bench.table(makers=("gemini-4", "gemini-3"))
    added = bench.add(one_only)
    assert "transfer_edges/bank-example-gold-aeroplan" in added.added
    edge = next(
        e
        for e in load_bank_transfer_rates(bench.rates).transfer_edges
        if e.from_id == "example-gold" and e.to_id == "aeroplan"
    )
    assert "one AI reading" in str(edge.provenance.notes)
    assert "not checked by a person" in str(edge.provenance.notes).casefold()
    undo(added.apply_id, data_dir=bench.root / "data", now=lambda: NOW)
    assert bench.rates.read_bytes() == before
    invented = [{**RATES[0], "quote": "Aeroplan 1:2 9:9"}]
    result = bench.add(bench.table({"rates": invented}))
    assert not result.added and bench.rates.read_bytes() == before
    assert any("quote is not in the document" in text for text in result.left_out)


def test_a_ratio_must_be_in_its_own_quote(bench: Bench) -> None:
    moved = [{**RATES[0], "ratios": {"example-gold": "2:1"}}]
    result = bench.add(bench.table({"rates": moved}, makers=("gemini-4", "claude-opus")))
    assert any("2:1 is not in the quote" in text for text in result.left_out)


def test_a_card_the_app_does_not_have_waits(bench: Bench) -> None:
    result = bench.add(bench.table(), sources=("example-gold",))
    assert {key[0] for key in bench.rows()} == {"example-gold"}
    assert any("example-blue" in text and "not in the app" in text for text in result.left_out)


def test_undo_restores_the_file_and_a_second_run_changes_nothing(bench: Bench) -> None:
    before = bench.rates.read_bytes()
    first = bench.add(bench.table())
    after = bench.rates.read_bytes()
    assert not bench.add(bench.table()).added and bench.rates.read_bytes() == after
    undo(first.apply_id, data_dir=bench.root / "data", now=lambda: NOW)
    assert bench.rates.read_bytes() == before
    with pytest.raises(AutoFactsError):
        undo("nothing", data_dir=bench.root / "data", now=lambda: NOW)


def test_the_app_uses_the_rate_in_force_on_the_day(
    bench: Bench, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = PAGE.replace("Example Gold", "Example Atlas")
    names = {"axis-atlas": "Example Atlas"}
    row = {
        "partner": "Flying Blue",
        "ratios": {"axis-atlas": "1:2"},
        "quote": "Flying Blue 1:2 5:4",
    }
    accor = {**row, "partner": "KrisFlyer", "ratios": {"axis-atlas": "2:1"}}
    accor["quote"] = "KrisFlyer 2:1 5:4"
    page = page.replace("Moon Miles</td><td>1:1</td><td>1:1", "KrisFlyer</td><td>2:1</td><td>5:4")
    job = bench.job("atlas", page, names, {"rates": [row, accor]})
    bench.add(job, sources=("axis-atlas",))
    monkeypatch.setattr("core.loyalty.catalog_loader.BANK_RATES_PATH", bench.rates)

    db = tmp_path / "app.db"
    seed_database(SEEDS_DIR, db)
    kb = load_loyalty_overlay_kb(load_seeded_kb(db))
    for day in (date(2026, 12, 30), date(2027, 1, 2)):
        edges = kb_with_current_transfer_rates(kb, day).edges_from(["axis-atlas"])
        found = {(e.to_id, e.ratio_from, e.ratio_to) for e in edges}
        assert ("flying-blue", 1, 2) in found
        # The bank's page replaces the older hand-typed 1:2, before and after its end date.
        assert {f for f in found if f[0] == "krisflyer"} == {("krisflyer", 2, 1)}
        # A partner the bank's own list no longer has is gone, whatever was typed in before.
        assert {f[0] for f in found} == {"flying-blue", "krisflyer"}


def test_a_rate_that_has_not_started_is_not_used(
    bench: Bench, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bench.add(bench.table(), bench.notice())
    monkeypatch.setattr("core.loyalty.catalog_loader.BANK_RATES_PATH", bench.rates)
    db = tmp_path / "app.db"
    seed_database(SEEDS_DIR, db)
    kb = load_loyalty_overlay_kb(load_seeded_kb(db))
    for day, want in ((date(2026, 12, 31), (1, 2)), (date(2027, 1, 1), (2, 1))):
        edges = kb_with_current_transfer_rates(kb, day).edges_from(["example-gold"])
        assert [(e.ratio_from, e.ratio_to) for e in edges if e.to_id == "aeroplan"] == [want]


def test_a_rate_with_one_reader_and_no_second_draft_goes_in(bench: Bench) -> None:
    job = bench.table()
    single = TransferJob(
        capture=job.capture,
        url=job.url,
        policy=job.policy,
        document_class=job.document_class,
        captured_at=job.captured_at,
        cards=job.cards,
        issuer=job.issuer,
        first=job.first,
        second=None,
    )
    result = bench.add(single)
    assert "transfer_edges/bank-example-gold-aeroplan" in result.added


def test_the_shipped_rates_file_loads_and_is_all_unchecked() -> None:
    for edge in load_bank_transfer_rates(BANK_RATES_PATH).transfer_edges:
        assert edge.provenance.verified_by == "UNVERIFIED"


def test_infinia_points_move_to_22_programs_at_the_listed_rates() -> None:
    kb = kb_with_current_transfer_rates(load_seeded_kb(), date(2027, 1, 6))
    edges = {e.to_id: e for e in kb.transfer_edges() if e.from_id == "hdfc-infinia"}
    one_to_one = {
        "krisflyer",
        "flying-blue",
        "finnair-avios",
        "airasia-rewards",
        "vietnam-lotusmiles",
        "spiceclub",
        "ihg-one-rewards",
        "radisson-rewards",
        "wyndham-rewards",
    }
    two_to_one = {
        "maharaja-club",
        "aeroplan",
        "ba-avios",
        "qatar-avios",
        "etihad-guest",
        "cathay-asia-miles",
        "avianca-lifemiles",
        "turkish-miles-and-smiles",
        "united-mileageplus",
        "thai-royal-orchid",
        "accor-all",
        "marriott-bonvoy",
        "club-itc",
    }
    assert {to for to, e in edges.items() if (e.ratio_from, e.ratio_to) == (1, 1)} == one_to_one
    assert {to for to, e in edges.items() if (e.ratio_from, e.ratio_to) == (2, 1)} == two_to_one
    for edge in edges.values():
        mark = edge.provenance
        assert mark.source_url == "https://points.casa/tools/transfers/from-infinia/"
        assert mark.needs_verification and mark.verified_by == "UNVERIFIED"
        assert "third-party" in (mark.notes or "")
