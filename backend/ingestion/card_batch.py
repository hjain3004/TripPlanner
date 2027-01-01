"""Prepare many cards for two AI readers, then hand their matching answers to the checks.

``prepare`` turns saved card pages and terms PDFs into one short text file per card: menus that
repeat on a bank's other pages are left out, because they are most of a page and tell a reader
nothing. The full text stays the evidence: every quote is still checked against the whole document.

``ready_jobs`` pairs the answers of two readers by different makers. Nothing here changes a fact.
"""

from __future__ import annotations

import html
import json
import re
from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final, Literal, TypeVar
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ingestion.auto_facts import Job, draft_problems, maker_of, unreadable_values
from ingestion.auto_transfers import (
    TRANSFER_INSTRUCTIONS,
    TransferDraft,
    TransferJob,
    read_transfers,
)
from ingestion.contracts import PageKind, SourcePolicyRecord
from ingestion.countries import Country
from ingestion.reading_pack import CardDraft, PackPage, ReadingPack, ReadingPackError, pack_capture

MENU_SHARE: Final = 0.5  # a line on this share of a bank's pages is part of its menus
GAP: Final = "[...]"  # shown where lines were left out
PDF_CHARS: Final = 20_000
SHARED_BY: Final = 4  # a PDF linked from this many cards is about the bank, not one card
_NOT_PERSONAL: Final = re.compile(
    r"business|corporate|commercial|purchase|\bs?m?sme\b|current-account|\bca\b|forex|prepaid"
    r"|gift|fleet|kisan|debit|company|enterprise|\bbiz\b|professional|tariff|charges"
)
_RATE = re.compile(
    r"(?i)(?:points?|miles?|coins?|cash\s?back)\b.{0,90}?(?:₹|rs\.?|inr|\$|usd|aed|%)\s*\d"
    r"|\d+(?:\.\d+)?\s*%\s*(?:\w+\s){0,3}cash\s?back|\d+\s*(?:\w+\s){0,3}(?:points?|miles?|coins?)\b"
)
_FACT_LINE = re.compile(
    r"(?i)(?:\d|\bnil\b|\bzero\b|free)"
    r".*(?:%|₹|rs\b|inr|\$|usd|aed|¢|point|mile|coin|cash|fee|nil|free|zero)"
    r"|(?:%|₹|\brs\b|\binr\b|\$|\busd\b|\baed\b|point|mile|coin|cash|\bfee)"
    r".*(?:\d|\bnil\b|\bzero\b|free)"
)
_WORTH = re.compile(
    r"(?i)(?:points?|miles?|coins?|\brp)\s*(?:=|is equal|equals|is worth|worth).{0,20}\d"
    r"|\d(?:\.\d+)?\s*%\s*(?:\w+\s+){0,3}cash\s?-?back|\d\s*(?:paise|cents?\b|¢|fils)"
)
_SHARED = re.compile(
    r"(?is)(?:foreign (?:currency|transaction)|cross.?currency|overseas|forex|mark.?up)"
    r".{0,400}?\d\s*%"
    r"|(?:points?|miles?|coins?)\s*(?:=|equals?|is worth).{0,20}\d|\d\s*paise\s+per"
    r"|reward points?\s+accrual"
)
_SHORT = {
    "standard-chartered-india": "sc",
    "sbi-card": "sbi",
    "hdfc-bank": "hdfc",
    # One word each, because "<bank>-all" stands for every card of a bank.
    "american-express": "amex",
    "bank-of-america": "bofa",
    "capital-one": "capitalone",
    "wells-fargo": "wellsfargo",
    "us-bank": "usbank",
    "emirates-nbd": "emiratesnbd",
    "dubai-islamic-bank": "dib",
    "hsbc-uae": "hsbcae",
}
_COMMON = {"platinum", "titanium", "signature", "world", "gold", "black", "infinite", "indian"}
_FILLER = {"bank", "credit", "card", "cards", "the", "small", "finance", "mahindra"}


