"""Keep saved copies of banks' card pages current and say what changed.

Started by ``scripts/card_watch.py``, which supplies the connection to Firecrawl. One run lists
each bank's card pages, saves every page that is new or due, compares it with the last copy and
writes ``card-watch/latest.md``. It is safe to start from a scheduler: one run at a time, a hard
credit ceiling, the bank's required pause between requests.

It never contacts a bank whose source record says manual-only or whose robots.txt says no, never
creates a proposal and never changes a card fact. Drafting and approval stay separate steps.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

import yaml
from pydantic import BaseModel, ConfigDict, Field

from ingestion.acquisition import DurableAcquisitionService
from ingestion.acquisition_control import AcquisitionControlLimits, DurableAcquisitionControl
from ingestion.artifacts import ContentAddressedStore, write_private_file
from ingestion.card_watch_tips import Tip, card_of, pages_named, read_tips
from ingestion.config_loaders import load_source_policies, load_watchlist
from ingestion.contracts import PageKind, SourcePolicyRecord, WatchTarget
from ingestion.countries import Country
from ingestion.firecrawl_transport import (
    HTML_SCRAPE_CREDITS,
    FirecrawlTransport,
    FirecrawlTransportError,
)
from ingestion.preflight import RobotsRules
from ingestion.reading_pack import private_output
from ingestion.storage import FinancialIngestionStore

LISTING_CREDITS = 1
LISTING_RETRY_SECONDS = 60
FETCHING_SERVICE = "FirecrawlAgent"  # the name Firecrawl asks sites to use for it
MAX_PAGE_BYTES = 8_000_000
MAX_TIPPED_PAGES = 10  # one chatty newsletter must not use up the credits
TIP_REST_DAYS = 3  # the digest rereads recent posts, so the same news comes back for days
SHARED_LINE_PAGES = 3  # a line that changed on this many pages is a menu or an advert
SEEDS_DIR = Path(__file__).resolve().parents[1] / "core" / "seeds"


class PageSource(FirecrawlTransport, Protocol):
    """What the watch needs from the outside: fetch one page, and list a site's addresses."""

    async def list_links(self, url: str) -> tuple[str, ...]: ...


