"""Card facts added without a person, when two separate AI readings of the bank's page agree.

The owner allowed this for card facts on 2026-12-29 (see ``DEVIATIONS.md``). It never says a fact
was checked: every row it writes stays ``UNVERIFIED``, and the log names an automatic actor.

A fact goes in only when all of these hold. Anything else is left out, with the reason.

* Two readers by different makers read the same saved copy of the bank's own page.
* Every quote is on that page, and the number in the fact is the number in the quote.
* Both readers give the same value, with the same limits and conditions.
* The app does not hold a newer value, or one that a person checked.

Some facts are not on a card's own page. A bank's general terms can supply the foreign currency
fee, or the worth of a point: the reader writes them under ``<bank>-all``, and the same two-reader
rule applies to that document. A worth is only used for cards whose page names that kind of point.

Undo puts the seed files back exactly as they were.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
import shutil
import tempfile
import uuid
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from itertools import groupby
from pathlib import Path
from typing import Any, Final, Protocol
from urllib.parse import urlsplit

import yaml
from pydantic import BaseModel, ValidationError

from core.brands import BRAND_IDS, brand_label, names_brand
from core.db import seed_database
from core.models import SpendCategory
from core.yaml_reader import read_yaml
from ingestion.artifacts import ContentAddressedStore
from ingestion.contracts import CuratorRecord, PageKind, SourcePolicyRecord, WatchTarget
from ingestion.countries import MONEY, Country, in_country, other_money
from ingestion.insert_validation import draft_provenance, type_guide
from ingestion.parsing import (
    cashback_point_micro,
    cashback_rate,
    parse_field_value,
    spending_limit,
)
from ingestion.reading_pack import CardDraft, ReadingPack, check_draft, pack_capture, private_output
from ingestion.review import ReviewService
from ingestion.review_rows import SUPPORTED_TABLES, SeedRowSource, flatten_row
from ingestion.review_types import DecisionRequest
from ingestion.staging import CuratorExtraction, ExtractionRecord, InsertRow, stage_capture
from ingestion.storage import FinancialIngestionStore

AUTO_ID: Final = "auto-two-readings"
AUTO_NAME: Final = "Automatic: two AI readings agreed, no person checked"
CONFIDENCE: Final = 0.5
CONDITIONS: Final = "The bank sets conditions for this value; see its page."
_TABLE_ORDER: Final = ("cards", "reward_rules", "point_valuations", "offers")
_DATES: Final = ("valid_from", "valid_to")
_SET_BY_CODE: Final = ("cards", "forex_markup_tax_bp")  # national law; see ``countries``
_OPTIONAL: Final = ("lounge_intl_visits_per_year", "network")
_MAY_BE_MISSING: Final = ("annual_fee_minor", "forex_markup_bp")  # not every bank prints them
_TYPED: Final = ("network",)  # chosen from the page's words, so there is no number to quote
_ALL: Final = "-all"  # "axis-all": said by the bank about all its cards
# Card review sites the owner allows for what a bank does not print. They only fill blanks.
_REVIEW_SITES: Final = {
    "www.pickmycard.in": "PickMyCard",
    "travelwith.cc": "travelwith.cc",
    "frequentmiler.com": "Frequent Miler",
    "www.point.me": "point.me",
}
# Words a reader chooses. They are never compared, and never copied into the app.
_WORDING: Final = ("id", "name", "description", "conditions", "title")

Key = tuple[str, str]


class AutoFactsError(RuntimeError):
    """Nothing was written."""


@dataclass(frozen=True)
class Job:
    """One saved copy of a bank's page, and what one or two readers took from it."""

    capture: Path
    url: str
    policy: SourcePolicyRecord
    document_class: PageKind
    captured_at: datetime
    cards: Mapping[str, str]
    first: CardDraft
    second: CardDraft | None = None
    issuer: str | None = None  # the bank's name as the app writes it
    country: Country = "IN"
    shown_as: Mapping[str, str] = field(default_factory=dict)  # card -> a fuller name to show
    limits_checked: str = ""  # where a limit on its rates was looked for and not found


def _review_site(job: Job) -> str | None:
    return _REVIEW_SITES.get(urlsplit(job.url).hostname or "")


@dataclass
class Result:
    added: list[str] = field(default_factory=list)
    left_out: list[str] = field(default_factory=list)
    apply_id: str | None = None


@dataclass(frozen=True)
class _Read:
    """One row as one reader gave it."""

    row: dict[str, Any]
    records: dict[str, ExtractionRecord]
    insert: InsertRow | None
    borrowed: Mapping[str, str] = field(default_factory=dict)  # path -> the other document
    by: str = ""

    @property
    def flat(self) -> dict[str, Any]:
        return flatten_row(self.row)


@dataclass(frozen=True)
class _Plan:
    job: Job
    key: Key
    row: dict[str, Any]
    records: tuple[ExtractionRecord, ...]
    insert: InsertRow | None
    quoted_by_second: tuple[ExtractionRecord, ...]  # empty when one reader gave the fact
    readers: tuple[str, ...]

    @property
    def name(self) -> str:
        return "/".join(self.key)


class _Signed(Protocol):
    @property
    def drafted_by(self) -> str: ...


def maker_of(draft: _Signed) -> str:
    return re.split(r"[-._]", draft.drafted_by.split(":", 1)[1], maxsplit=1)[0].casefold()


def _put(row: dict[str, Any], path: str, value: Any) -> None:
    *parents, leaf = path.split(".")
    for part in parents:
        nested = row.get(part)
        row[part] = nested = dict(nested) if isinstance(nested, dict) else {}
        row = nested
    row[leaf] = value


def _parse(table: str, record: ExtractionRecord, country: Country = "IN") -> Any:
    path = record.field_path
    guide = type_guide(SUPPORTED_TABLES[table][1], path)
    currency = MONEY[country].currency
    return parse_field_value(path, record.raw_value, expected=guide, currency=currency)


@dataclass(frozen=True)
class _Elsewhere:
    """A card fact found in a document other than the card's page.

    ``value`` is None when that document leaves it in doubt, so nothing more general is used.
    """

    value: Any
    url: str
    disputed: bool = False  # two readings or two documents differ, so the card must wait


def _lookup(elsewhere: Mapping[Key, _Elsewhere], card_id: str) -> dict[str, _Elsewhere]:
    """What other documents say about this card; a line about this very card wins."""
    found: dict[str, _Elsewhere] = {}
    for own in (False, True):
        for (subject, path), fact in elsewhere.items():
            if subject == card_id if own else _covers(subject, card_id):
                found[path] = fact
    return found


def _covers(subject: str, card_id: str) -> bool:
    return subject.endswith(_ALL) and card_id.startswith(subject.removesuffix("all"))


def _elsewhere(
    job: Job,
    extractions: Sequence[CuratorExtraction],
    current: Mapping[Key, dict[str, Any]],
    out: Result,
) -> dict[Key, _Elsewhere]:
    """Card facts given without the card itself, unless two readers gave different values."""
    reads: list[dict[Key, tuple[Any, ExtractionRecord]]] = []
    for extraction in extractions:
        whole = {row.id for row in extraction.inserts if row.table == "cards"}
        found: dict[Key, tuple[Any, ExtractionRecord]] = {}
        for record in extraction.records:
            if record.table != "cards" or record.id in whole or ("cards", record.id) in current:
                continue
            try:
                found[record.id, record.field_path] = (
                    _parse("cards", record, job.country),
                    record,
                )
            except ValueError as error:
                out.left_out.append(f"cards/{record.id} {record.field_path}: {_short(error)}")
        reads.append(found)
    agreed: dict[Key, _Elsewhere] = {}
    for key in sorted({key for found in reads for key in found}):
        given = [found[key] for found in reads if key in found]
        if any(value != given[0][0] for value, _ in given):
            out.left_out.append(f"cards/{key[0]} {key[1]}: the readers disagree")
            agreed[key] = _Elsewhere(None, job.url, disputed=True)
        elif any(_best_case(record) for _, record in given):
            agreed[key] = _Elsewhere(None, job.url)
        else:
            agreed[key] = _Elsewhere(given[0][0], job.url)
    return agreed