@dataclass(frozen=True)
class Page:
    """One saved card page of a bank."""

    slug: str
    url: str
    path: Path


class Entry(BaseModel):
    """One document for the readers, and everything needed to check their answers later."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    doc_id: str
    capture: str  # relative to the working folder
    url: str
    policy_id: str
    document_class: PageKind
    captured_at: datetime
    issuer: str
    cards: dict[str, str]
    about: Literal["cards", "transfers"] = "cards"
    country: Country = "IN"
    shown_as: dict[str, str] = Field(default_factory=dict)  # a fuller name than the document's
    limits_checked: str = ""  # where a limit on its rates was looked for and not found


@dataclass
class Prepared:
    entries: list[Entry] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)


def card_id_for(bank: str, slug: str, known: Mapping[str, str]) -> str:
    """``axis-bank`` and ``my-zone-credit-card`` give ``axis-my-zone``."""
    if slug in known:
        return known[slug]
    short = _SHORT.get(bank, bank.split("-")[0])
    drop = _FILLER | {short} | ({"first"} if short == "idfc" else set())
    words = [word for word in re.split(r"[^a-z0-9]+", slug.casefold()) if word]
    kept = [word for word in words if word not in drop]
    return "-".join([short, *(kept or words)])[:64].rstrip("-")


def printed_name(card_id: str, text: str) -> str | None:
    """The card's name as its page prints it, taken from the words of its address."""
    words = card_id.split("-")[1:]
    pattern = r"(?<!\w)" + r"[\W_]{0,3}".join(map(re.escape, words)) + r"(?=TM\b|(?!\w))"
    found = Counter(" ".join(m.group().split()) for m in re.finditer(pattern, text, re.IGNORECASE))
    for name, _ in sorted(found.items(), key=lambda item: (item[0].islower(), -item[1])):
        return name
    return None


def _lines(text: str) -> list[str]:
    """Lines without padding; quotes are matched whatever the spacing between words."""
    lines = (re.sub(r"[ \t\u00a0]{2,}", "  ", line.strip()) for line in text.splitlines())
    return [line for line in lines if line]


def menu_lines(texts: Collection[str]) -> set[str]:
    """Lines that repeat across a bank's pages, except any that could state a card fact."""
    if len(texts) < 4:
        return set()
    count = Counter(line for text in texts for line in set(_lines(text)))
    return {
        line
        for line, pages in count.items()
        if pages >= MENU_SHARE * len(texts) and not _FACT_LINE.search(line)
    }


def trimmed(text: str, menus: Collection[str]) -> str:
    """The page without its menus. Words are never changed; a gap shows where lines went."""
    lines = _lines(text)
    keep = [line not in menus for line in lines]
    for at, line in enumerate(lines):  # a value needs the label printed just above it
        if keep[at] and _FACT_LINE.search(line):
            for before in range(max(0, at - 2), at):
                keep[before] = True
    shown: list[str] = []
    for line, kept in zip(lines, keep, strict=True):
        if kept:
            shown.append(line)
        elif shown and shown[-1] != GAP:
            shown.append(GAP)
    return "\n".join(shown)


def useful_pages(pages: Sequence[PackPage], names: Collection[str]) -> list[PackPage]:
    """A PDF's pages that talk about earning or fees, up to a size a reader can finish."""
    told = [name.casefold() for name in names]

    def worth(page: PackPage) -> int:
        lines = sum(bool(_FACT_LINE.search(line)) for line in page.text.splitlines())
        return lines + 5 * any(name in " ".join(page.text.split()).casefold() for name in told)

    kept: list[PackPage] = []
    room = PDF_CHARS
    for page in sorted(pages, key=lambda item: (-worth(item), item.number or 0)):
        if worth(page) >= 2 and len(page.text) <= room:
            kept.append(page)
            room -= len(page.text)
    return sorted(kept, key=lambda item: item.number or 0)


def _pack(entry: Entry, home: Path, policies: Mapping[str, SourcePolicyRecord]) -> ReadingPack:
    return pack_capture(
        home / entry.capture,
        policy=policies[entry.policy_id],
        document_class=entry.document_class,
        cards=entry.cards,
    )


