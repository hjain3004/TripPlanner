"""Find the terms documents that saved card pages link to, and keep a private copy of each.

A card page often leaves out the limit on a higher rate or the worth of a point; the bank's terms
PDF states them. This picks the few documents worth reading for each card and downloads them
slowly, straight from the bank, so no paid service or credit is used.

A site is asked for its robots.txt first. If it refuses, or cannot be read, nothing on that site
is fetched. A site that answers with a refusal is left alone for the rest of the run.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from threading import Lock
from typing import Any, Final
from urllib.parse import unquote, urljoin, urlsplit

from ingestion.artifacts import write_private_file
from ingestion.preflight import RobotsRules

PER_CARD: Final = 3
MAX_BYTES: Final = 10_000_000  # the most the reading step accepts
CHECK_AGAIN_DAYS: Final = 30
SHARED_PAGES: Final = 4  # linked from this many cards: the bank's general terms
_LINK = re.compile(r'(?is)<a\b[^>]*?href\s*=\s*["\']([^"\']+)["\'][^>]*>(.*?)</a>')
_USEFUL = re.compile(
    r"reward|t\s?&\s?c|\btnc\b|terms|condition|mitc|important|feature|benefit|mile|point|cash\s?back"
    r"|schedule.of.charges|devaluation|revision|change"
)
_BEST = re.compile(r"reward|mile|point|cash\s?back|feature|mitc|important")
_OTHER = re.compile(
    r"lounge|insurance|\bdsa\b|asset|classification|hindi|kannada|marathi|tamil|telugu|gujarati"
    r"|bengali|malayalam|punjabi|odia|assamese|vernacular|golf|concierge|voucher|gift|\bemi\b|loan"
    r"|agreement|customer.service|corporate|commercial|business|debit|forex.card|prepaid|fraud"
    r"|liability|braille|merchant|movie|spotify|swiggy|zomato|offer|campaign|contest|application"
    r"|policy|privacy|grievance|savings|deposit|list.of|authoriz|nomination|guide|process|milestone"
)


@dataclass(frozen=True)
class Download:
    status: int
    final_url: str
    body: bytes


Fetch = Callable[[str, int], Download]


@dataclass(frozen=True)
class Document:
    url: str
    cards: tuple[str, ...]  # the card pages that link to it


@dataclass
class Collected:
    saved: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)


def _words(text: str) -> str:
    return re.sub(r"[-_+/.\s]+", " ", unquote(text)).casefold()


def _score(url: str, label: str, card: str, shared: bool) -> int:
    """How likely the document states this card's rates; 0 means it is not worth reading."""
    said = _words(f"{urlsplit(url).path.rsplit('/', 1)[-1]} {label}")
    if _OTHER.search(said) or not _USEFUL.search(said):
        return 0
    names = {
        word
        for word in _words(card).split()
        if len(word) > 2 and word not in {"bank", "credit", "card", "the", "and", "first"}
    }
    named = sum(word in said for word in names)
    if not shared and not named and not _BEST.search(said):
        return 0
    return 1 + 4 * named + 2 * bool(_BEST.search(said))


def links(page: str, base_url: str) -> dict[str, str]:
    """PDF addresses on a saved page, each with the words of its link."""
    found: dict[str, str] = {}
    for match in _LINK.finditer(page):
        url = urljoin(base_url, html.unescape(match[1]).strip()).split("#")[0].replace(" ", "%20")
        parts = urlsplit(url)
        if parts.scheme != "https" or not parts.path.lower().endswith(".pdf"):
            continue
        words = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", match[2]))).strip()
        found.setdefault(url, words)
    return found


def choose(pages: Mapping[str, tuple[str, str]], *, per_card: int = PER_CARD) -> list[Document]:
    """The documents worth reading, from ``{card: (page address, page HTML)}`` of one bank."""
    linked = {card: links(page, url) for card, (url, page) in pages.items()}
    count = Counter(url for found in linked.values() for url in found)
    chosen: dict[str, list[str]] = {}
    for card, found in linked.items():
        ranked = sorted(
            (
                (-_score(url, label, card, count[url] >= SHARED_PAGES), url)
                for url, label in found.items()
            ),
        )
        for score, url in ranked[:per_card]:
            if score:
                chosen.setdefault(url, []).append(card)
    return [Document(url, tuple(sorted(cards))) for url, cards in sorted(chosen.items())]


def _same_site(one: str, two: str) -> bool:
    a, b = urlsplit(one), urlsplit(two)
    return b.scheme == "https" and a.hostname == b.hostname