def _owner(row: Mapping[str, Any]) -> str:
    """The card a fact is about; an offer added here is always for one card."""
    return str(row.get("card_id") or (row.get("card_ids") or [""])[0])


def _offer_insert(insert: InsertRow) -> InsertRow:
    """What a reader may choose for an offer, with the rest set by code.

    A bank offer never adds up with another one, so a wrong guess can only make a plan dearer.
    """
    chosen = {name: insert.row[name] for name in ("kind", "channels", "categories")}
    fixed = {
        "title": "Offer",
        "card_ids": [insert.row["card_id"]],
        "stacking_class": "bank_offer",
    }
    return insert.model_copy(update={"row": chosen | fixed})


def _read(
    extraction: CuratorExtraction,
    job: Job,
    current: Mapping[Key, dict[str, Any]],
    elsewhere: Mapping[Key, _Elsewhere],
    by: str,
) -> tuple[dict[Key, _Read], list[str]]:
    """Every row one reader gave, with its quoted numbers read by the shared parser."""
    inserts = {(row.table, row.id): row for row in extraction.inserts}
    records: dict[Key, dict[str, ExtractionRecord]] = {key: {} for key in inserts}
    problems: list[str] = []
    for record in extraction.records:
        records.setdefault((record.table, record.id), {})[record.field_path] = record
    rows: dict[Key, _Read] = {}
    for key, found in records.items():
        table, row_id = key
        insert = inserts.get(key)
        if table == "offers" and insert is not None:
            missing = {"kind", "channels", "categories"} - insert.row.keys()
            if missing:
                problems.append(f"{table}/{row_id}: {', '.join(sorted(missing))} is missing")
                continue
            insert = _offer_insert(insert)
        if insert is not None:
            insert = insert.model_copy(update={"row": in_country(table, insert.row, job.country)})
        base = insert.row if insert is not None else current.get(key)
        if base is None:
            if table != "cards":  # a card fact without its card is handled by ``_elsewhere``
                problems.append(f"{table}/{row_id}: this card is not in the app")
            continue
        row = copy.deepcopy(dict(base))
        borrowed: dict[str, str] = {}
        if table == "cards" and insert is not None:
            row.setdefault("network", None)
            row["issuer"] = job.issuer or row.get("issuer")
            for path in _MAY_BE_MISSING:
                row.setdefault(path, None)
            doubts = []
            for path, fact in _lookup(elsewhere, row_id).items():
                if path in found:
                    continue
                if fact.disputed:
                    doubts.append(path)
                elif fact.value is not None:
                    _put(row, path, fact.value)
                    borrowed[path] = fact.url
            if doubts:
                problems.append(f"{table}/{row_id}: two readings differ on {', '.join(doubts)}")
                continue
        try:
            for path, record in found.items():
                value = _parse(table, record, job.country)
                wrong = other_money(record.raw_value, job.country)
                if wrong is not None:
                    raise ValueError(f"{path} is in {wrong}, not this card's currency")
                other = elsewhere.get((row_id, path)) if table == "cards" else None
                if other is not None and other.value not in (None, value):
                    raise ValueError(f"{other.url} says something different about {path}")
                _put(row, path, value)
            limit = found.get("cap.max_points")
            if limit is not None and (spending := spending_limit(limit.raw_value)):
                if (row["earn"]["points"], row["earn"]["per_amount_minor"]) != spending[:2]:
                    raise ValueError("the limit on spending is for another rate")
            row["id"] = row_id
            row["provenance"] = draft_provenance(
                source_url=job.url, today=job.captured_at.date(), curator_id=AUTO_ID
            )
            typed = SUPPORTED_TABLES[table][1].model_validate(row)
        except (ValidationError, ValueError) as error:
            problems.append(f"{table}/{row_id}: {_short(error)}")
            continue
        rows[key] = _Read(typed.model_dump(mode="json"), found, insert, borrowed, by)
    return rows, problems


def _short(error: Exception) -> str:
    if isinstance(error, ValidationError):
        first = error.errors()[0]
        return f"{'.'.join(str(part) for part in first['loc'])}: {first['msg']}"
    return str(error).splitlines()[0]


def _facts(flat: Mapping[str, Any]) -> dict[str, Any]:
    """What must match between readers: everything but wording."""
    facts = {
        path: (sorted(map(str, value)) if isinstance(value, list) else value)
        for path, value in flat.items()
        if path not in _WORDING and not path.startswith("provenance.") and value is not None
    }
    if "issuer" in facts:
        facts["issuer"] = str(facts["issuer"]).casefold()
    return facts


def _is_number(path: str, value: Any) -> bool:
    leaf = path.rsplit(".", 1)[-1]
    return leaf in _DATES or (isinstance(value, int) and not isinstance(value, bool))


_MONEY_MARK: Final = re.compile(r"₹|\$|\b(?:INR|Rs|USD|AED)\b", re.I)


def _best_case(record: ExtractionRecord) -> bool:
    """True when the bank says "up to" this number, so it is not what a customer will get."""
    if record.field_path.startswith("cap.") or record.field_path == "max_discount_minor":
        return False  # "up to INR 500" is the limit itself
    number = re.search(r"\d[\d,.]*", str(record.raw_value))
    if number is None:
        return False
    # "Flights ₹0.5, airmiles up to 0.5 airmiles": a limit in miles is not about an amount of money.
    in_miles = r"(?!\s*air\s*miles?\b)" if _MONEY_MARK.search(str(record.raw_value)) else ""
    return bool(
        re.search(
            r"\b(?:up\s*to|as (?:much|high|many) as)\s*(?:INR|Rs\.?|₹|\$|USD|AED)?\s*"
            + re.escape(number.group())
            + r"(?!\d)"
            + in_miles,
            record.quote,
            re.IGNORECASE,
        )
    )


# A US bank prints a card's earning terms in full on its page, in one paragraph that also says what
# earns nothing. An advertisement for the same rate does not say that.
_EARNS_NOTHING: Final = re.compile(r"\b(?:won['’]t|don['’]t|(?:do|does|will) not) earn\b", re.I)
_NOT_A_LIMIT: Final = re.compile(
    r"\bnot limited to\b|\bwithout limit(?:ation)?\b|\bno (?:limits?|maximum|caps?)\b"
    # When points are counted, not how many.
    r"|\bcharged to the card each billing cycle\b|\bon your monthly credit card statement\b",
    re.I,
)
_A_LIMIT: Final = re.compile(
    r"\b(?:up to|until|first|max(?:imum)?|cap(?:s|ped)?|limit(?:s|ed)?|ceiling|combined|at most"
    r"|exceed(?:s|ing)?|(?:no|not) more than|monthly|quarterly"
    r"|(?:per|each|every|a) (?:[a-z]+ )?(?:day|week|month|quarter|year|cycle|period))\b"
    r"|\bafter (?:the |your |you |that\b|reaching|spending|\$)",
    re.I,
)


# "There's no limit to the amount of points you can earn with this card": all of its rates.
_NO_LIMIT_AT_ALL: Final = re.compile(
    r"\bno (?:limit|cap) (?:to|on) (?:the )?(?:amount of )?(?:points|miles|rewards|cash back)"
    r" (?:you can earn|earned)\b",
    re.I,
)
# "Earn unlimited 3% cash back on dining, plus 1% on the rest": only the first of the two rates.
_UNLIMITED_RATE: Final = re.compile(
    r"\bunlimited \d+(?:\.\d+)?\s*(?:%|X\b|(?=[a-z]))(?:(?!\bunlimited\b).)*?"
    r"(?=\s\d+(?:\.\d+)?\s*(?:%|X\b|(?:[a-z]+ )?(?:points?|miles?)\b)|\bunlimited\b|$)",
    re.I,
)
# A limit on spending or on points, not the days a welcome offer lasts.
_SPENDING_LIMIT: Final = re.compile(
    r"\b(?:up to|first|exceed(?:s|ing)?|(?:no|not) more than|maximum of|limited to|capped at)"
    r" (?:an? |the )?(?:maximum (?:of )?)?"
    r"(?:(?:combined |total )?\$\s?\d|\d[\d,]* (?:points|miles)\b)"
    r"|\bcombined (?:eligible )?(?:purchases|spend)|\bthereafter\b",
    re.I,
)
# "Late payment: up to $41" and "up to $120 in statement credits" are not about earning...
_FEE_OR_CREDIT: Final = re.compile(
    r"\b(?:credits?|fees?|late payment|authorized users?|reimbursed|travel value|question"
    r"|hotel benefit)\b|\$[\d,]+ (?:off|back on)\b|^up to \$\d\d\.?(?: See footnote.*)?$",
    re.I,
)
# ... unless the same line prints a rate.
_A_RATE: Final = re.compile(r"\d\s*(?:%|X\b|(?:[a-z]+ )?(?:points?|miles?)\b)", re.I)


