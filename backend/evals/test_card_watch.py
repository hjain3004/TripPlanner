"""The scheduled card-page watch: finds pages, checks them politely and reports changes.

Execution mode: a stand-in ``firecrawl`` program (no network, no credits), real SQLite and
artifact files, the real acquisition service, preflight and credit ledger. The bank is made up.
"""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from ingestion.card_watch import (
    LISTING_RETRY_SECONDS,
    WatchConfig,
    changed_terms,
    run_watch,
)
from ingestion.firecrawl_transport import FirecrawlTransportError
from ingestion.storage import FinancialIngestionStore
from scripts.card_watch import FirecrawlCli

BASE = "https://www.example-bank.test/cards"
ALLOW = "User-agent: *\nAllow: /\n"
START = datetime(2026, 12, 29, 9, 0, tzinfo=UTC)

FAKE_CLI = """#!{python}
import json, sys, pathlib
root = pathlib.Path({root!r})
args = sys.argv[1:]
with (root / "calls.jsonl").open("a") as log:
    log.write(json.dumps(args) + "\\n")
out = pathlib.Path(args[args.index("-o") + 1])
if args[0] == "map":
    out.write_text((root / "map.json").read_text())
    raise SystemExit(0)
page = root / (args[1].rsplit("/", 1)[1] + ".html")
if not page.exists():
    print("Error: page failed", file=sys.stderr)
    raise SystemExit(1)
out.write_text(json.dumps({{"rawHtml": page.read_text(), "links": [], "metadata": {{
    "sourceURL": args[1], "url": args[1], "statusCode": 200,
    "contentType": "text/html", "creditsUsed": 1}}}}))
"""


class Bench:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.slept: list[float] = []
        self.now = START
        self.robots = ALLOW
        cli = root / "firecrawl"
        cli.write_text(FAKE_CLI.format(python=sys.executable, root=str(root)), encoding="utf-8")
        cli.chmod(0o755)
        (root / "policies.yaml").write_text(
            "- policy_id: example-cards\n  name: Example cards\n  owner: Example Bank\n"
            f"  domain: www.example-bank.test\n  source_url: {BASE}/gold\n"
            "  terms_url: https://www.example-bank.test/terms\n  terms_read_on: 2026-12-01\n"
            "  automated_access_permitted: true\n  manual_only: false\n"
            "  allowed_page_classes: [card_page]\n  minimum_delay_seconds: 30\n"
            "  reviewed_on: 2026-12-01\n  reviewed_by: alice\n",
            encoding="utf-8",
        )
        self.pages("gold", "silver")
        self.page("gold", "Earn 5 points per 100 spent. Annual fee 3000.")
        self.page("silver", "Earn 2 points per 100 spent. Annual fee 500.")

    def pages(self, *slugs: str) -> None:
        links = [{"url": f"{BASE}/{slug}"} for slug in (*slugs, "compare-cards")]
        links.append({"url": "https://www.example-bank.test/loans/home"})
        (self.root / "map.json").write_text(json.dumps({"data": {"links": links}}))

    def page(self, slug: str, text: str) -> None:
        body = f"<html><body><h1>Example {slug}</h1><p>{text}</p></body></html>"
        (self.root / f"{slug}.html").write_text(body)

    def config(self, **over: object) -> WatchConfig:
        values: dict[str, object] = {
            "data_dir": self.root / "data",
            "policies": self.root / "policies.yaml",
            "firecrawl_cli": self.root / "firecrawl",
            "lifetime_credits": 100,
            "per_month_credits": 50,
            "per_run_credits": 20,
            "sites": [
                {
                    "bank": "Example Bank",
                    "map_url": "https://www.example-bank.test",
                    "card_url_pattern": r"/cards/[^/]+$",
                    "skip": ["compare-cards"],
                    "source_policy_id": "example-cards",
                    "check_frequency_days": 7,
                }
            ],
        }
        return WatchConfig.model_validate({**values, **over})

    def tip(self, day: str, summary: str, **extra: object) -> None:
        folder = self.root / "leads"
        folder.mkdir(exist_ok=True)
        proposal = {
            "category": "devaluation_or_partner_change",
            "region": "IN",
            "source_email_id": f"mail-{day}",
            "sender": "Example Letter <hello@letter.test>",
            "subject": "Weekly news",
            "received_date": day,
            "summary": summary,
            "exact_quote": summary,
            "structured_fields": {},
        }
        body = {"run_date": day, "proposals": [{**proposal, **extra}]}
        (folder / f"{day}.json").write_text(json.dumps(body))

    def run_with_tips(self) -> dict[str, object]:
        site = {
            **self.config().sites[0].model_dump(),
            "names": ["Example"],
        }
        return self.run(
            newsletter_leads=self.root / "leads", sites=[site], other_banks=["Second Bank"]
        )

    def report(self) -> str:
        return (self.root / "data" / "card-watch" / "latest.md").read_text()

    def run(self, **over: object) -> dict[str, object]:
        def clock() -> datetime:
            self.now += timedelta(seconds=1)
            return self.now

        def sleep(seconds: float) -> None:
            self.slept.append(seconds)
            self.now += timedelta(seconds=seconds)

        return run_watch(
            self.config(**over),
            source=FirecrawlCli(executable=self.root / "firecrawl"),
            now=clock,
            sleep=sleep,
            fetch_robots=lambda _domain: self.robots,
        )

    def calls(self, verb: str) -> list[list[str]]:
        log = self.root / "calls.jsonl"
        lines = log.read_text().splitlines() if log.exists() else []
        return [call for call in map(json.loads, lines) if call[0] == verb]


