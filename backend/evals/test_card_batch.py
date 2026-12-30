"""Preparing many cards for two AI readers, and collecting the banks' terms PDFs.

Execution mode: real files, real text extraction and the real fact checks; downloads come from a
stand-in function. No network and no model. "Example Bank" and its pages are made up.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from ingestion.card_batch import (
    Entry,
    Page,
    Prepared,
    card_id_for,
    check_answers,
    next_files,
    prepare,
    prepare_shared,
    ready_jobs,
    ready_transfers,
)
from ingestion.card_documents import Document, Download, choose, collect
from ingestion.contracts import PageKind, SourcePolicyRecord

NOW = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)
SITE = "https://www.example-bank.test"
MENU = "<li>Open an account</li><li>Find a branch</li><li>Ways to bank</li>"
POLICY = SourcePolicyRecord.model_validate(
    {
        "policy_id": "example-cards",
        "name": "Example",
        "owner": "Example Bank",
        "domain": "www.example-bank.test",
        "source_url": SITE,
        "terms_url": f"{SITE}/terms",
        "terms_read_on": "2026-12-01",
        "automated_access_permitted": True,
        "manual_only": False,
        "allowed_page_classes": ["card_page"],
        "minimum_delay_seconds": 30,
        "reviewed_on": "2026-12-01",
        "reviewed_by": "alice",
    }
)
POLICIES = {POLICY.policy_id: POLICY}


def _page(root: Path, slug: str, *lines: str) -> Page:
    body = "".join(f"<p>{line}</p>" for line in lines)
    path = root / "pages" / f"{slug}.html"
    path.parent.mkdir(exist_ok=True)
    path.write_text(f"<html><body><ul>{MENU}</ul>{body}</body></html>", encoding="utf-8")
    return Page(slug, f"{SITE}/cards/{slug}", path)


def _prepare(root: Path, pages: list[Page], in_app: tuple[str, ...] = ()) -> Prepared:
    return prepare(
        "example-bank",
        pages,
        home=root / "home",
        issuer="Example Bank",
        page_policy=POLICY.policy_id,
        policies=POLICIES,
        documents={},
        documents_home=root / "home" / "documents",
        document_policy={},
        known={},
        in_app=in_app,
    )


RATE = "Earn 2 points for every INR 100 spent."


@pytest.fixture
def pages(tmp_path: Path) -> list[Page]:
    return [
        _page(tmp_path, f"{name}-credit-card", f"Example {name.title()} Credit Card", RATE)
        for name in ("gold", "silver", "ruby", "pearl", "jade")
    ]


def test_each_personal_card_gets_one_short_file_without_the_menus(
    tmp_path: Path, pages: list[Page]
) -> None:
    done = _prepare(tmp_path, pages, in_app=("example-ruby",))
    assert [entry.doc_id for entry in done.entries] == [
        "example-gold",
        "example-silver",
        "example-pearl",
        "example-jade",
    ]
    text = (tmp_path / "home" / "read" / "example-gold.txt").read_text("utf-8")
    assert RATE in text and "Find a branch" not in text
    assert done.entries[0].cards == {"example-gold": "Gold"}


def test_pages_that_are_not_a_card_with_a_rate_are_skipped_with_a_reason(tmp_path: Path) -> None:
    done = _prepare(
        tmp_path,
        [
            _page(tmp_path, "business-gold-credit-card", "Business Gold", RATE),
            _page(tmp_path, "plain-credit-card", "Example Plain", "A card for every day."),
            _page(tmp_path, "opal-credit-card", "Example Topaz", RATE),
        ],
    )
    assert done.entries == []
    assert ["not a personal" in done.skipped[0], "does not print" in done.skipped[1]] == [True] * 2
    assert "no earning rate" in done.skipped[2]


def test_the_readers_copy_stays_the_same_when_the_page_is_fetched_again(
    tmp_path: Path, pages: list[Page]
) -> None:
    done = _prepare(tmp_path, pages)
    fresh = pages[0].path.with_suffix(".new")
    fresh.write_text("changed", encoding="utf-8")
    fresh.replace(pages[0].path)  # how the watcher saves a page
    assert RATE in (tmp_path / "home" / done.entries[0].capture).read_text("utf-8")


def test_card_ids_drop_the_banks_and_filler_words() -> None:
    assert card_id_for("axis-bank", "my-zone-credit-card", {}) == "axis-my-zone"
    assert card_id_for("axis-bank", "x", {"x": "axis-ace"}) == "axis-ace"


def _entry(root: Path, body: str) -> Entry:
    capture = root / "home" / "shared.html"
    capture.parent.mkdir(exist_ok=True)
    capture.write_text(f"<html><body>{body}</body></html>", encoding="utf-8")
    return Entry(
        doc_id="example-all",
        capture="shared.html",
        url=f"{SITE}/fees",
        policy_id=POLICY.policy_id,
        document_class=PageKind.CARD_PAGE,
        captured_at=NOW,
        issuer="Example Bank",
        cards={"example-all": "Example Bank"},
    )


def test_a_shared_schedule_lists_the_cards_it_names(tmp_path: Path, pages: list[Page]) -> None:
    cards = _prepare(tmp_path, pages).entries
    body = "<p>Example Bank</p><p>Foreign currency mark-up 3.5%, and 1% on Gold cards.</p>"
    entry = prepare_shared(_entry(tmp_path, body), cards, home=tmp_path / "home", policies=POLICIES)
    assert entry.cards == {"example-all": "Example Bank", "example-gold": "Gold"}
    assert "3.5%" in (tmp_path / "home" / "read" / "example-all.txt").read_text("utf-8")


def _answer(root: Path, doc_id: str, reader: str, maker: str) -> None:
    text = (root / "home" / "read" / f"{doc_id}.txt").read_text("utf-8")
    sha = text.split("text_sha256: ")[1].split()[0]
    drafts = root / "home" / "drafts"
    drafts.mkdir(exist_ok=True)
    answer: dict[str, Any] = {
        "schema": "tripwise.card-draft/v1",
        "drafted_by": f"assistant:{reader}",
        "text_sha256": sha,
        "records": [
            {
                "table": "cards",
                "id": doc_id,
                "field_path": "base_earn.points",
                "raw_value": "2",
                "quote": RATE,
            }
        ],
        "inserts": [],
    }
    (drafts / f"{doc_id}.{maker}.json").write_text(json.dumps(answer), encoding="utf-8")


def test_a_card_read_by_one_maker_goes_on_to_the_checks(tmp_path: Path, pages: list[Page]) -> None:
    gold, *rest = _prepare(tmp_path, pages).entries
    entries = [gold.model_copy(update={"shown_as": {"example-gold": "Visa Gold"}}), *rest]
    _answer(tmp_path, "example-gold", "gemini-4", "gemini")
    _answer(tmp_path, "example-gold", "gpt-6-codex", "codex")
    _answer(tmp_path, "example-silver", "gemini-4", "gemini")
    _answer(tmp_path, "example-silver", "gemini-4-pro", "gemini2")
    (tmp_path / "home" / "drafts" / "example-pearl.gemini.json").write_text("{oops")
    jobs, notes = ready_jobs(entries, home=tmp_path / "home", policies=POLICIES)
    assert [(list(job.cards), job.second is None) for job in jobs] == [
        (["example-gold"], False),
        (["example-silver"], True),
    ]
    assert jobs[0].issuer == "Example Bank"
    assert jobs[0].shown_as == {"example-gold": "Visa Gold"}
    assert len(notes) == 1 and notes[0].startswith("example-pearl.gemini.json")


# --- the banks' terms PDFs -----------------------------------------------------------------


class Web:
    """A stand-in site that remembers what was asked for."""

    def __init__(self, **answers: Download) -> None:
        self.answers = answers
        self.asked: list[str] = []

    def __call__(self, url: str, limit: int) -> Download:
        self.asked.append(url)
        name = url.rsplit("/", 1)[1].removesuffix(".pdf").removesuffix(".txt")
        return self.answers.get(name, Download(404, url, b""))


def _pdf(name: str) -> str:
    return f"{SITE}/{name}.pdf"


def _get(root: Path, web: Web, *names: str, now: datetime = NOW, slept: Any = None) -> Any:
    return collect(
        {"example-bank": [Document(_pdf(name), ("gold",)) for name in names]},
        home=root / "documents",
        fetch=web,
        now=lambda: now,
        sleep=(slept if slept is not None else []).append,
    )


ROBOTS = Download(200, f"{SITE}/robots.txt", b"User-agent: *\nAllow: /\n")


def _file(name: str, body: bytes = b"%PDF-1.7 made up") -> Download:
    return Download(200, _pdf(name), body)


def test_terms_pdfs_are_saved_slowly_and_not_fetched_again_within_a_month(tmp_path: Path) -> None:
    slept: list[float] = []
    web = Web(robots=ROBOTS, a=_file("a"), b=_file("b"))
    assert len(_get(tmp_path, web, "a", "b", slept=slept).saved) == 2
    assert slept and min(slept) >= 30
    asked = len(web.asked)
    _get(tmp_path, web, "a", "b", now=NOW + timedelta(days=5))
    assert len(web.asked) == asked


@pytest.mark.parametrize("status", [401, 403, 429])
def test_a_site_that_refuses_is_left_alone(tmp_path: Path, status: int) -> None:
    web = Web(robots=ROBOTS, a=Download(status, _pdf("a"), b""), b=_file("b"))
    done = _get(tmp_path, web, "a", "b")
    assert done.saved == [] and done.failed
    assert _pdf("b") not in web.asked


def test_robots_rules_are_followed(tmp_path: Path) -> None:
    closed = Download(200, f"{SITE}/robots.txt", b"User-agent: *\nDisallow: /\n")
    web = Web(robots=closed, a=_file("a"))
    assert _get(tmp_path, web, "a").saved == [] and _pdf("a") not in web.asked


def test_a_page_that_only_claims_to_be_a_pdf_is_not_saved(tmp_path: Path) -> None:
    web = Web(robots=ROBOTS, a=_file("a", b"<html>please sign in</html>"))
    assert _get(tmp_path, web, "a").saved == []


def test_the_cards_reward_terms_are_chosen_over_unrelated_pdfs() -> None:
    page = (
        f'<a href="{SITE}/gold-reward-points-terms.pdf">Reward terms</a>'
        f'<a href="{SITE}/lounge-list.pdf">Lounge list</a>'
    )
    chosen = choose({"gold": (f"{SITE}/cards/gold", page)})
    assert [document.url for document in chosen] == [f"{SITE}/gold-reward-points-terms.pdf"]


def test_a_robots_file_that_is_really_an_error_page_counts_as_a_refusal(tmp_path: Path) -> None:
    page = Download(200, f"{SITE}/robots.txt", b"<html><title>Request Rejected</title></html>")
    web = Web(robots=page, a=_file("a"))
    done = _get(tmp_path, web, "a")
    assert done.saved == [] and _pdf("a") not in web.asked
    assert "robots.txt could not be read" in done.failed[0]


def test_a_shared_schedule_names_a_card_printed_with_a_trademark_or_in_short(
    tmp_path: Path,
) -> None:
    cards = _prepare(
        tmp_path,
        [
            _page(tmp_path, "nova-credit-card", "Example Nova Card", RATE),
            _page(tmp_path, "insignia-preferred-credit-card", "Insignia Preferred Card", RATE),
            _page(tmp_path, "platinum-edge-credit-card", "Platinum Edge Card", RATE),
        ],
    ).entries
    body = "<p>Example Bank</p><p>Foreign currency mark-up 3.5%, 2% on NovaTM and Insignia.</p>"
    body += "<p>Platinum cards have a lounge.</p>"
    entry = prepare_shared(_entry(tmp_path, body), cards, home=tmp_path / "home", policies=POLICIES)
    assert set(entry.cards) == {"example-all", "example-nova", "example-insignia-preferred"}


def test_a_reader_is_given_the_other_readers_cards_first(tmp_path: Path, pages: list[Page]) -> None:
    entries = _prepare(tmp_path, pages).entries
    home = tmp_path / "home"
    _answer(tmp_path, "example-silver", "gemini-4", "gemini")
    first = next_files(entries, home=home, maker="codex", count=1)
    assert [path.stem for path in first] == ["example-silver"]
    left = next_files(entries, home=home, maker="gemini", count=9)
    assert "example-silver" not in [path.stem for path in left] and len(left) == 4


def test_a_page_already_read_is_not_swapped_for_a_newer_one(
    tmp_path: Path, pages: list[Page]
) -> None:
    _prepare(tmp_path, pages)
    _answer(tmp_path, "example-gold", "gemini-4", "gemini")
    pages[0].path.unlink()  # the watcher swaps a page for a new file; it never edits one
    _page(tmp_path, "gold-credit-card", "Example Gold Credit Card", RATE.replace("2", "9"))
    entries = _prepare(tmp_path, pages).entries
    checked = check_answers(entries, home=tmp_path / "home", policies=POLICIES, maker="gemini")
    assert checked == {"example-gold": []}


def test_a_wrong_quote_is_reported_to_the_reader(tmp_path: Path, pages: list[Page]) -> None:
    entries = _prepare(tmp_path, pages).entries
    _answer(tmp_path, "example-gold", "gemini-4", "gemini")
    path = tmp_path / "home" / "drafts" / "example-gold.gemini.json"
    path.write_text(path.read_text("utf-8").replace("Earn 2 points", "Earn 22 points"), "utf-8")
    checked = check_answers(entries, home=tmp_path / "home", policies=POLICIES, maker="gemini")
    assert checked["example-gold"]


def test_a_value_the_app_cannot_read_is_reported_while_the_reader_can_still_fix_it(
    tmp_path: Path, pages: list[Page]
) -> None:
    entries = _prepare(tmp_path, pages).entries
    _answer(tmp_path, "example-gold", "gemini-4", "gemini")
    path = tmp_path / "home" / "drafts" / "example-gold.gemini.json"
    path.write_text(path.read_text("utf-8").replace('"2"', '"2 points per"'), "utf-8")
    checked = check_answers(entries, home=tmp_path / "home", policies=POLICIES, maker="gemini")
    assert checked["example-gold"] == [
        "cards/example-gold: base_earn.points: unsupported numeric notation: '2 points per'"
    ]


TRANSFERS = """<h1>Example Gold: points transfer</h1><table><tr><th>Partner</th><th>Rate</th></tr>
<tr><td>Flying Blue</td><td>2:1</td></tr></table>"""


def _transfer_entry(root: Path) -> Entry:
    source = _entry(root, TRANSFERS)
    named = {"example-gold": "Example Gold"}
    return source.model_copy(
        update={"doc_id": "example-transfers", "about": "transfers", "cards": named}
    )


def test_a_transfer_page_is_read_and_paired_in_its_own_form(tmp_path: Path) -> None:
    entry = _transfer_entry(tmp_path)
    tmp_path /= "home"
    entry = prepare_shared(entry, [], home=tmp_path, policies=POLICIES)
    shown = (tmp_path / "read" / "example-transfers.txt").read_text("utf-8")
    assert "Flying Blue 2:1" in shown and "tripwise.transfer-draft/v1" in shown
    sha = re.search(r"text_sha256: (\w+)", shown)
    assert sha is not None
    line = {"partner": "Flying Blue", "ratios": {"example-gold": "2:1"}, "quote": "Flying Blue 2:1"}
    (tmp_path / "drafts").mkdir(exist_ok=True)
    for maker, rate in (("gemini", line), ("codex", line), ("bad", {**line, "quote": "9:1"})):
        answer = {
            "schema": "tripwise.transfer-draft/v1",
            "drafted_by": f"assistant:{maker}-1",
            "text_sha256": sha[1],
            "rates": [rate],
        }
        path = tmp_path / "drafts" / f"example-transfers.{maker}.json"
        path.write_text(json.dumps(answer), "utf-8")
    good = check_answers([entry], home=tmp_path, policies=POLICIES, maker="gemini")
    bad = check_answers([entry], home=tmp_path, policies=POLICIES, maker="bad")
    assert good == {"example-transfers": []} and bad["example-transfers"]
    (tmp_path / "drafts" / "example-transfers.bad.json").unlink()
    assert ready_jobs([entry], home=tmp_path, policies=POLICIES) == ([], [])
    jobs, notes = ready_transfers([entry], home=tmp_path, policies=POLICIES)
    assert [job.cards for job in jobs] == [{"example-gold": "Example Gold"}] and not notes