# "5% Cash Back on hotels:" or "How you can use your points:", at the start of a sentence.
_SENTENCE: Final = re.compile(r"(?<=[.)])\s+(?=[A-Z0-9“\"])")
_HEADING: Final = re.compile(r"(?!You\b)([A-Z0-9][^.:$]{0,100}(?:\.\d[^.:$]{0,100})?):")
_ALL_RATES: Final = re.compile(r"\b(?:all|across|overall|altogether|together|any|both)\b", re.I)
_SAYS_LITTLE: Final = frozenset(
    "a an and at back bonu cash categorie category for from in of on or other point purchase rate "
    "reward spend spent the to total with you your".split()
)


def _names(text: str, job: Job) -> set[str]:
    """The words that tell one rate from another: "quarterly" and "quarter" are the same."""
    words = {re.sub(r"(?:ly|s)$", "", word) for word in re.findall(r"[a-z]+", text.casefold())}
    return words - _SAYS_LITTLE - set((job.issuer or "").casefold().split())


def _limits(text: str) -> bool:
    return _A_LIMIT.search(_NOT_A_LIMIT.sub(" ", text)) is not None


def _parts_without_limit(line: str, job: Job) -> list[str]:
    """The parts about one rate each, when every limit clearly belongs to another part.

    A limit belongs to its part only when its own sentence names what that part is about, and
    nothing about all rates or about the part that is to be kept.
    """
    parts: list[tuple[str, list[str]]] = [("", [])]
    for sentence in _SENTENCE.split(line):
        found = _HEADING.match(sentence)
        if found is not None:
            parts.append((found[1], []))
        parts[-1][1].append(sentence)
    limits = [
        (_names(heading, job) if heading[:1].isdigit() else set[str](), sentence)
        for heading, sentences in parts
        for sentence in sentences
        if _limits(sentence)
    ]
    kept = []
    for heading, sentences in parts:
        about = _names(heading, job)
        if not heading[:1].isdigit() or not about:
            continue
        if all(
            (theirs - about) & _names(sentence, job)
            and not about & _names(sentence, job)
            and not _ALL_RATES.search(sentence)
            for theirs, sentence in limits
        ):
            kept.append(" ".join(sentences))
    return kept


def _terms_without_limit(job: Job, pack: ReadingPack) -> tuple[str, ...]:
    """The page's own earning terms, without the parts that a limit is or could be about."""
    if job.limits_checked:
        text = [" ".join(line.split()) for page in pack.pages for line in page.text.splitlines()]
        runs = groupby((line for line in text if line), key=_limits)
        return tuple(" ".join(lines) for limited, lines in runs if not limited)
    if job.country != "US" or job.document_class is not PageKind.CARD_PAGE:
        return ()  # elsewhere the limit is often only in a separate document
    lines = [" ".join(line.split()) for page in pack.pages for line in page.text.splitlines()]
    # The bank says there is none, or this is its terms page and that page names none.
    says_none = any(map(_NO_LIMIT_AT_ALL.search, lines)) or (
        "terms" in urlsplit(job.url).path.casefold() and any(map(_EARNS_NOTHING.search, lines))
    )
    none_at_all = says_none and not any(
        _SPENDING_LIMIT.search(line) and (_A_RATE.search(line) or not _FEE_OR_CREDIT.search(line))
        for line in lines
    )
    found: list[str] = []
    for line in lines:
        if _EARNS_NOTHING.search(line):
            found += _parts_without_limit(line, job) if _limits(line) else [line]
        elif not _limits(line):
            found += [line] if none_at_all else _UNLIMITED_RATE.findall(line)
    return tuple(found)


def _rate_is_in(terms: Sequence[str], one: _Read, two: _Read) -> bool:
    """Each reader took this rate from the same part of the earning terms."""
    quotes = [
        " ".join(read.records["earn.points"].quote.split())
        for read in (one, two)
        if "earn.points" in read.records
    ]
    return len(quotes) == 2 and any(all(quote in line for quote in quotes) for line in terms)


def _unfit(
    key: Key,
    first: _Read,
    second: _Read,
    paths: Iterable[str],
    job: Job,
    *,
    limit_known: bool = False,
) -> str | None:
    """Why this row may not go in although it was read and nothing contradicts it."""
    table, flat = key[0], first.flat
    for path in paths:
        value = flat.get(path)
        if value is None or not _is_number(path, value) or (table, path) == _SET_BY_CODE:
            continue
        if path in first.borrowed and path in second.borrowed:
            continue
        if path not in first.records or path not in second.records:
            return f"{path} has no quote from the page"
        if _best_case(first.records[path]) or _best_case(second.records[path]):
            return f'the bank only says "up to" for {path}'
    if table == "reward_rules" and first.row["earn"]["points"] == 0:
        return None if first.row.get("cap") is None else "a rate of nothing has no limit"
    if table == "reward_rules":
        quotes = " ".join(r.records["earn.points"].quote for r in (first, second))
        if wide := _too_wide(first.row, quotes):
            return wide
    if (
        table == "reward_rules"
        and first.row.get("cap") is None
        and not limit_known
        and job.document_class is not PageKind.TNC_PDF
    ):
        return "the card page states no limit; the terms must be read"
    if table == "offers":
        return _unfit_offer(first, second, job)
    return None


def _too_wide(row: Mapping[str, Any], quote: str) -> str | None:
    """Why the stored rate would cover more spending than the bank's own words do."""
    if row["categories"] == ["other"]:
        return "the app has no kind of spending for this rate"
    only_online = re.search(r"\bonline\b", quote, re.I) and not re.search(
        r"\boffline\b", quote, re.I
    )
    if only_online and "shopping" in row["categories"] and not row.get("channels"):
        return "it is only for online shopping, which the app cannot tell apart"
    for brand in row.get("brands") or ():
        if brand not in BRAND_IDS:
            return f"the app does not know the airline or hotel group {brand}"
        if not names_brand(quote, brand):
            return f"the page does not name {brand_label(brand)} for this rate"
    return None


def _unfit_offer(first: _Read, second: _Read, job: Job) -> str | None:
    row = first.row
    if first.by == second.by:
        return "an offer needs two matching readings"
    for path in ("merchant", "promo_code"):
        if row.get(path) and not (path in first.records and path in second.records):
            return f"{path} has no quote from the page"
    if row["kind"] not in ("instant_discount", "cashback_later"):
        return "only a discount or money back can be added"
    if (row.get("discount_bp") is None) == (row.get("discount_flat_minor") is None):
        return "it needs either a percentage or an amount"
    if (
        row.get("discount_bp") is not None
        and row.get("max_discount_minor") is None
        and job.document_class is not PageKind.TNC_PDF
    ):
        return "the card page states no limit; the terms must be read"
    return None


def _slower(
    key: Key, read: _Read, rows: Mapping[Key, _Read], current: Mapping[Key, dict[str, Any]]
) -> bool:
    """Does this rate pay less than the card's ordinary rate?"""
    if key[0] != "reward_rules":
        return False
    card = ("cards", str(read.row["card_id"]))
    held = rows[card].row if card in rows else current.get(card)
    if held is None:
        return False
    rate, base = read.row["earn"], held["base_earn"]
    if rate["currency"] != base["currency"]:
        return False
    return bool(
        rate["points"] * base["per_amount_minor"] < base["points"] * rate["per_amount_minor"]
    )