def section(entry: Entry, pack: ReadingPack, menus: Collection[str]) -> str:
    """One document as a reader sees it."""
    if entry.document_class is PageKind.TNC_PDF:
        shown = [
            f"--- PAGE {page.number} ---\n{trimmed(page.text, ())}"
            for page in useful_pages(pack.pages, entry.cards.values())
        ]
        if not shown:
            raise ReadingPackError("no page of it states a rate or a fee")
    else:
        shown = [trimmed(page.text, menus) for page in pack.pages]
    return _framed(entry, pack, shown)


def _framed(entry: Entry, pack: ReadingPack, shown: Sequence[str]) -> str:
    return "\n".join(
        [
            f"===== DOCUMENT {entry.doc_id} =====",
            f"answer file: {entry.doc_id}.<maker>.json",
            f"text_sha256: {pack.text_sha256}",
            f"kind: {entry.document_class.value}",
            f"cards: {json.dumps(entry.cards, ensure_ascii=False)}",
            *([] if entry.country == "IN" else [f"country: {entry.country}"]),
            *shown,
            f"===== END {entry.doc_id} =====",
        ]
    )


def prepare_shared(
    source: Entry, cards: Sequence[Entry], *, home: Path, policies: Mapping[str, SourcePolicyRecord]
) -> Entry:
    """Write the few pages of a bank-wide document that state a shared fee or a point's worth.

    ``source.cards`` holds one name, ``<bank>-all``; the bank's cards that the document names are
    added, so that a reader can also give a fee that is different for one card.
    """
    if source.about == "transfers":
        return _prepare_transfers(source, home=home, policies=policies)
    subject = next(iter(source.cards))
    pack = _pack(source, home, policies)
    pages = [page for page in pack.pages if _SHARED.search(page.text)]
    if not pages:
        raise ReadingPackError(f"{source.doc_id}: it states no shared fee or value")
    text = "\n".join(page.text for page in pages)
    named = dict(source.cards)
    for entry in cards:
        for card_id in entry.cards:
            name = printed_name(card_id, text)
            first = card_id.split("-")[1]
            if name is None and len(first) > 3 and first not in _COMMON:
                name = printed_name(f"bank-{first}", text)  # "Insignia" for a longer name
            if (
                name is not None
                and card_id != subject
                and card_id.startswith(subject.removesuffix("all"))
            ):
                named[card_id] = name
    entry = source.model_copy(update={"cards": named})
    shown = "\n".join(f"--- PAGE {p.number or 1} ---\n{trimmed(p.text, ())}" for p in pages)
    target = home / "read" / f"{source.doc_id}.txt"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(_framed(entry, _pack(entry, home, policies), [shown]) + "\n", "utf-8")
    return entry


def _prepare_transfers(
    source: Entry, *, home: Path, policies: Mapping[str, SourcePolicyRecord]
) -> Entry:
    """Write a whole transfer document, with the form its answer takes."""
    pack = _pack(source, home, policies)
    shown = [f"--- PAGE {p.number or 1} ---\n{trimmed(p.text, ())}" for p in pack.pages]
    form = json.dumps(TransferDraft.model_json_schema(by_alias=True))
    target = home / "read" / f"{source.doc_id}.txt"
    target.parent.mkdir(parents=True, exist_ok=True)
    body = f"{TRANSFER_INSTRUCTIONS}\ndraft_format: {form}\n\n{_framed(source, pack, shown)}\n"
    target.write_text(body, "utf-8")
    return source


def _keep_copy(source: Path, target: Path, *, answered: bool) -> None:
    """Both readers must see the same copy even if the page is fetched again in between."""
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        if answered or target.read_bytes() == source.read_bytes():
            return
        target.unlink()
    try:
        target.hardlink_to(source)  # no second copy on disk; the watcher replaces, never rewrites
    except OSError:
        target.write_bytes(source.read_bytes())