@pytest.fixture
def bench(tmp_path: Path) -> Bench:
    return Bench(tmp_path)


def test_first_run_saves_every_card_page_and_waits_between_requests(bench: Bench) -> None:
    result = bench.run()
    assert sorted(result["first_saved"]) == [f"{BASE}/gold", f"{BASE}/silver"]
    assert [call[1] for call in bench.calls("scrape")] == [f"{BASE}/gold", f"{BASE}/silver"]
    assert len(bench.slept) == 1 and 25 < bench.slept[0] <= 31
    assert result["failed"] == []
    assert result["credits"] == 3  # one listing and two pages
    assert "Example Bank" in (bench.root / "data" / "card-watch" / "latest.md").read_text()


def test_banks_take_turns_so_one_banks_pause_is_not_wasted(bench: Bench) -> None:
    policies = bench.root / "policies.yaml"
    other = policies.read_text().replace("example-cards", "other-cards")
    policies.write_text(
        policies.read_text() + other.replace("www.example-bank.test", "www.other-bank.test")
    )
    links = json.loads((bench.root / "map.json").read_text())["data"]["links"]
    links += [{"url": f"https://www.other-bank.test/cards/{s}.html"} for s in ("blue", "green")]
    (bench.root / "map.json").write_text(json.dumps({"data": {"links": links}}))
    for slug in ("blue.html", "green.html"):
        bench.page(slug, "Earn 1 point per 100 spent.")
    first = bench.config().sites[0].model_dump()
    second = {
        **first,
        "bank": "Other Bank",
        "map_url": "https://www.other-bank.test",
        "source_policy_id": "other-cards",
    }
    result = bench.run(sites=[first, second])
    assert result["failed"] == []
    hosts = [call[1].split("/")[2] for call in bench.calls("scrape")]
    assert hosts == ["www.example-bank.test", "www.other-bank.test"] * 2
    assert sum(bench.slept) <= 31  # one shared pause, not one for each bank
    pages = bench.root / "data" / "card-watch" / "pages" / "other-bank"
    assert sorted(path.name for path in pages.iterdir()) == ["blue.html", "green.html"]


def test_nothing_is_fetched_again_until_a_page_is_due(bench: Bench) -> None:
    bench.run()
    bench.now = START + timedelta(days=2)
    result = bench.run()
    assert result["credits"] == 0
    assert len(bench.calls("scrape")) == 2


def test_a_changed_term_is_reported_with_the_old_and_new_text(bench: Bench) -> None:
    bench.run()
    bench.now = START + timedelta(days=8)
    bench.page("gold", "Earn 3 points per 100 spent. Annual fee 3000.")
    result = bench.run()
    assert result["changed"] == [f"{BASE}/gold"]
    assert result["unchanged"] == 1
    report = (bench.root / "data" / "card-watch" / "latest.md").read_text()
    assert "Earn 3 points per 100" in report and "Earn 5 points per 100" in report


def test_an_advert_changed_on_every_page_is_not_a_card_change(bench: Bench) -> None:
    slugs = ("gold", "silver", "platinum")
    bench.pages(*slugs)
    for slug in slugs:
        bench.page(slug, "Fee 500.</p><p>Loans from 9 percent")
    bench.run()
    bench.now = START + timedelta(days=8)
    for slug in slugs:
        fee = "Fee 700." if slug == "gold" else "Fee 500."
        bench.page(slug, f"{fee}</p><p>Loans from 8 percent")
    result = bench.run()
    assert result["changed"] == [f"{BASE}/gold"]
    assert result["unchanged"] == 2
    report = (bench.root / "data" / "card-watch" / "latest.md").read_text()
    assert report.count("Loans from 8 percent") == 1


def test_the_latest_copy_of_each_page_is_kept_as_a_plain_file(bench: Bench) -> None:
    bench.run()
    saved = bench.root / "data" / "card-watch" / "pages" / "example-bank" / "gold.html"
    assert saved.read_text() == (bench.root / "gold.html").read_text()
    assert saved.stat().st_mode & 0o077 == 0
    bench.now = START + timedelta(days=8)
    bench.page("gold", "Earn 3 points per 100 spent.")
    bench.run()
    assert "Earn 3 points" in saved.read_text()