def _abroad(row: Mapping[str, Any]) -> bool:
    return "pos_abroad" in (row.get("channels") or ()) or "forex_general" in row["categories"]


def _disagreement(first: Mapping[str, Any], second: Mapping[str, Any]) -> list[str]:
    return sorted(p for p in first.keys() | second.keys() if first.get(p) != second.get(p))


def _scope(row: Mapping[str, Any]) -> tuple[set[str], set[str] | None, set[str] | None]:
    channels, currencies = row.get("channels"), row.get("currencies")
    return (
        set(row["categories"]),
        None if channels is None else set(channels),
        None if currencies is None else set(currencies),
    )


def _overlap(one: Mapping[str, Any], two: Mapping[str, Any]) -> bool:
    """Could one payment match both rates, with nothing saying which of them counts?"""
    if one["card_id"] != two["card_id"]:
        return False
    ours, theirs = one.get("brands"), two.get("brands")
    if ours and theirs and not set(ours) & set(theirs):
        return False
    if bool(ours) != bool(theirs):
        # A partner's own rate on top of a general one: the better rate counts, as printed.
        partner, general = (one["earn"], two["earn"]) if ours else (two["earn"], one["earn"])
        if (
            partner["points"] * general["per_amount_minor"]
            >= general["points"] * partner["per_amount_minor"]
        ):
            return False
    (cat1, chan1, cur1), (cat2, chan2, cur2) = _scope(one), _scope(two)
    return bool(
        cat1 & cat2
        and (chan1 is None or chan2 is None or chan1 & chan2)
        and (cur1 is None or cur2 is None or cur1 & cur2)
    )


_CHANNEL_WORDS: Final = {
    "direct_airline": "direct with the airline",
    "direct_hotel": "direct with the hotel",
    "direct_car_rental": "direct with the car company",
    "ota_generic": "on a booking site",
    "bank_portal": "on the bank's travel site",
    "pos_abroad": "abroad",
    "pos_domestic": "in shops at home",
}


def _describe(row: Mapping[str, Any]) -> str:
    """A rate in words, built from the stored numbers so that it can never differ from them."""
    earn, cap = row["earn"], row.get("cap")
    major, minor = divmod(earn["per_amount_minor"], 100)
    amount = f"{major:,}" + (f".{minor:02d}" if minor else "")
    text = f"{earn['points']} points per {earn['currency']} {amount} on "
    if earn["points"] == 0:
        text = "No points on "
    if set(row["categories"]) == set(SpendCategory):
        text += "all spending"
    else:
        text += ", ".join(name.replace("_", " ") for name in row["categories"])
    if row.get("brands"):
        text += " with " + " or ".join(brand_label(name) for name in row["brands"])
    if row.get("channels"):
        text += " paid " + " or ".join(_CHANNEL_WORDS[name] for name in row["channels"])
    if cap:
        text += f", up to {cap['max_points']:,} points a {cap['period'].replace('_', ' ')}"
    return text


def _money(minor: int, currency: str) -> str:
    major, rest = divmod(minor, 100)
    return f"{currency} {major:,}" + (f".{rest:02d}" if rest else "")


def _offer_title(row: Mapping[str, Any]) -> str:
    """An offer in words, built from the stored numbers so that it can never differ from them."""
    if row.get("discount_bp") is not None:
        whole, rest = divmod(row["discount_bp"], 100)
        size = f"{whole}" + (f".{rest:02d}".rstrip("0") if rest else "") + "%"
    else:
        size = _money(row["discount_flat_minor"], row["currency"])
    text = f"{size} {'back' if row['kind'] == 'cashback_later' else 'off'} at {row['merchant']}"
    if row.get("max_discount_minor") is not None:
        text += f", at most {_money(row['max_discount_minor'], row['currency'])}"
    return text


def _label(
    job: Job,
    now: datetime,
    typed_in: Sequence[str],
    borrowed: Mapping[str, str] | None = None,
    *,
    readers: Sequence[str],
) -> dict[str, Any]:
    how = (
        "two separate AI readings of the bank's own page agreed"
        if len(readers) > 1
        else "from one AI reading of the bank's own page"
    )
    site = _review_site(job)
    if site is not None:
        how = f"from {site}, a card review site, not the bank"
    note = f"Added automatically on {now.date().isoformat()}: {how}. Not checked by a person."
    if borrowed:
        where = "; ".join(f"{path} from {url}" for path, url in sorted(borrowed.items()))
        note += f" Also read in the bank's other terms: {where}."
    if typed_in:
        note += f" Not quoted from the page: {', '.join(typed_in)}."
    return {
        "source_url": job.url,
        "source_type": "crawl_draft"
        if site is not None
        else "tnc_pdf"
        if job.document_class is PageKind.TNC_PDF
        else "official_page",
        "last_verified": job.captured_at.date().isoformat(),
        "verified_by": "UNVERIFIED",
        "needs_verification": True,
        "confidence": CONFIDENCE,
        "notes": note,
    }


_NO_LIMIT_NOTE: Final = " The earning terms printed on the page give no limit for this rate."
_NO_FEE_NOTE: Final = (
    " Its fee on payments abroad was not found, so the app does not use it for those."
)
_NO_YEARLY_FEE_NOTE: Final = " Its yearly fee was not found."
_NO_WORTH_NOTE: Final = (
    " No worth for its points was found, so the app counts them as worth nothing."
)


def _finish(
    job: Job,
    key: Key,
    read: _Read,
    now: datetime,
    *,
    readers: Sequence[str],
    no_limit: bool = False,
) -> dict[str, Any]:
    """The row as the app will hold it: agreed facts, our own wording and the honest label."""
    table, row = key[0], copy.deepcopy(read.row)
    if table == "cards":
        row["name"] = job.shown_as.get(key[1], job.cards[key[1]])
    if table == "reward_rules":
        row["description"] = _describe(row)
    if table == "offers":
        row["title"] = _offer_title(row)
    if table == "point_valuations" and row.get("conditions"):
        row["conditions"] = CONDITIONS
    typed_in = [
        path
        for path, value in read.flat.items()
        if value is not None
        and path not in read.records
        and path not in read.borrowed
        and path not in (*_WORDING, "card_id")
        and not path.startswith("provenance.")
    ]
    row["provenance"] = _label(
        job, now, sorted(typed_in) if read.insert else [], read.borrowed, readers=readers
    )
    if table == "cards" and row.get("forex_markup_bp") is None:
        row["provenance"]["notes"] += _NO_FEE_NOTE
    if table == "cards" and row.get("annual_fee_minor") is None:
        row["provenance"]["notes"] += _NO_YEARLY_FEE_NOTE
    if no_limit and job.limits_checked:
        row["provenance"]["notes"] += f" No limit was found for this rate: {job.limits_checked}."
    elif no_limit:
        row["provenance"]["notes"] += _NO_LIMIT_NOTE
    return row


def _narrowed(one: _Read, two: _Read) -> tuple[_Read, _Read]:
    """Both rows with only the kinds of spending that both readers named for the rate."""
    shared = [name for name in one.row["categories"] if name in two.row["categories"]]
    if not shared:
        return one, two
    return (
        replace(one, row={**one.row, "categories": shared}),
        replace(two, row={**two.row, "categories": shared}),
    )


def _limited(one: _Read, two: _Read) -> tuple[_Read, _Read]:
    """When only one reader saw the limit on the same rate, that reading is the one to use."""
    if (one.row.get("cap") is None) == (two.row.get("cap") is None):
        return one, two
    bare = [
        {path: value for path, value in _facts(read.flat).items() if not path.startswith("cap.")}
        for read in (one, two)
    ]
    if bare[0] != bare[1]:
        return one, two
    full = two if one.row.get("cap") is None else one
    return full, full