class WatchSite(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    bank: str = Field(min_length=1)
    map_url: str
    card_url_pattern: str
    source_policy_id: str
    country: Country = "IN"
    names: tuple[str, ...] = ()  # how newsletters write the bank's name
    skip: tuple[str, ...] = ()  # last part of an address that is not a card
    card_ids: dict[str, str] = Field(default_factory=dict)  # last part -> id already in the app
    check_frequency_days: int = Field(default=7, ge=1)
    list_every_days: int = Field(default=7, ge=1)


class WatchConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    data_dir: Path
    policies: Path
    firecrawl_cli: Path
    lifetime_credits: int = Field(ge=1)
    per_month_credits: int = Field(ge=1)
    per_run_credits: int = Field(ge=1)
    sites: tuple[WatchSite, ...] = Field(min_length=1)
    newsletter_leads: Path | None = None  # the mailbox digest's folder
    other_banks: tuple[str, ...] = ()  # not watched; tips about them are passed on


@dataclass
class _Run:
    first_saved: list[str] = field(default_factory=list)
    changed: list[tuple[str, list[str], list[str]]] = field(default_factory=list)
    shared: list[str] = field(default_factory=list)
    new_cards: list[str] = field(default_factory=list)
    missing_cards: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    tips: list[tuple[Tip, str]] = field(default_factory=list)
    unchanged: int = 0
    credits: int = 0
    banks: list[tuple[str, int]] = field(default_factory=list)


def changed_terms(before: str, after: str) -> tuple[list[str], list[str]]:
    """Lines with a number that disappeared and appeared; wording-only edits are ignored."""

    def terms(text: str) -> list[str]:
        lines = (re.sub(r"\s+", " ", line).strip() for line in text.splitlines())
        return [line for line in lines if re.search(r"\d", line)]

    old, new = terms(before), terms(after)
    gone, added = Counter(old) - Counter(new), Counter(new) - Counter(old)
    return list(dict.fromkeys(line for line in old if gone[line])), list(
        dict.fromkeys(line for line in new if added[line])
    )


def _slug(url: str) -> str:
    card, last = card_of(url), url.rstrip("/").rsplit("/", 1)[-1].removesuffix(".html")
    return card if card == last else f"{card}-{last}"


def bank_folder(bank: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", bank.lower()).strip("-")


def saved_pages(config: WatchConfig) -> dict[str, dict[str, tuple[str, str]]]:
    """Every saved card page as ``{bank folder: {file name: (address, HTML)}}``."""
    home, found = config.data_dir / "card-watch", {}
    state = home / "state.json"
    sites = json.loads(state.read_text("utf-8"))["sites"] if state.exists() else {}
    for site in config.sites:
        folder = bank_folder(site.bank)
        pages = {}
        for url in sites.get(site.bank, {}).get("cards", []):
            path = home / "pages" / folder / f"{_slug(url)}.html"
            if path.exists():
                pages[path.stem] = (url, path.read_text("utf-8", errors="replace"))
        found[folder] = pages
    return found


@dataclass
class _Queue:
    """One bank's pages for this run, and the moment its next page may be asked for."""

    site: WatchSite
    policy: SourcePolicyRecord
    service: DurableAcquisitionService
    targets: dict[str, WatchTarget]
    waiting: list[str]
    tips: dict[Tip, list[str]]
    next_at: datetime


class _Watch:
    def __init__(
        self,
        config: WatchConfig,
        *,
        source: PageSource,
        now: Callable[[], datetime],
        sleep: Callable[[float], None],
        fetch_robots: Callable[[str], str],
    ) -> None:
        self.config, self.now, self.sleep, self.fetch_robots = config, now, sleep, fetch_robots
        self.home = config.data_dir / "card-watch"
        self.home.mkdir(parents=True, exist_ok=True)
        self.state_file = self.home / "state.json"
        self.state: dict[str, Any] = (
            json.loads(self.state_file.read_text(encoding="utf-8"))
            if self.state_file.exists()
            else {"listing_credits": 0, "sites": {}}
        )
        self.store = FinancialIngestionStore(
            config.data_dir / "ingestion.sqlite", now=now, id_factory=lambda: uuid.uuid4().hex
        )
        self.artifacts = ContentAddressedStore(config.data_dir / "artifacts")
        self.control = DurableAcquisitionControl(
            self.store,
            limits=AcquisitionControlLimits(
                per_request_credits=HTML_SCRAPE_CREDITS,
                per_run_credits=config.per_run_credits,
                per_month_credits=config.per_month_credits,
                pricing_version="firecrawl-v2-scrape-2026-11",
                extraction_intent="raw_html",
                lifetime_credits=config.lifetime_credits,
                lifetime_opening_used=0,
            ),
        )
        self.transport = source
        self.stamp = now().strftime("%Y%m%dT%H%M%S")
        self.run = _Run()
        self.tips: list[Tip] = []
        if config.newsletter_leads is not None:
            found, problems = read_tips(config.newsletter_leads, today=now().date())
            followed = self.state.setdefault("tips_followed", [])
            self.tips = [tip for tip in found if tip.tip_id not in followed]
            self.run.failed += problems

    def _affordable(self) -> bool:
        status = self.control.lifetime_status() or {}
        used = int(str(status.get("used", 0))) + int(self.state["listing_credits"])
        return used < self.config.lifetime_credits and self.run.credits < (
            self.config.per_run_credits
        )

    def _save_state(self) -> None:
        self.state_file.write_text(json.dumps(self.state, indent=2, sort_keys=True))

    def _resting(self, key: str) -> bool:
        """Whether a tip already had this page or list fetched in the last few days."""
        last = self.state.setdefault("tip_checks", {}).get(key)
        return last is not None and self.now() - datetime.fromisoformat(last) < timedelta(
            days=TIP_REST_DAYS
        )

    def _list_cards(
        self, site: WatchSite, policy: SourcePolicyRecord, tips: Sequence[Tip]
    ) -> list[str]:
        """The bank's card pages, asked for again only when the last listing is old."""
        record = self.state["sites"].setdefault(site.bank, {"listed_at": None, "cards": []})
        known: list[str] = record["cards"]
        listed_at = record["listed_at"]
        unknown_card = not self._resting(site.bank) and any(
            not pages_named(tip, known, bank_names=site.names) for tip in tips
        )
        if (
            listed_at is not None
            and not unknown_card
            and self.now() - datetime.fromisoformat(listed_at)
            < timedelta(days=site.list_every_days)
        ):
            return known
        if not self._affordable():
            self.run.failed.append(f"{site.bank}: listing skipped, credit limit reached")
            return known
        self.state["listing_credits"] += LISTING_CREDITS
        self.run.credits += LISTING_CREDITS
        self._save_state()
        try:
            links = asyncio.run(self.transport.list_links(site.map_url))
        except FirecrawlTransportError:
            self.sleep(LISTING_RETRY_SECONDS)  # usually a passing fault; try once more
            try:
                links = asyncio.run(self.transport.list_links(site.map_url))
            except FirecrawlTransportError as error:
                self.run.failed.append(f"{site.bank}: listing failed ({error})")
                return known
        wanted = re.compile(site.card_url_pattern)
        cards = sorted(
            {
                url
                for url in (link.split("?")[0].split("#")[0].rstrip("/") for link in links)
                if url.startswith(f"https://{policy.domain}/")
                and wanted.search(url)
                and card_of(url) not in site.skip
            }
        )
        if not cards:
            self.run.failed.append(f"{site.bank}: listing returned no card pages; kept the old one")
            return known
        if listed_at is not None:
            self.run.new_cards += [url for url in cards if url not in known]
            self.run.missing_cards += [url for url in known if url not in cards]
        record.update(listed_at=self.now().isoformat(), cards=cards)
        if unknown_card:
            self.state["tip_checks"][site.bank] = self.now().isoformat()
        self._save_state()
        return cards

    def _targets(
        self, site: WatchSite, policy: SourcePolicyRecord, cards: Sequence[str]
    ) -> list[WatchTarget]:
        bank = bank_folder(site.bank)
        entries = [
            {
                "target_id": f"card-watch-{bank}-{_slug(url)}",
                "url": url,
                "kind": PageKind.CARD_PAGE.value,
                "target": [site.card_ids.get(card_of(url), card_of(url))],
                "source_policy_id": policy.policy_id,
                "check_frequency_days": site.check_frequency_days,
                "backend": "firecrawl",
                "manual_only": False,
            }
            for url in cards
        ]
        path = self.home / f"watchlist-{bank}.yaml"
        path.write_text(yaml.safe_dump(entries, sort_keys=False), encoding="utf-8")
        targets = load_watchlist(path, policies={policy.policy_id: policy}, allow_firecrawl=True)
        for target in targets:
            self.store.put_watch_target(target)
        return list(targets)

    def _keep_files(self, site: WatchSite, targets: Sequence[WatchTarget]) -> None:
        """The latest copy of each page as ``pages/<bank>/<card>.html``, ready for drafting."""
        folder = self.home / "pages" / bank_folder(site.bank)
        folder.mkdir(parents=True, exist_ok=True)
        for target in targets:
            snapshot = self.store.latest_snapshot(target.target_id)
            if snapshot is None:
                continue
            page = self.artifacts.read(snapshot.raw_artifact)
            path = folder / f"{_slug(target.canonical_url)}.html"
            if path.exists():
                if path.read_bytes() == page:
                    continue
                path.unlink()
            write_private_file(path, page)

    def _set_shared_lines_apart(self) -> None:
        """A menu or advert that changed on many pages is one note, not a change to each card."""
        seen = Counter(line for _, gone, added in self.run.changed for line in {*gone, *added})
        shared = {line for line, pages in seen.items() if pages >= SHARED_LINE_PAGES}
        kept = []
        for url, gone, added in self.run.changed:
            gone = [line for line in gone if line not in shared]
            added = [line for line in added if line not in shared]
            if gone or added:
                kept.append((url, gone, added))
            else:
                self.run.unchanged += 1
        self.run.changed, self.run.shared = kept, sorted(shared)

    def _check(self, service: DurableAcquisitionService, target: WatchTarget) -> None:
        before = self.store.latest_snapshot(target.target_id)
        outcome = service.acquire_sync(target.target_id, client_event_id=f"watch-{self.stamp}")
        self.run.credits += outcome.credits_reserved
        after = self.store.latest_snapshot(target.target_id)
        if outcome.state not in {"completed", "unchanged"} or after is None:
            self.run.failed.append(f"{target.canonical_url}: {outcome.diagnostic[:200]}")
        elif before is None:
            self.run.first_saved.append(target.canonical_url)
        else:
            gone, added = changed_terms(before.canonical_markdown, after.canonical_markdown)
            if gone or added:
                self.run.changed.append((target.canonical_url, gone, added))
            else:
                self.run.unchanged += 1

    def prepare(self, site: WatchSite, policy: SourcePolicyRecord | None) -> _Queue | None:
        if policy is None or policy.manual_only or not policy.automated_access_permitted:
            self.run.failed.append(f"{site.bank}: no approved record for automatic reading")
            return None
        try:
            robots = RobotsRules.parse(self.fetch_robots(policy.domain))
        except (OSError, ValueError) as error:
            self.run.failed.append(f"{site.bank}: robots.txt unreadable ({type(error).__name__})")
            return None
        if not (
            robots.allowed(site.map_url)
            and robots.allowed(site.map_url, user_agent=FETCHING_SERVICE)
        ):
            self.run.failed.append(f"{site.bank}: robots.txt does not allow automatic reading")
            return None
        self.store.put_source_policy(policy)
        tips = [tip for tip in self.tips if any(tip.names(name) for name in site.names)]
        cards = self._list_cards(site, policy, tips)
        self.run.banks.append((site.bank, len(cards)))
        targets = self._targets(site, policy, cards) if cards else []
        service = DurableAcquisitionService(
            store=self.store,
            artifacts=self.artifacts,
            control=self.control,
            transport=self.transport,
            seeds_dir=SEEDS_DIR,
            default_robots=robots,
            firecrawl_enabled=True,
            hosted_extraction_enabled=False,
            forced_freshness=True,
            timeout_seconds=90,
            max_bytes=MAX_PAGE_BYTES,
            run_id=f"card-watch-{self.stamp}",
            now=self.now,
        )
        due = self.control.due_targets(targets, now=self.now(), limit=len(targets))
        by_id = {target.target_id: target for target in targets}
        id_for = {target.canonical_url: target.target_id for target in targets}
        named = {tip: pages_named(tip, id_for, bank_names=site.names) for tip in tips}
        tipped = list(dict.fromkeys(id_for[url] for urls in named.values() for url in urls))
        tipped = [key for key in tipped if not self._resting(by_id[key].canonical_url)]
        due = list(dict.fromkeys([*tipped[:MAX_TIPPED_PAGES], *due]))
        return _Queue(site, policy, service, by_id, due, named, self.now())

    def run_queues(self, queues: Sequence[_Queue]) -> None:
        """Banks take turns, so each gets its own full pause without holding up the others."""
        while active := [queue for queue in queues if queue.waiting]:
            if not self._affordable():
                for queue in active:
                    left = len(queue.waiting)
                    self.run.failed.append(
                        f"{queue.site.bank}: credit limit reached, {left} pages left"
                    )
                break
            queue = min(active, key=lambda item: item.next_at)
            wait = (queue.next_at - self.now()).total_seconds()
            if wait > 0:
                self.sleep(wait)
            target = queue.targets[queue.waiting.pop(0)]
            try:
                self._check(queue.service, target)
            except Exception as error:  # noqa: BLE001 - one page must not stop the others
                self.run.failed.append(
                    f"{target.canonical_url}: {type(error).__name__}: {str(error)[:200]}"
                )
            queue.next_at = self.now() + timedelta(seconds=queue.policy.minimum_delay_seconds + 1)
        for queue in queues:
            self._keep_files(queue.site, list(queue.targets.values()))
            self._note_tips(queue.tips)

    def _note_tips(self, named: dict[Tip, list[str]]) -> None:
        """Say what each tip led to; one whose page could not be read is tried again next time."""
        changed = {url for url, _, _ in self.run.changed}
        resting = {url for urls in named.values() for url in urls if self._resting(url)}
        for tip, urls in named.items():
            if any(problem.startswith(url) for url in urls for problem in self.run.failed):
                self.run.tips.append((tip, "the bank's page could not be read; will try again"))
                continue
            if not urls:
                outcome = "no card page matches it"
            elif changed.intersection(urls):
                outcome = "the bank's page changed"
            elif set(urls) & set(self.run.first_saved):
                outcome = "the bank's page was saved for the first time"
            elif resting.issuperset(urls):
                outcome = "the bank's page was checked for another tip in the last few days"
            else:
                outcome = "no change on the bank's page yet"
            self.run.tips.append((tip, outcome))
            self.state["tips_followed"].append(tip.tip_id)
            for url in set(urls) - resting:
                self.state["tip_checks"][url] = self.now().isoformat()
        self._save_state()

    def pass_on_other_tips(self) -> None:
        """A tip about a bank that is not watched is for the owner to follow by hand."""
        for tip in self.tips:
            if tip.tip_id in self.state["tips_followed"]:
                continue
            if any(tip.names(bank) for bank in self.config.other_banks):
                self.run.tips.append((tip, "this bank is not watched; open its page yourself"))
                self.state["tips_followed"].append(tip.tip_id)
        self._save_state()

    def report(self) -> str:
        self._set_shared_lines_apart()
        run = self.run
        lines = [f"# Card pages, checked {self.now():%d %B %Y %H:%M} UTC", ""]
        lines += [f"- {bank}: {count} card pages watched" for bank, count in run.banks]
        lines += [f"- Unchanged: {run.unchanged}", f"- Firecrawl credits used: {run.credits}", ""]
        for title, items in (
            ("New cards on the bank's site", run.new_cards),
            ("No longer listed (check before believing it)", run.missing_cards),
            ("Saved for the first time", run.first_saved),
            ("Problems", run.failed),
        ):
            if items:
                lines += [f"## {title}", *(f"- {item}" for item in items), ""]
        if run.tips:
            lines += ["## Newsletter tips (not facts until the bank's page says so)", ""]
            lines += [
                f"- {tip.received:%d %b}, {tip.sender}: {tip.text[:300]} Result: {outcome}."
                for tip, outcome in run.tips
            ]
            lines.append("")
        if run.changed:
            lines += ["## Changed numbers or terms", ""]
            for url, gone, added in run.changed:
                lines += [f"### {url}", *(f"- was: {line[:400]}" for line in gone[:40])]
                lines += [*(f"- now: {line[:400]}" for line in added[:40]), ""]
        if run.shared:
            lines += ["## Changed on several pages (menus and adverts)", ""]
            lines += [*(f"- {line[:200]}" for line in run.shared[:20]), ""]
        lines.append("Nothing in the app was changed. New facts still need drafting and approval.")
        return "\n".join(lines) + "\n"


def run_watch(
    config: WatchConfig,
    *,
    source: PageSource,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    sleep: Callable[[float], None] = time.sleep,
    fetch_robots: Callable[[str], str],
) -> dict[str, Any]:
    try:
        private_output(str(config.data_dir / "card-watch" / "latest.md"))
    except ValueError as error:
        raise ValueError(f"bank text must stay outside Git: {error}") from error
    policies = {item.policy_id: item for item in load_source_policies(config.policies)}
    watch = _Watch(config, source=source, now=now, sleep=sleep, fetch_robots=fetch_robots)
    prepared = [watch.prepare(site, policies.get(site.source_policy_id)) for site in config.sites]
    watch.run_queues([queue for queue in prepared if queue is not None])
    if watch.tips:
        watch.pass_on_other_tips()
    text, run = watch.report(), watch.run
    (watch.home / "latest.md").write_text(text, encoding="utf-8")
    summary = {
        "finished_at": now().isoformat(),
        "first_saved": run.first_saved,
        "changed": [url for url, _, _ in run.changed],
        "new_cards": run.new_cards,
        "missing_cards": run.missing_cards,
        "tips": [f"{tip.text[:300]} ({outcome})" for tip, outcome in run.tips],
        "unchanged": run.unchanged,
        "failed": run.failed,
        "credits": run.credits,
    }
    if (
        run.first_saved
        or run.changed
        or run.new_cards
        or run.missing_cards
        or run.failed
        or run.tips
    ):
        (watch.home / f"report-{watch.stamp}.md").write_text(text, encoding="utf-8")
    with (watch.home / "history.jsonl").open("a", encoding="utf-8") as history:
        history.write(json.dumps(summary, sort_keys=True) + "\n")
    return summary