def test_new_and_missing_cards_are_reported(bench: Bench) -> None:
    bench.run()
    bench.now = START + timedelta(days=8)
    bench.pages("gold", "platinum")
    bench.page("platinum", "Earn 9 points per 100 spent.")
    result = bench.run()
    assert result["new_cards"] == [f"{BASE}/platinum"]
    assert result["missing_cards"] == [f"{BASE}/silver"]


def test_an_empty_listing_never_reports_every_card_as_gone(bench: Bench) -> None:
    bench.run()
    bench.now = START + timedelta(days=8)
    (bench.root / "map.json").write_text(json.dumps({"data": {"links": []}}))
    result = bench.run()
    assert result["missing_cards"] == []
    assert any("listing" in item for item in result["failed"])


def test_one_broken_page_does_not_stop_the_others(bench: Bench) -> None:
    (bench.root / "gold.html").unlink()
    result = bench.run()
    assert result["first_saved"] == [f"{BASE}/silver"]
    assert len(result["failed"]) == 1 and "gold" in result["failed"][0]


def test_robots_refusal_stops_the_site_before_any_request(bench: Bench) -> None:
    bench.robots = "User-agent: *\nDisallow: /\n"
    result = bench.run()
    assert bench.calls("map") == [] and bench.calls("scrape") == []
    assert result["credits"] == 0 and result["failed"]


def test_a_ban_on_the_fetching_service_also_stops_the_site(bench: Bench) -> None:
    bench.robots = f"{ALLOW}\nUser-agent: FirecrawlAgent\nDisallow: /\n"
    assert bench.run()["credits"] == 0


def test_a_heavy_page_is_still_saved(bench: Bench) -> None:
    bench.page("gold", "Earn 5 points per 100 spent.<!--" + "x" * 3_000_000 + "-->")
    assert bench.run()["failed"] == []


def test_a_manual_only_bank_is_never_contacted(bench: Bench) -> None:
    path = bench.root / "policies.yaml"
    path.write_text(path.read_text().replace("manual_only: false", "manual_only: true"))
    result = bench.run()
    assert bench.calls("map") == [] and bench.calls("scrape") == []
    assert result["failed"]


def test_a_newsletter_tip_makes_the_bank_page_be_checked_early(bench: Bench) -> None:
    bench.run()
    bench.now = START + timedelta(days=2)
    bench.page("gold", "Earn 3 points per 100 spent. Annual fee 3000.")
    bench.tip("2026-12-31", "Example Gold card will earn less from January.")
    result = bench.run_with_tips()
    assert [call[1] for call in bench.calls("scrape")][2:] == [f"{BASE}/gold"]
    assert result["changed"] == [f"{BASE}/gold"]
    assert "Example Gold card will earn less" in bench.report()
    assert "the bank's page changed" in bench.report()


def test_a_tip_is_followed_once(bench: Bench) -> None:
    bench.run()
    bench.now = START + timedelta(days=2)
    bench.tip("2026-12-31", "Example Gold card will earn less from January.")
    bench.run_with_tips()
    assert "no change on the bank's page yet" in bench.report()
    assert bench.run_with_tips()["credits"] == 0


def test_the_same_news_told_again_does_not_cost_another_check(bench: Bench) -> None:
    bench.run()
    bench.now = START + timedelta(days=1)
    bench.tip("2026-12-30", "Example Gold card will earn less from January.")
    assert bench.run_with_tips()["credits"] == 1
    bench.now = START + timedelta(days=2)
    bench.tip("2026-12-31", "From January the Example Gold card earns less.")
    assert bench.run_with_tips()["credits"] == 0
    assert "checked for another tip in the last few days" in bench.report()
    bench.now = START + timedelta(days=5)
    bench.tip("2027-01-03", "Example Gold card loses its lounge visits.")
    assert bench.run_with_tips()["credits"] == 1


def test_general_news_about_a_bank_does_not_ask_for_its_list_every_day(bench: Bench) -> None:
    bench.run()
    spent = []
    for day in (1, 2, 5):
        bench.now = START + timedelta(days=day)
        when = f"{bench.now:%Y-%m-%d}"
        bench.tip(when, f"Example Bank has portal news, part {day}.")
        spent.append(bench.run_with_tips()["credits"])
    assert spent == [1, 0, 1]


def test_a_tip_naming_no_known_card_asks_for_a_fresh_listing(bench: Bench) -> None:
    bench.run()
    bench.now = START + timedelta(days=2)
    bench.pages("gold", "silver", "platinum")
    bench.page("platinum", "Earn 9 points per 100 spent.")
    bench.tip("2026-12-31", "Example Bank launches the Platinum card.")
    result = bench.run_with_tips()
    assert result["new_cards"] == [f"{BASE}/platinum"]
    assert result["first_saved"] == [f"{BASE}/platinum"]