def prepare(
    bank: str,
    pages: Sequence[Page],
    *,
    home: Path,
    issuer: str,
    page_policy: str,
    policies: Mapping[str, SourcePolicyRecord],
    documents: Mapping[str, Mapping[str, Any]],
    documents_home: Path,
    document_policy: Mapping[str, str],
    known: Mapping[str, str],
    in_app: Collection[str],
    country: Country = "IN",
) -> Prepared:
    """Write ``read/<card>.txt`` for each personal card of one bank that states how it earns."""
    out = Prepared()
    linked_from: dict[str, set[str]] = {}  # one PDF is often published at several addresses
    for item in documents.values():
        linked_from.setdefault(item["sha256"], set()).update(item["cards"])
    found: list[tuple[str, Page, Entry, ReadingPack]] = []
    for page in pages:
        card_id = card_id_for(bank, page.slug, known)
        if card_id in in_app:
            continue
        if _NOT_PERSONAL.search(page.slug):
            out.skipped.append(f"{card_id}: not a personal credit card")
            continue
        words = html.unescape(re.sub(r"<[^>]+>", " ", page.path.read_text("utf-8", "replace")))
        name = printed_name(card_id, words)
        if name is None:
            out.skipped.append(f"{card_id}: the page does not print the name in its address")
            continue
        capture = home / "captures" / f"{card_id}.html"
        answered = any((home / "drafts").glob(f"{card_id}.*.json"))
        _keep_copy(page.path, capture, answered=answered)
        entry = Entry(
            doc_id=card_id,
            capture=str(capture.relative_to(home)),
            url=page.url,
            policy_id=page_policy,
            document_class=PageKind.CARD_PAGE,
            captured_at=datetime.fromtimestamp(page.path.stat().st_mtime, UTC),
            issuer=issuer,
            cards={card_id: name},
            country=country,
        )
        try:
            pack = _pack(entry, home, policies)
        except ReadingPackError as error:
            out.skipped.append(f"{card_id}: {error}")
            continue
        found.append((card_id, page, entry, pack))

    menus = menu_lines([page.text for *_, pack in found for page in pack.pages])
    for card_id, page, entry, pack in found:
        text = section(entry, pack, menus)
        if not _RATE.search(text):
            out.skipped.append(f"{card_id}: the page states no earning rate")
            continue
        sections, entries = [text], [entry]
        linked = [
            (url, host, item)
            for url, item in sorted(documents.items())
            if page.slug in item["cards"]
            and len(linked_from[item["sha256"]]) < SHARED_BY
            and item["bank"] == bank
            and (host := str(urlsplit(url).hostname)) in document_policy
        ]
        for number, (url, host, item) in enumerate(linked, start=1):
            terms = Entry(
                doc_id=f"{card_id}--terms-{number}",
                capture=str((documents_home / item["file"]).relative_to(home)),
                url=url,
                policy_id=document_policy[host],
                document_class=PageKind.TNC_PDF,
                captured_at=datetime.fromisoformat(item["fetched_at"]),
                issuer=issuer,
                cards=entry.cards,
                country=country,
            )
            try:
                sections.append(section(terms, _pack(terms, home, policies), ()))
            except (ReadingPackError, ValueError) as error:
                out.skipped.append(f"{terms.doc_id}: {error}")
                continue
            entries.append(terms)
        target = home / "read" / f"{card_id}.txt"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("\n\n".join(sections) + "\n", encoding="utf-8")
        out.entries += entries
    return out


def answers(home: Path, doc_id: str) -> dict[str, Path]:
    """The answer files for one document, by the short name of who wrote them."""
    found = sorted((home / "drafts").glob(f"{doc_id}.*.json"))
    return {path.name.removesuffix(".json").rsplit(".", 1)[1]: path for path in found}