def _cautious(one: _Read, two: _Read) -> _Read:
    """A condition that either reader saw is mentioned."""
    conditions = one.row.get("conditions") or two.row.get("conditions")
    return replace(one, row={**one.row, "conditions": conditions})


def _match(first: dict[Key, _Read], second: dict[Key, _Read]) -> list[tuple[Key, _Read, _Read]]:
    """Pair the readers' rows: by id, or by the same facts when they chose different ids.

    A row that only one reader gave is paired with itself.
    """
    pairs: list[tuple[Key, _Read, _Read]] = []
    spare = dict(second)
    for key, read in first.items():
        table, found = key[0], None
        for other in (key, *(k for k in spare if k != key)):
            if other not in spare or other[0] != table:
                continue
            one, two = read, spare[other]
            if table == "reward_rules":
                one, two = _limited(*_narrowed(one, two))
            same = _facts(one.flat) == _facts(two.flat)
            if same or (other == key and found is None):
                found = (other, one, two)
            if same or table == "cards":
                break
        if found is not None:
            other, one, two = found
            del spare[other]
            pairs.append((key, _cautious(one, two) if table == "point_valuations" else one, two))
        else:
            pairs.append((key, read, read))
    return pairs + [(key, read, read) for key, read in spare.items()]


def draft_problems(
    draft: CardDraft, pack: ReadingPack
) -> tuple[CuratorExtraction | None, list[str]]:
    """What is wrong with one reader's answer before it is compared with anything."""
    check = check_draft(draft, pack=pack, curator_id=AUTO_ID)
    if check.extraction is None:
        return None, list(check.problems)
    problems = _unknown_multiple(check.extraction)
    return (None if problems else check.extraction), problems


def _filled(one: CuratorExtraction, two: CuratorExtraction) -> CuratorExtraction:
    """One reader's answer with the quoted facts about its new cards that only the other gave."""
    cards = {row.id for row in one.inserts if row.table == "cards"}
    cards &= {row.id for row in two.inserts if row.table == "cards"}
    held = {(record.id, record.field_path) for record in one.records if record.table == "cards"}
    more = tuple(
        record
        for record in two.records
        if record.table == "cards"
        and record.id in cards
        and (record.id, record.field_path) not in held
    )
    return one.model_copy(update={"records": (*one.records, *more)})


def _checked(job: Job, out: Result) -> tuple[list[tuple[str, CuratorExtraction]], tuple[str, ...]]:
    """Each reader's answer whose every quote is on the page.

    With them, the paragraphs that show a higher rate has no limit.
    """
    where = job.capture.name
    drafts = [job.first]
    if job.second is not None and maker_of(job.first) != maker_of(job.second):
        drafts.append(job.second)
    pack = pack_capture(
        job.capture, policy=job.policy, document_class=job.document_class, cards=job.cards
    )
    answers: list[tuple[str, CuratorExtraction]] = []
    for draft in drafts:
        extraction, problems = draft_problems(draft, pack)
        if extraction is not None:
            answers.append((draft.drafted_by, extraction))
        out.left_out += [f"{where} ({draft.drafted_by}): {text}" for text in problems]
    if len(answers) == 2:
        (who, one), (other, two) = answers
        answers = [(who, _filled(one, two)), (other, _filled(two, one))]
    return answers, _terms_without_limit(job, pack)


def _agree(
    job: Job,
    answers: Sequence[tuple[str, CuratorExtraction]],
    terms: Sequence[str],
    current: Mapping[Key, dict[str, Any]],
    elsewhere: Mapping[Key, _Elsewhere],
    now: datetime,
    out: Result,
) -> list[_Plan]:
    where = job.capture.name
    reads: list[dict[Key, _Read]] = []
    for who, answer in answers:
        rows, problems = _read(answer, job, current, elsewhere, who)
        out.left_out += [f"{where} ({who}): {text}" for text in problems]
        reads.append(rows)
    pairs = _match(reads[0], reads[1] if len(reads) > 1 else {})
    given = {key: one for key, one, _ in pairs}
    plans = []
    for key, one, two in pairs:
        plan = _plan(
            job,
            key,
            one,
            two,
            current.get(key),
            now,
            out,
            # A rate below the ordinary one can only lower what the app promises.
            slower=_slower(key, one, given, current),
            no_limit=_rate_is_in(terms, one, two),
        )
        if plan is not None:
            plans.append(plan)
    # Without its lower rate abroad a new card would look better on a trip than it is.
    agreed = {str(plan.row["card_id"]) for plan in plans if _is_slow_abroad(plan, given, current)}
    waiting = {
        str(read.row["card_id"])
        for rows in reads
        for key, read in rows.items()
        if _slower(key, read, given, current) and _abroad(read.row)
    } - agreed
    for card_id in sorted(waiting):
        if ("cards", card_id) in current:
            continue
        out.left_out.append(f"cards/{card_id}: it earns less abroad, and that rate is not in")
        plans = [plan for plan in plans if card_id not in (plan.key[1], plan.row.get("card_id"))]
    return plans


def _is_slow_abroad(
    plan: _Plan, rows: Mapping[Key, _Read], current: Mapping[Key, dict[str, Any]]
) -> bool:
    if plan.key[0] != "reward_rules" or not _abroad(plan.row):
        return False
    return _slower(plan.key, _Read(plan.row, {}, None, {}), rows, current)


def _readers(one: _Read, two: _Read) -> tuple[str, ...]:
    return tuple(dict.fromkeys((one.by, two.by)))


def _plan(
    job: Job,
    key: Key,
    one: _Read,
    two: _Read,
    held: dict[str, Any] | None,
    now: datetime,
    out: Result,
    *,
    slower: bool = False,
    no_limit: bool = False,
) -> _Plan | None:
    name = "/".join(key)
    differing = _disagreement(_facts(one.flat), _facts(two.flat))
    if held is not None:
        return _plan_update(job, key, one, two, held, differing, now, out, no_limit=no_limit)
    optional = [path for path in differing if key[0] == "cards" and path in _OPTIONAL]
    if len(optional) < len(differing):
        out.left_out.append(f"{name}: the readers disagree on {', '.join(differing)}")
        return None
    insert = one.insert
    if insert is None:
        out.left_out.append(f"{name}: this card is not in the app")
        return None
    row, records = copy.deepcopy(one.row), dict(one.records)
    typed = copy.deepcopy(insert.row)
    if key[0] == "reward_rules":
        typed["categories"] = row["categories"]
    for path in _OPTIONAL if key[0] == "cards" else ():
        reason = "the readers disagree" if path in optional else None
        if reason is None and row.get(path) is not None:
            reason = _unfit(key, one, two, [path], job)
            quoted = all(path in read.records or path in read.borrowed for read in (one, two))
            if reason is None and not quoted and path not in _TYPED:
                reason = "it has no quote from the page"
        if reason is not None:
            out.left_out.append(f"{name} {path}: {reason}")
            row[path] = None
            records.pop(path, None)
            typed.pop(path, None)
    if key[0] == "cards":
        typed |= {"network": row["network"], "issuer": row["issuer"]}
        typed |= {path: None for path in _MAY_BE_MISSING if row[path] is None}
        for path in one.borrowed:
            _put(typed, path, one.flat[path])
    read = _Read(row, records, insert.model_copy(update={"row": typed}), one.borrowed, one.by)
    reason = _unfit(key, read, two, read.flat, job, limit_known=slower or no_limit)
    if reason is None and key[0] == "offers" and row["valid_to"] < now.date().isoformat():
        reason = "it has ended"
    if reason is not None:
        out.left_out.append(f"{name}: {reason}")
        return None
    no_limit = no_limit and key[0] == "reward_rules" and row.get("cap") is None
    readers = _readers(one, two)
    final = _finish(job, key, read, now, readers=readers, no_limit=no_limit)
    wording = {k: final[k] for k in ("name", "description", "conditions", "title") if final.get(k)}
    for path in wording:
        records.pop(path, None)
    insert = insert.model_copy(update={"row": {**typed, **wording}})
    second = tuple(two.records.values()) if len(readers) > 1 else ()
    return _Plan(job, key, final, tuple(records.values()), insert, second, readers)


