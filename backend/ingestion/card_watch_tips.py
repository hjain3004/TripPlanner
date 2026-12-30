"""Newsletter tips for the card-page watch.

The mailbox digest writes one JSON file a day. A tip only decides *when* a page is looked at and
which of the bank's own listed pages that is. Its wording is untrusted: links in it are never
followed, and nothing it says becomes a card fact.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from ingestion.newsletter_leads import lead_id_for_proposal

KEEP_DAYS = 14
SILENT_DAYS = 3
_DETAIL_PAGES = {"fees-and-charges"}  # a card's own sub-page, named after the card above it
_GENERIC = {"credit", "card", "cards", "bank", "with", "and", "the", "benefits"}


@dataclass(frozen=True)
class Tip:
    tip_id: str
    received: date
    sender: str
    text: str
    words: frozenset[str]

    def names(self, bank: str) -> bool:
        return re.search(rf"\b{re.escape(bank)}\b", self.text, re.IGNORECASE) is not None


def _words(text: str) -> frozenset[str]:
    return frozenset(re.findall(r"[a-z0-9]+", text.lower()))


def card_of(url: str) -> str:
    """The card an address is about: its last part, or the part above a fees page."""
    parts = url.rstrip("/").split("/")
    return parts[-2 if parts[-1] in _DETAIL_PAGES else -1].removesuffix(".html")


def read_tips(folder: Path, *, today: date) -> tuple[list[Tip], list[str]]:
    """Recent tips, oldest first, and any problem with the digest worth telling the owner."""
    tips: dict[str, Tip] = {}
    problems: list[str] = []
    newest: date | None = None
    for path in sorted(folder.glob("*.json")):
        try:
            day = date.fromisoformat(path.stem)
        except ValueError:
            continue
        newest = day
        if today - day > timedelta(days=KEEP_DAYS):
            continue
        try:
            proposals = json.loads(path.read_text(encoding="utf-8"))["proposals"]
            for item in proposals:
                summary = re.sub(r"\s+", " ", str(item["summary"])).strip()
                quote = str(item.get("exact_quote") or "")
                tip_id = lead_id_for_proposal(item)
                tips[tip_id] = Tip(
                    tip_id=tip_id,
                    received=day,
                    sender=re.sub(r"\s*<.*", "", str(item.get("sender") or "newsletter")),
                    text=summary,
                    words=_words(f"{summary} {quote}"),
                )
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            problems.append(f"newsletter file {path.name} unreadable ({type(error).__name__})")
    if newest is None or today - newest > timedelta(days=SILENT_DAYS):
        last = "never" if newest is None else f"{newest:%d %B %Y}"
        problems.append(f"the newsletter digest has not run lately (last: {last})")
    return list(tips.values()), problems


def pages_named(tip: Tip, urls: Iterable[str], *, bank_names: Iterable[str]) -> list[str]:
    """The listed pages whose card the tip names: every telling word of the address is there."""
    banks = {word for name in bank_names for word in _words(name)}
    generic = _GENERIC | banks | {f"{word}bank" for word in banks}
    named = []
    for url in urls:
        telling = _words(card_of(url)) - generic
        if telling and telling <= tip.words:
            named.append(url)
    return named