def file_name(url: str) -> str:
    stem = re.sub(r"[^a-z0-9]+", "-", _words(urlsplit(url).path.rsplit("/", 1)[-1])).strip("-")
    return f"{stem.removesuffix('-pdf')[:60]}-{hashlib.sha256(url.encode()).hexdigest()[:8]}.pdf"


def _one_site(
    documents: Sequence[tuple[str, Document]],
    *,
    home: Path,
    index: dict[str, dict[str, Any]],
    keep: Callable[[], None],
    out: Collected,
    fetch: Fetch,
    now: Callable[[], datetime],
    sleep: Callable[[float], None],
    pause: float,
) -> None:
    host = urlsplit(documents[0][1].url).hostname
    answer = fetch(f"https://{host}/robots.txt", 1_000_000)
    # Some sites answer 200 with an error page; that is a refusal, not a file without rules.
    page = (
        answer.body.lstrip()[:200].lower().startswith((b"<html", b"<!doctype", b"<head", b"<?xml"))
    )
    if answer.status not in {200, 404} or (answer.status == 200 and page):
        out.failed.append(f"{host}: robots.txt could not be read ({answer.status}); left alone")
        return
    robots = (
        RobotsRules.parse(answer.body.decode("utf-8", errors="replace"))
        if answer.status == 200
        else None
    )
    wait = max(pause, float((robots.crawl_delay() if robots else None) or 0))
    for bank, document in documents:
        if robots is not None and not robots.allowed(document.url):
            out.failed.append(f"{document.url}: robots.txt does not allow it")
            continue
        sleep(wait)
        got = fetch(document.url, MAX_BYTES)
        if got.status in {401, 403, 429}:
            out.failed.append(f"{host}: refused ({got.status}); left alone")
            return
        if got.status != 200 or not got.body.startswith(b"%PDF"):
            out.failed.append(f"{document.url}: no PDF there ({got.status})")
            continue
        if not _same_site(document.url, got.final_url):
            out.failed.append(f"{document.url}: moved to another site")
            continue
        digest = hashlib.sha256(got.body).hexdigest()
        held = index.get(document.url, {})
        path = home / bank / file_name(document.url)
        if held.get("sha256") == digest and path.exists():
            out.unchanged.append(document.url)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.unlink(missing_ok=True)
            write_private_file(path, got.body)
            out.saved.append(document.url)
        index[document.url] = {
            "file": f"{bank}/{path.name}",
            "sha256": digest,
            "fetched_at": now().isoformat(),
            "bank": bank,
            "cards": list(document.cards),
        }
        keep()  # so an interrupted run loses nothing


def collect(
    documents: Mapping[str, Sequence[Document]],
    *,
    home: Path,
    fetch: Fetch,
    now: Callable[[], datetime],
    sleep: Callable[[float], None] = time.sleep,
    pause: float = 30,
) -> Collected:
    """Save each bank's documents under ``home``. Sites run side by side, each at its own pace."""
    home.mkdir(parents=True, exist_ok=True)
    index_file = home / "index.json"
    index: dict[str, dict[str, Any]] = (
        json.loads(index_file.read_text("utf-8")) if index_file.exists() else {}
    )
    out = Collected()
    sites: dict[str, list[tuple[str, Document]]] = {}
    for bank, wanted in documents.items():
        for document in wanted:
            held = index.get(document.url)
            if held and now() - datetime.fromisoformat(held["fetched_at"]) < timedelta(
                days=CHECK_AGAIN_DAYS
            ):
                continue
            sites.setdefault(str(urlsplit(document.url).hostname), []).append((bank, document))

    lock = Lock()

    def keep() -> None:
        with lock:
            text = json.dumps(dict(index), indent=2, sort_keys=True)
            index_file.write_text(text, encoding="utf-8")

    def visit(queue: list[tuple[str, Document]]) -> None:
        try:
            _one_site(
                queue,
                home=home,
                index=index,
                keep=keep,
                out=out,
                fetch=fetch,
                now=now,
                sleep=sleep,
                pause=pause,
            )
        except OSError as error:
            host = urlsplit(queue[0][1].url).hostname
            out.failed.append(f"{host}: stopped ({error})")

    if sites:
        with ThreadPoolExecutor(max_workers=len(sites)) as pool:
            list(pool.map(visit, sites.values()))
    for wanted in documents.values():
        for document in wanted:
            if document.url in index:
                index[document.url]["cards"] = list(document.cards)
    keep()
    return out