def _plan_update(
    job: Job,
    key: Key,
    one: _Read,
    two: _Read,
    held: dict[str, Any],
    differing: Sequence[str],
    now: datetime,
    out: Result,
    *,
    no_limit: bool = False,
) -> _Plan | None:
    """Change only the quoted numbers that no reader contradicts; everything else stays."""
    name, before = "/".join(key), flatten_row(held)
    if key[0] != "cards":
        typed = [
            path
            for path in _disagreement(_facts(one.flat), _facts(before))
            if path not in one.records
        ]
        if differing or typed:
            why = f"the readers disagree on {', '.join(differing)}" if differing else ""
            out.left_out.append(
                f"{name}: {why or 'it covers something else in the app: ' + ', '.join(typed)}"
            )
            return None
    changed: dict[str, ExtractionRecord] = {}
    site = _review_site(job)
    for path in sorted(one.records.keys() | two.records.keys()):
        if path in _WORDING:
            continue
        if path not in one.records or path not in two.records or path in differing:
            out.left_out.append(f"{name} {path}: the readers disagree")
        elif one.flat.get(path) != before.get(path):
            if site is not None and before.get(path) is not None:
                out.left_out.append(f"{name} {path}: {site} only fills blanks")
                continue
            reason = _unfit(key, one, two, [path], job, limit_known=no_limit)
            if reason is not None:
                out.left_out.append(f"{name} {path}: {reason}")
            else:
                changed[path] = one.records[path]
    if not changed:
        return None
    label = held["provenance"]
    if not label["needs_verification"]:
        out.left_out.append(f"{name}: a person checked this, so it is not replaced")
        return None
    if date.fromisoformat(label["last_verified"]) > job.captured_at.date():
        out.left_out.append(f"{name}: the app has newer facts than this copy of the page")
        return None
    row = copy.deepcopy(held)
    for path in changed:
        _put(row, path, one.flat[path])
    if key[0] == "reward_rules":
        row["description"] = _describe(row)
    if key[0] == "offers":
        row["title"] = _offer_title(row)
    readers = _readers(one, two)
    if site is not None:  # the card stays the bank's; only the filled blanks are the site's
        notes = str(label["notes"] or "")
        if "forex_markup_bp" in changed:
            notes = notes.replace(_NO_FEE_NOTE, "")
        filled = f" Not checked: {', '.join(changed)} from {site}, not the bank: {job.url}."
        row["provenance"] = {**label, "notes": (notes + filled).strip()}
        return _Plan(job, key, row, tuple(changed.values()), None, (), readers)
    row["provenance"] = _label(job, now, [], readers=readers)
    row["provenance"]["notes"] += f" Changed: {', '.join(changed)}. The rest is older."
    if no_limit and key[0] == "reward_rules" and row.get("cap") is None:
        row["provenance"]["notes"] += _NO_LIMIT_NOTE
    quoted = tuple(two.records[path] for path in changed) if len(readers) > 1 else ()
    return _Plan(job, key, row, tuple(changed.values()), None, quoted, readers)


_ONE_TIMES = re.compile(
    r"(?<!\d)1\s*X\s*(?:=|:|-|is|means)?\s*(?:1\s+)?(?:\w+\s+)?(?:points?|miles?|coins?)\s+"
    r"(?:is given\s+)?(?:per|for every|for each|on every)\b"
    # Banks in the US print "3X points" and explain it as "1 point per $1".
    r"|(?<![\d.])1\s+(?:\w+\s+)?(?:point|mile)s?\s+(?:per|for every|for each)\s+"
    r"(?:(?:US)?\$1(?![\d.,]*\d)|dollar\b)"
    # "2X miles per dollar" and "7X Example Bonus Points for each dollar" need no explaining.
    r"|\d\s?X\s+(?:[^\W\d]+\s+){0,4}?(?:points?|miles?)\s+(?:per|for every|for each)\s+"
    r"(?:(?:US)?\$1(?![\d.,]*\d)|dollar\b)",
    re.IGNORECASE,
)


def _is_multiple(raw: str, quote: str) -> bool:
    """ "3X", or a "3" typed for a rate that the bank prints only as "3X"."""
    number = re.match(r"\d+", raw)
    if number is None:
        return False
    printed = re.search(rf"(?<!\d){number.group()}\s?X\b", quote, re.IGNORECASE)
    alone = re.search(rf"(?<![\d.,]){number.group()}(?![\d.,]*\d)(?!\s?[xX]\b)", quote)
    return raw[-1] in "xX" or (printed is not None and alone is None)


def _unknown_multiple(extraction: CuratorExtraction) -> list[str]:
    """Rates written "3X" whose amount is not quoted from the line that says what 1X is."""
    amounts = {
        (r.table, r.id, r.field_path.rsplit(".", 1)[0]): " ".join(r.quote.split())
        for r in extraction.records
        if r.field_path.endswith("earn.per_amount_minor")
    }
    return [
        f"{r.table}/{r.id}: quote the amount from the line that says what 1X is"
        for r in extraction.records
        if r.field_path.endswith("earn.points")
        and _is_multiple(str(r.raw_value).strip(), r.quote)
        and not _ONE_TIMES.search(amounts.get((r.table, r.id, r.field_path.rsplit(".", 1)[0]), ""))
    ]


def unreadable_values(extraction: CuratorExtraction, country: Country) -> list[str]:
    """Values copied from the page that no number can be made of, for the reader to copy again."""
    problems = []
    for record in extraction.records:
        try:
            _parse(record.table, record, country)
        except ValueError as error:
            problems.append(f"{record.table}/{record.id}: {record.field_path}: {_short(error)}")
    return problems


def _is_cash(records: Iterable[ExtractionRecord]) -> bool:
    return any(
        record.field_path.endswith("earn.points") and cashback_rate(record.raw_value) is not None
        for record in records
    )


def _quotes(records: Iterable[ExtractionRecord], path: str) -> str:
    return " ".join(
        " ".join(record.quote.split()).casefold() for record in records if record.field_path == path
    )


def _moved(plan: _Plan, row_id: str, row: dict[str, Any]) -> _Plan:
    """The same agreed evidence, written as the worth of one card's points."""

    def retag(records: Iterable[ExtractionRecord]) -> tuple[ExtractionRecord, ...]:
        update = {
            "table": "point_valuations",
            "id": row_id,
            "field_path": "value_micro_major_per_point",
        }
        return tuple(record.model_copy(update=update) for record in records)

    typed = {key: row[key] for key in ("card_id", "currency", "path", "conditions") if row.get(key)}
    insert = InsertRow(table="point_valuations", id=row_id, row=typed)
    records, second = retag(plan.records), retag(plan.quoted_by_second)
    key = ("point_valuations", row_id)
    return _Plan(plan.job, key, row, records, insert, second, plan.readers)