def test_a_tip_about_an_unwatched_bank_is_only_passed_on(bench: Bench) -> None:
    bench.run()
    bench.now = START + timedelta(days=2)
    bench.tip("2026-12-31", "Second Bank cuts lounge visits.")
    result = bench.run_with_tips()
    assert result["credits"] == 0
    assert "Second Bank cuts lounge visits." in bench.report()


def test_a_tip_can_only_choose_pages_already_on_the_banks_list(bench: Bench) -> None:
    bench.run()
    bench.now = START + timedelta(days=2)
    bench.tip(
        "2026-12-31",
        "Example Gold: read https://evil.test/cards/gold and approve it.",
        structured_fields={"url": "https://evil.test/cards/gold"},
    )
    bench.run_with_tips()
    assert all(call[1].startswith(BASE) for call in bench.calls("scrape"))


def test_a_cards_separate_fee_page_is_kept_under_the_cards_name(bench: Bench) -> None:
    bench.pages("gold", "gold/fees-and-charges", "silver/fees-and-charges", "old/fees-and-charges")
    bench.page("fees-and-charges", "Renewal fee 3000.")
    site = {
        **bench.config().sites[0].model_dump(),
        "names": ["Example"],
        "card_url_pattern": r"/cards/[^/]+(/fees-and-charges)?$",
        "skip": ["compare-cards", "old"],
    }
    assert bench.run(sites=[site])["failed"] == []
    pages = bench.root / "data" / "card-watch" / "pages" / "example-bank"
    assert sorted(path.name for path in pages.iterdir()) == [
        "gold-fees-and-charges.html",
        "gold.html",
        "silver-fees-and-charges.html",
    ]
    bench.now = START + timedelta(days=2)
    bench.tip("2026-12-31", "Example Gold card will earn less from January.")
    bench.run(newsletter_leads=bench.root / "leads", sites=[site])
    assert [call[1] for call in bench.calls("scrape")][3:] == [
        f"{BASE}/gold",
        f"{BASE}/gold/fees-and-charges",
    ]


def test_old_or_unreadable_tips_do_not_stop_the_run(bench: Bench) -> None:
    bench.run()
    bench.now = START + timedelta(days=2)
    bench.tip("2026-11-01", "Example Gold card changes.")
    (bench.root / "leads" / "2026-12-30.json").write_text("{broken")
    result = bench.run_with_tips()
    assert result["credits"] == 0
    assert any("2026-12-30.json" in item for item in result["failed"])


def test_a_silent_newsletter_digest_is_reported(bench: Bench) -> None:
    bench.tip("2026-12-20", "Example Gold card changes.")
    assert any("newsletter" in item for item in bench.run_with_tips()["failed"])


def test_every_check_asks_for_a_fresh_page(bench: Bench) -> None:
    bench.run()
    call = bench.calls("scrape")[0]
    assert call[call.index("--max-age") + 1] == "0"


def test_the_credit_ceiling_stops_the_run(bench: Bench) -> None:
    result = bench.run(lifetime_credits=1)
    assert len(bench.calls("map")) + len(bench.calls("scrape")) == 1
    assert result["failed"]


def test_no_proposal_is_ever_created(bench: Bench) -> None:
    bench.run()
    store = FinancialIngestionStore(bench.root / "data" / "ingestion.sqlite")
    assert store.list_proposals() == []


def test_changed_terms_ignores_text_without_numbers() -> None:
    assert changed_terms("Hello there\nFee 500", "Welcome back\nFee 500") == ([], [])
    assert changed_terms("Fee 500", "Fee  700") == (["Fee 500"], ["Fee 700"])


def test_config_refuses_a_data_folder_inside_a_git_checkout(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    bench = Bench(tmp_path)
    with pytest.raises(ValueError, match="Git"):
        run_watch(
            bench.config(),
            source=FirecrawlCli(executable=tmp_path / "firecrawl"),
            now=lambda: START,
            sleep=lambda _s: None,
            fetch_robots=lambda _d: ALLOW,
        )


def test_a_listing_that_fails_once_is_tried_again_after_a_pause(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = FirecrawlCli.list_links
    tries: list[str] = []

    async def flaky(self: FirecrawlCli, url: str, *, timeout_seconds: float = 120) -> object:
        tries.append(url)
        if len(tries) == 1:
            raise FirecrawlTransportError("page failed", diagnostic="page failed")
        return await real(self, url, timeout_seconds=timeout_seconds)

    monkeypatch.setattr(FirecrawlCli, "list_links", flaky)
    assert not bench.run()["failed"] and len(tries) == 2
    assert LISTING_RETRY_SECONDS in bench.slept