def next_files(entries: Sequence[Entry], *, home: Path, maker: str, count: int) -> list[Path]:
    """What this reader should read next: first what the other reader did, then likely cards."""

    def rank(entry: Entry) -> tuple[int, str]:
        others = answers(home, entry.doc_id)
        text = (home / "read" / f"{entry.doc_id}.txt").read_text("utf-8")
        if entry.about == "transfers" or any(card.endswith("-all") for card in entry.cards):
            return 0, entry.doc_id
        return (1 if others else 2 if _WORTH.search(text) else 3), entry.doc_id

    waiting = [
        entry
        for entry in entries
        if "--" not in entry.doc_id and maker not in answers(home, entry.doc_id)
    ]
    ranked = sorted(waiting, key=rank)
    return [home / "read" / f"{entry.doc_id}.txt" for entry in ranked[:count]]


def check_answers(
    entries: Sequence[Entry], *, home: Path, policies: Mapping[str, SourcePolicyRecord], maker: str
) -> dict[str, list[str]]:
    """Every problem in one reader's answers, by document; an empty list means it passed."""
    found: dict[str, list[str]] = {}
    for entry in entries:
        path = answers(home, entry.doc_id).get(maker)
        if path is None:
            continue
        try:
            given = json.loads(path.read_text("utf-8"))
            pack = _pack(entry, home, policies)
            if entry.about == "transfers":
                problems = read_transfers(TransferDraft.model_validate(given), pack)[1]
            else:
                extraction, problems = draft_problems(CardDraft.model_validate(given), pack)
                if extraction is not None:
                    problems = unreadable_values(extraction, entry.country)
        except (ValidationError, ValueError) as error:
            problems = [str(error)]
        found[entry.doc_id] = problems
    return found


_Draft = TypeVar("_Draft", CardDraft, TransferDraft)


def _answers_by_maker(
    entry: Entry, form: type[_Draft], *, home: Path, notes: list[str]
) -> list[_Draft]:
    """One answer from each maker that has read this document, two at most."""
    drafts: dict[str, _Draft] = {}
    for path in answers(home, entry.doc_id).values():
        try:
            draft = form.model_validate(json.loads(path.read_text("utf-8")))
        except (ValidationError, json.JSONDecodeError) as error:
            notes.append(f"{path.name}: not a valid answer ({str(error).splitlines()[0]})")
            continue
        drafts.setdefault(maker_of(draft), draft)
    return [drafts[name] for name in sorted(drafts)[:2]]


def ready_jobs(
    entries: Sequence[Entry], *, home: Path, policies: Mapping[str, SourcePolicyRecord]
) -> tuple[list[Job], list[str]]:
    """Every card document that has been read, and what is unreadable."""
    jobs: list[Job] = []
    notes: list[str] = []
    for entry in entries:
        if entry.about != "cards":
            continue
        read = _answers_by_maker(entry, CardDraft, home=home, notes=notes)
        if read:
            jobs.append(
                Job(
                    capture=home / entry.capture,
                    url=entry.url,
                    policy=policies[entry.policy_id],
                    document_class=entry.document_class,
                    captured_at=entry.captured_at,
                    cards=entry.cards,
                    first=read[0],
                    second=read[1] if len(read) > 1 else None,
                    issuer=entry.issuer,
                    country=entry.country,
                    shown_as=entry.shown_as,
                    limits_checked=entry.limits_checked,
                )
            )
    return jobs, notes


def ready_transfers(
    entries: Sequence[Entry], *, home: Path, policies: Mapping[str, SourcePolicyRecord]
) -> tuple[list[TransferJob], list[str]]:
    """Every transfer document that has been read, and what is unreadable."""
    jobs: list[TransferJob] = []
    notes: list[str] = []
    for entry in entries:
        if entry.about != "transfers":
            continue
        read = _answers_by_maker(entry, TransferDraft, home=home, notes=notes)
        if read:
            jobs.append(
                TransferJob(
                    capture=home / entry.capture,
                    url=entry.url,
                    policy=policies[entry.policy_id],
                    document_class=entry.document_class,
                    captured_at=entry.captured_at,
                    cards=entry.cards,
                    issuer=entry.issuer,
                    first=read[0],
                    second=read[1] if len(read) > 1 else None,
                )
            )
    return jobs, notes