def _with_worths(
    plans: Sequence[_Plan], current: Mapping[Key, dict[str, Any]], now: datetime, out: Result
) -> list[_Plan]:
    """Give each new card the worth of its points when its own page did not state one.

    Cashback is worth its amount in money. A worth the bank states for all its cards is used
    only when a quote of the card's rate names that kind of point.
    """
    general = [p for p in plans if str(p.row.get("card_id", "")).endswith(_ALL)]
    kept = [plan for plan in plans if plan not in general]
    cards = [plan for plan in kept if plan.key[0] == "cards" and plan.insert is not None]
    cash = {plan.key[1] for plan in cards if _is_cash(plan.records)}
    cash |= {
        row["card_id"]
        for (table, _), row in current.items()
        if table == "point_valuations" and row["path"] == "cashback"
    }
    final: list[_Plan] = []
    for plan in kept:
        table, card_id = plan.key[0], plan.row.get("card_id")
        if table == "reward_rules" and plan.insert is not None:
            limit = [
                r
                for r in plan.records
                if r.field_path == "cap.max_points" and not spending_limit(r.raw_value)
            ]
            in_money = any(
                re.search(MONEY[plan.job.country].marks, str(r.raw_value).casefold()) for r in limit
            )
            if _is_cash(plan.records) != (card_id in cash) or (
                limit and in_money != _is_cash(plan.records)
            ):
                out.left_out.append(f"{plan.name}: points and cashback are mixed")
                continue
        if table == "point_valuations" and card_id in cash and plan.row["path"] != "cashback":
            out.left_out.append(f"{plan.name}: this card pays cashback, not points")
            continue
        final.append(plan)
    valued = {plan.row["card_id"] for plan in final if plan.key[0] == "point_valuations"}
    for card in cards:
        card_id = card.key[1]
        if card_id in valued:
            continue
        if card_id in cash:
            money = MONEY[card.job.country]
            row = {
                "id": f"{card_id}-cashback-val",
                "card_id": card_id,
                "path": "cashback",
                "value_micro_major_per_point": cashback_point_micro(money.currency),
                "currency": money.currency,
                "min_points": None,
                "conditions": f"Cashback is stored as points of one {money.cashback_point} each.",
                "provenance": _label(card.job, now, [], readers=card.readers),
            }
            source = replace(
                card,
                records=tuple(r for r in card.records if r.field_path == "base_earn.points"),
                quoted_by_second=tuple(
                    r for r in card.quoted_by_second if r.field_path == "base_earn.points"
                ),
            )
            final.append(_moved(source, str(row["id"]), row))
            continue
        for plan in general:
            subject = str(plan.row["card_id"])
            kind = " ".join(plan.job.cards[subject].split()).casefold()
            if not _covers(subject, card_id) or not any(
                kind in _quotes(side, "base_earn.points")
                for side in (card.records, card.quoted_by_second)
                if side
            ):
                continue
            row_id = card_id + plan.key[1].removeprefix(subject)
            row = {**copy.deepcopy(plan.row), "id": row_id, "card_id": card_id}
            final.append(_moved(plan, row_id, row))
    return final


def _same_offer(one: Mapping[str, Any], two: Mapping[str, Any]) -> bool:
    """Could both be the same discount, so that a plan would show it twice?"""
    return bool(
        one["merchant"].casefold() == two["merchant"].casefold()
        and (two["card_ids"] is None or set(one["card_ids"]) & set(two["card_ids"]))
        and set(one["categories"]) & set(two["categories"])
        and set(one["channels"]) & set(two["channels"])
    )


def _without_clashes(
    plans: Sequence[_Plan], current: Mapping[Key, dict[str, Any]], out: Result
) -> list[_Plan]:
    """Drop facts that two pages, or the app and a page, state differently."""
    kept: list[_Plan] = []
    dropped: set[Key] = set()
    for plan in plans:
        twin = next((other for other in kept if other.key == plan.key), None)
        if twin is None:
            kept.append(plan)
        elif _facts(flatten_row(twin.row)) != _facts(flatten_row(plan.row)):
            dropped.add(plan.key)
            out.left_out.append(f"{plan.name}: two of the bank's pages say different things")
    kept = [plan for plan in kept if plan.key not in dropped]

    final: list[_Plan] = []
    for plan in kept:
        table, row = plan.key[0], plan.row
        others = {key: held for key, held in current.items() if key[0] == table}
        others |= {other.key: other.row for other in kept if other.key[0] == table}
        others.pop(plan.key, None)
        clash = None
        if table == "reward_rules" and plan.insert is not None:
            clash = next((key[1] for key, r in others.items() if _overlap(row, r)), None)
        elif table == "point_valuations" and plan.insert is not None:
            same = (row["card_id"], row["path"])
            clash = next(
                (key[1] for key, r in others.items() if (r["card_id"], r["path"]) == same), None
            )
        elif table == "offers" and plan.insert is not None:
            clash = next((key[1] for key, r in others.items() if _same_offer(row, r)), None)
        if clash is not None:
            out.left_out.append(f"{plan.name}: it overlaps {clash}")
            continue
        final.append(plan)
    final.sort(key=lambda plan: (_TABLE_ORDER.index(plan.key[0]), plan.key[1]))
    return _usable(final, current, out)


def _usable(
    plans: Sequence[_Plan], current: Mapping[Key, dict[str, Any]], out: Result
) -> list[_Plan]:
    """Keep other facts only with their card, and say so when a new card's points have no worth."""
    valued = {plan.row["card_id"] for plan in plans if plan.key[0] == "point_valuations"}
    cards = {key[1] for key in current if key[0] == "cards"}
    kept: list[_Plan] = []
    for plan in plans:
        table, row_id = plan.key
        if table == "cards" and row_id not in cards:
            cards.add(row_id)
            label = plan.row["provenance"]
            if row_id not in valued and _NO_WORTH_NOTE not in label["notes"]:
                label = {**label, "notes": label["notes"] + _NO_WORTH_NOTE}
                plan = replace(plan, row={**plan.row, "provenance": label})
        elif table != "cards" and _owner(plan.row) not in cards:
            out.left_out.append(f"{plan.name}: its card is not in the app")
            continue
        kept.append(plan)
    return kept


def _record(
    plan: _Plan,
    *,
    run_id: str,
    store: FinancialIngestionStore,
    artifacts: ContentAddressedStore,
    seeds_dir: Path,
    now: Callable[[], datetime],
) -> None:
    """Put one fact through the same evidence checks and decision log a person's review uses."""
    job, (table, row_id) = plan.job, plan.key
    source = _review_site(job) or "the bank's own page"
    stamp = hashlib.sha256(job.policy.model_dump_json().encode()).hexdigest()[:8]
    policy = job.policy.model_copy(update={"policy_id": f"{job.policy.policy_id}-{stamp}"})
    target = WatchTarget(
        target_id=f"auto:{run_id}:{table}:{row_id}",
        canonical_url=job.url,
        source_policy_id=policy.policy_id,
        target_fact_ids=(f"{table}:{row_id}",),
        page_kind=PageKind.MANUAL_CAPTURE,
        check_frequency_days=365,
        preferred_backend="manual",
        manual_only=True,
    )
    outcome = stage_capture(
        store=store,
        artifacts=artifacts,
        seeds_dir=seeds_dir,
        capture_path=job.capture,
        policy=policy,
        target=target,
        extraction=CuratorExtraction(
            schema_version="tripwise.curator-extraction/v1",
            curator_id=AUTO_ID,
            drafted_by=plan.readers[0],
            change_summary=f"Read by {' and '.join(plan.readers)}",
            records=plan.records,
            inserts=(plan.insert,) if plan.insert else (),
        ),
        document_class=job.document_class,
        captured_at=job.captured_at,
        now=now,
    )
    if outcome.status != "staged" or len(outcome.proposals) != 1:
        raise AutoFactsError("; ".join(item.message for item in outcome.refusals) or "not staged")
    proposal = outcome.proposals[0]
    service = ReviewService(
        store=store, artifacts=artifacts, rows=SeedRowSource(seeds_dir), now=now
    )
    service.decide(
        DecisionRequest(
            proposal_id=proposal.proposal_id,
            action="approve",
            reason=(f"Read by AI from {source}; no person checked this fact."),
            expected_version=proposal.version,
            client_event_id=uuid.uuid4().hex,
            curator_confidence=CONFIDENCE,
        ),
        curator_id=AUTO_ID,
    )
    stored = store.get_proposal(proposal.proposal_id)
    want = _facts(flatten_row(plan.row))
    if stored is None or _facts(flatten_row(stored.proposed_row)) != want:
        raise AutoFactsError("the checked fact is not the fact that was read")


def _yaml_row(row: Mapping[str, Any]) -> str:
    shown = copy.deepcopy(dict(row))
    for holder, name in ((shown, "valid_from"), (shown, "valid_to")):
        if holder.get(name):
            holder[name] = date.fromisoformat(holder[name])
    shown["provenance"]["last_verified"] = date.fromisoformat(shown["provenance"]["last_verified"])
    return yaml.safe_dump([shown], sort_keys=False, allow_unicode=True, width=100)


def _write_row(text: str, row: Mapping[str, Any]) -> str:
    """Add the row at the end, or replace just its own lines; no other line changes."""
    lines = text.splitlines(keepends=True)
    head = re.compile(rf"- id: ['\"]?{re.escape(row['id'])}['\"]?\s*(#.*)?$")
    start = next((i for i, line in enumerate(lines) if head.match(line.rstrip("\n"))), None)
    if start is None:
        return text.rstrip("\n") + "\n" + _yaml_row(row)
    end = next((i for i in range(start + 1, len(lines)) if lines[i][:1] == "-"), len(lines))
    while end > start + 1 and (not lines[end - 1].strip() or lines[end - 1].startswith("#")):
        end -= 1
    return "".join(lines[:start]) + _yaml_row(row) + "".join(lines[end:])


def _now_worth_something(
    plans: Sequence[_Plan], current: Mapping[Key, dict[str, Any]]
) -> list[dict[str, Any]]:
    """Cards whose points just got a worth, without the note that none was found."""
    held = dict(current) | {plan.key: plan.row for plan in plans}
    rows = []
    valued = (plan.row["card_id"] for plan in plans if plan.key[0] == "point_valuations")
    for card in dict.fromkeys(valued):
        row = copy.deepcopy(held["cards", card])
        notes = str(row["provenance"]["notes"] or "")
        if _NO_WORTH_NOTE in notes:
            row["provenance"]["notes"] = notes.replace(_NO_WORTH_NOTE, "")
            rows.append(row)
    return rows


def _new_files(
    seeds_dir: Path, plans: Sequence[_Plan], renoted: Sequence[dict[str, Any]] = ()
) -> dict[str, bytes]:
    """The changed seed files, proved to change only these rows and to load."""
    files: dict[str, bytes] = {}
    tables = [plan.key[0] for plan in plans] + ["cards" for _ in renoted]
    for table in dict.fromkeys(tables):
        name, model = SUPPORTED_TABLES[table]
        before = (seeds_dir / name).read_text(encoding="utf-8")
        text, rows = before, [plan.row for plan in plans if plan.key[0] == table]
        rows += renoted if table == "cards" else []
        for row in rows:
            text = _write_row(text, row)
        expected = {str(row["id"]): row for row in _typed(before, model)}
        expected |= {str(row["id"]): model.model_validate(row).model_dump() for row in rows}
        if {str(row["id"]): row for row in _typed(text, model)} != expected:
            raise AutoFactsError(f"writing {name} would change other rows")
        files[name] = text.encode("utf-8")
    with tempfile.TemporaryDirectory(prefix="tripwise-facts-") as scratch:
        copied = Path(scratch) / "seeds"
        shutil.copytree(seeds_dir, copied)
        for name, body in files.items():
            (copied / name).write_bytes(body)
        try:
            seed_database(copied, Path(scratch) / "check.db")
        except Exception as error:
            raise AutoFactsError(f"the app cannot load the new facts: {error}") from error
    return files


def _typed(text: str, model: type[BaseModel]) -> list[dict[str, Any]]:
    return [model.model_validate(row).model_dump() for row in read_yaml(text)]


def _replace(path: Path, body: bytes) -> None:
    beside = path.with_name(f".{path.name}.{uuid.uuid4().hex}")
    try:
        beside.write_bytes(body)
        beside.replace(path)
    finally:
        beside.unlink(missing_ok=True)


def _log(data_dir: Path, entry: Mapping[str, Any]) -> None:
    with (data_dir / "history.jsonl").open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n")


def add_facts(
    jobs: Sequence[Job], *, seeds_dir: Path, data_dir: Path, now: Callable[[], datetime]
) -> Result:
    """Add every fact that passes every check. Files are written once, at the end."""
    private_output(str(data_dir / "history.jsonl"))  # quotes are bank text: never in a checkout
    data_dir.mkdir(parents=True, exist_ok=True)
    out, run_id = Result(), uuid.uuid4().hex[:12]
    rows = SeedRowSource(seeds_dir)
    current = {(table, row["id"]): row for table in _TABLE_ORDER for row in rows.table_rows(table)}
    started = {name: (seeds_dir / name).read_bytes() for name, _ in SUPPORTED_TABLES.values()}
    checked = [(job, *_checked(job, out)) for job in jobs]
    answers = [(job, found, terms) for job, found, terms in checked if found]
    elsewhere: dict[Key, _Elsewhere] = {}
    for job, found, _ in answers:
        for key, fact in _elsewhere(job, [one for _, one in found], current, out).items():
            if key in elsewhere and elsewhere[key].value != fact.value:
                out.left_out.append(f"cards/{key[0]} {key[1]}: two documents say different things")
                fact = _Elsewhere(None, fact.url, disputed=True)
            elsewhere[key] = fact
    plans = [
        plan
        for job, found, terms in answers
        for plan in _agree(job, found, terms, current, elsewhere, now(), out)
    ]
    plans = _with_worths(plans, current, now(), out)
    plans = _without_clashes(plans, current, out)

    store = FinancialIngestionStore(
        data_dir / "ingestion.sqlite", now=now, id_factory=lambda: uuid.uuid4().hex
    )
    artifacts = ContentAddressedStore(data_dir / "artifacts")
    if store.get_curator(AUTO_ID) is None:
        store.put_curator(
            CuratorRecord(curator_id=AUTO_ID, display_name=AUTO_NAME, created_at=now())
        )
    passed: list[_Plan] = []
    for plan in plans:
        try:
            _record(
                plan,
                run_id=run_id,
                store=store,
                artifacts=artifacts,
                seeds_dir=seeds_dir,
                now=now,
            )
        except Exception as error:  # any refusal keeps the fact out; the reason is reported
            out.left_out.append(f"{plan.name}: {_short(error)}")
            continue
        passed.append(plan)
    passed = _usable(passed, current, out)
    if not passed:
        return out

    files = _new_files(seeds_dir, passed, _now_worth_something(passed, current))
    if any((seeds_dir / name).read_bytes() != body for name, body in started.items()):
        raise AutoFactsError("the seed files changed while the facts were being checked")
    saved = data_dir / "applied" / run_id
    for side, bodies in (("before", {n: started[n] for n in files}), ("after", files)):
        (saved / side).mkdir(parents=True)
        for name, body in bodies.items():
            (saved / side / name).write_bytes(body)
    (saved / "seeds_dir").write_text(str(seeds_dir.resolve()), encoding="utf-8")
    try:
        for name, body in files.items():
            _replace(seeds_dir / name, body)
    except OSError:
        for name in files:
            _replace(seeds_dir / name, started[name])
        raise
    for plan in passed:
        _log(
            data_dir,
            {
                "at": now().isoformat(),
                "action": "added" if plan.insert else "changed",
                "apply_id": run_id,
                "fact": plan.name,
                "url": plan.job.url,
                "readers": list(plan.readers),
                "first": {r.field_path: [str(r.raw_value), r.quote] for r in plan.records},
                "second": {
                    r.field_path: [str(r.raw_value), r.quote] for r in plan.quoted_by_second
                },
                "checked_by_a_person": False,
            },
        )
    out.added = [plan.name for plan in passed]
    out.apply_id = run_id
    return out


def undo(apply_id: str, *, data_dir: Path, now: Callable[[], datetime]) -> list[str]:
    """Put the seed files back as they were before ``apply_id``; refuse if they changed since."""
    saved = data_dir / "applied" / apply_id
    if not re.fullmatch(r"[0-9a-f]{12}", apply_id) or not saved.is_dir():
        raise AutoFactsError(f"nothing was added under {apply_id!r}")
    seeds_dir = Path((saved / "seeds_dir").read_text(encoding="utf-8"))
    names = sorted(path.name for path in (saved / "after").iterdir())
    for name in names:
        if (seeds_dir / name).read_bytes() != (saved / "after" / name).read_bytes():
            raise AutoFactsError(f"{name} changed after {apply_id}; undo the later change first")
    for name in names:
        _replace(seeds_dir / name, (saved / "before" / name).read_bytes())
    _log(data_dir, {"at": now().isoformat(), "action": "undone", "apply_id": apply_id})
    return names
