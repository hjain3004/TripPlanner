"""Rule-based reading of a trip request: intake when no AI model is connected.

Reads the text the trip wizard composes (``frontend/src/lib/wizard/composeRequest.ts``) and
ordinary one-line requests. A required fact that is missing, ambiguous or unsupported comes
back as a question for the traveler; it is never filled in. Optional preferences that were not
stated get the product's normal defaults, and each default is reported as an assumption.

Nothing here calls a model, the network or the clock (``today`` is an argument).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from agents.places import home_country_of, place_name, prepared_names, what_place
from core.db import KnowledgeBase
from core.models import UserWallet
from core.travel_taxonomy import TravelCategory, canonical_travel_category
from core.trip_models import (
    HOME_CURRENCY_BY_COUNTRY,
    MAX_TRIP_NIGHTS,
    MIN_TRIP_NIGHTS,
    TripSpec,
    trip_length_problem,
)
from gateway.catalog import world

Style = Literal["budget", "balanced", "luxury"]
Pace = Literal["relaxed", "moderate", "packed"]

MIN_NIGHTS, MAX_NIGHTS = MIN_TRIP_NIGHTS, MAX_TRIP_NIGHTS
MAX_REQUEST_CHARS = 2000
DATE_EXAMPLE = "for example 10 Feb 2027 to 15 Feb 2027"

ANY_PLACE_TEXT = "You can go to any town or city in the world, for example Kyoto or Timbuktu."
START_TEXT = (
    "Trips can start from any town in India, the United Arab Emirates or the United States, "
    "the countries whose cards we know."
)


@dataclass
class ParsedRequest:
    spec: TripSpec | None = None
    unresolved: list[str] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------- #
# Dates                                                                        #
# --------------------------------------------------------------------------- #

_MONTHS = {
    name: index + 1
    for index, name in enumerate(
        "jan feb mar apr may jun jul aug sep oct nov dec".split()
    )
}
_MONTH = (
    r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?"
    r"|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
)
_DAY = r"(\d{1,2})(?:st|nd|rd|th)?(?!\d)"
_YEAR = r"(?:,?\s+(\d{4})\b)?"
_TO = r"\s*(?:-|–|—|to|until|till|through)\s*"

# One pattern, alternatives tried in order: ISO; "10-15 Feb 2027"; "Feb 10-15 2027";
# "10 Feb 2027"; "Feb 10 2027"; and numeric "10/02/2027", which is recognised only to ask.
_DATES = re.compile(
    r"(?P<iso>\b\d{4}-\d{1,2}-\d{1,2}\b)"
    rf"|(?P<dd>\b{_DAY}{_TO}{_DAY}\s+(?:of\s+)?{_MONTH}{_YEAR})"
    rf"|(?P<mdd>\b{_MONTH}\s+{_DAY}{_TO}{_DAY}(?!\s*{_MONTH}\b){_YEAR})"
    rf"|(?P<dm>\b{_DAY}\s+(?:of\s+)?{_MONTH}{_YEAR})"
    rf"|(?P<md>\b{_MONTH}\s+{_DAY}{_YEAR})"
    r"|(?P<numeric>\b\d{1,2}[/.]\d{1,2}[/.]\d{2,4}\b)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class _RawDate:
    day: int
    month: int
    year: int | None


def _month(text: str) -> int:
    return _MONTHS[text[:3].casefold()]


def _raw_dates(match: re.Match[str]) -> list[_RawDate]:
    text = match.group(0)
    if match.group("iso"):
        year, month, day = (int(part) for part in text.split("-"))
        return [_RawDate(day, month, year)]
    month_match = re.search(rf"\b{_MONTH}", text, re.IGNORECASE)
    if month_match is None:  # pragma: no cover - every remaining form names a month
        return []
    month = _month(month_match.group(1))
    year_match = re.search(r"\b(\d{4})\b", text)
    year_value = int(year_match.group(1)) if year_match else None
    rest = text if year_match is None else text[: year_match.start()]
    return [_RawDate(int(day), month, year_value) for day in re.findall(r"\d{1,2}", rest)]


def _build(raw: _RawDate, year: int) -> date | None:
    try:
        return date(year, raw.month, raw.day)
    except ValueError:
        return None


def _read_dates(text: str, today: date) -> tuple[date | None, date | None, list[str], list[str]]:
    """(start, end, problems, assumptions); a missing date is None without a problem."""
    raws: list[_RawDate] = []
    for match in _DATES.finditer(text):
        if match.group("numeric"):
            return None, None, [
                f'the date "{match.group(0)}" can be read two ways; '
                f"write the month as a word, {DATE_EXAMPLE}"
            ], []
        for raw in _raw_dates(match):
            if raw not in raws:
                raws.append(raw)
    if not raws:
        return None, None, [], []
    if len(raws) > 2:
        return None, None, [
            f"more than two dates were given; state one start date and one end date, {DATE_EXAMPLE}"
        ], []

    assumptions: list[str] = []
    first, last = raws[0], raws[-1]
    known = last.year or first.year
    if first.year is not None:
        start = _build(first, first.year)
    elif last.year is not None:
        start = _build(first, last.year)
        end_probe = _build(last, last.year)
        if start and end_probe and start > end_probe:  # "28 Dec to 2 Jan 2027"
            start = _build(first, last.year - 1)
    else:
        start = _build(first, today.year)
        if start is None or start < today:
            start = _build(first, today.year + 1) or start
    end: date | None = None
    if len(raws) == 2 and start is not None:
        end = _build(last, last.year or start.year)
        if end is not None and last.year is None and end < start:
            end = _build(last, start.year + 1)
    if start is None or (len(raws) == 2 and end is None):
        return None, None, [f"one of the dates does not exist; check the dates, {DATE_EXAMPLE}"], []
    if known is None:
        assumptions.append(
            f"No year was stated, so the next upcoming date was used: {start.isoformat()}."
        )
    return start, end, [], assumptions


# --------------------------------------------------------------------------- #
# Small numbers, party and money                                               #
# --------------------------------------------------------------------------- #

_WORD_NUMBERS = {
    word: value
    for value, word in enumerate(
        "one two three four five six seven eight nine ten eleven twelve".split(), start=1
    )
}
_NUMBER = r"(\d{1,3}|" + "|".join(_WORD_NUMBERS) + r")"
_PARTY = re.compile(
    rf"\b{_NUMBER}\s*(?:x\s*)?"
    r"(?:travell?ers?|people|persons?|passengers?|pax|guests?|friends)\b",
    re.IGNORECASE,
)
_PARTY_PART = re.compile(
    rf"\b{_NUMBER}\s*(?:adults?|child(?:ren)?|kids?|infants?|bab(?:y|ies)|toddlers?|seniors?)\b",
    re.IGNORECASE,
)
_PARTY_OF = re.compile(rf"\b(?:family|group|party)\s+of\s+{_NUMBER}\b", re.IGNORECASE)
_SOLO = re.compile(r"\b(?:solo|alone|just me|by myself)\b", re.IGNORECASE)
_COUPLE = re.compile(r"\b(?:couple|my (?:wife|husband|partner)|honeymoon)\b", re.IGNORECASE)
_FOR_N = re.compile(rf"\bfor\s+{_NUMBER}\b(?!\s*(?:nights?|days?|weeks?))", re.IGNORECASE)
_LENGTH = re.compile(rf"\b{_NUMBER}[\s-]*(nights?|days?)\b", re.IGNORECASE)
_WEEK = re.compile(r"\b(?:a|one|1)[\s-]week\b", re.IGNORECASE)


_WEEKS = re.compile(rf"\b{_NUMBER}[\s-]weeks?\b", re.IGNORECASE)
_IN_MONTH = re.compile(
    rf"\b(?:in|during|around|through|throughout|early|mid|late|sometime in|this|next)\s+"
    rf"{_MONTH}(?:\s+(\d{{4}}))?\b",
    re.IGNORECASE,
)


_NO_ADULTS = re.compile(r"\b(?:(?:0|zero)\s+adults?|no\s+adults)\b", re.IGNORECASE)


def _number(text: str) -> int:
    return _WORD_NUMBERS.get(text.casefold()) or int(text)


def _read_travelers(text: str) -> int | None:
    parts = [_number(m.group(1)) for m in _PARTY_PART.finditer(text)]
    if parts:
        return sum(parts)
    for pattern in (_PARTY, _PARTY_OF):
        match = pattern.search(text)
        if match:
            return _number(match.group(1))
    if _SOLO.search(text):
        return 1
    if _COUPLE.search(text):
        return 2
    match = _FOR_N.search(text)
    return _number(match.group(1)) if match else None


_CURRENCIES = {
    "₹": "INR", "rs": "INR", "inr": "INR", "rupees": "INR", "$": "USD", "usd": "USD",
    "aed": "AED", "dhs": "AED", "dh": "AED", "dirham": "AED", "dirhams": "AED",
}  # fmt: skip
_MONEY = re.compile(
    r"(?P<pre>₹|\$|\brs\.?|\binr|\busd|\baed|\bdhs?\.?)?\s*(?P<number>\d[\d,]*(?:\.\d+)?)\s*"
    r"(?P<unit>lakhs?|lacs?|k|thousand|crores?)?\b\s*(?P<post>rupees|inr|usd|aed|dirhams?|dhs)?",
    re.IGNORECASE,
)
_UNITS = {"lakh": 100_000, "lac": 100_000, "k": 1_000, "thousand": 1_000, "crore": 10_000_000}


def _read_budget(text: str) -> tuple[int, str | None] | None:
    """A stated amount as (minor units, currency); a bare number needs the word 'budget' by it.

    The currency is None when the text names none: it is then the money of the starting city.
    """
    for match in _MONEY.finditer(text):
        before = text[max(0, match.start() - 24) : match.start()].casefold()
        after = text[match.end() : match.end() + 12].casefold()
        marked = match.group("pre") or match.group("post") or match.group("unit")
        near = re.search(r"\bbudget[\s:=-]*(?:(?:of|is|around|about|under|up to)\s*)*$", before)
        if not (marked and (near or "budget" in after or match.group("pre"))) and not near:
            continue
        unit = (match.group("unit") or "").casefold().rstrip("s")
        symbol = (match.group("pre") or match.group("post") or "").casefold().rstrip(".")
        if not symbol and unit in ("lakh", "lac", "crore"):
            symbol = "₹"
        amount = Decimal(match.group("number").replace(",", "")) * _UNITS.get(unit, 1)
        return int(amount * 100), _CURRENCIES[symbol] if symbol else None
    return None


# --------------------------------------------------------------------------- #
# Route                                                                        #
# --------------------------------------------------------------------------- #

_STOP = (
    r"(?=\s*(?:[,.;|()]|$|\s(?:from|to|for|in|on|and|with|via|between|during|starting|leaving"
    r"|next|this|budget|trip|under|at)\b))"
)
_NAME = r"([^\W\d_](?:[^\W\d_]|['’. -]){1,40}?)"
_PAIR = re.compile(
    rf"(?:^|[,.;|]|\bfrom\b|\b(?:trip|travel|fly|go)\b)\s*{_NAME}\s+to\s+{_NAME}{_STOP}", re.I
)
_FROM = re.compile(rf"\b(?:from|leaving|departing)\s+{_NAME}{_STOP}", re.IGNORECASE)
_GOING = re.compile(rf"\b(?:to|in|visit|visiting|explore|see|around)\s+{_NAME}{_STOP}", re.I)
_NOT_PLACES = re.compile(
    r"^(?:the|a|an|my|our|we|i|me|see|do|go|travel|eat|be|have|visit|plan|book|spend|get|total"
    r"|trip|flight|flights|fly|holiday|vacation|journey|going|want|like|days?|nights?"
    r"|food|art|history|culture|nature|shopping|nightlife|beach|beaches|music|sports|temples"
    r"|museums|total|all|between|return|moderate|relaxed|packed|balanced|luxury|budget|april"
    r"|advance|business|economy|style|general|peace|home|january|february|march|april|may|june"
    r"|july|august|september|october|november|december|spring|summer|autumn|winter)\b",
    re.IGNORECASE,
)


_ALSO = re.compile(rf"\s+(?:and|&|then)\s+{_NAME}{_STOP}", re.IGNORECASE)
_IN_COUNTRY = re.compile(r"\s*,\s*([^\W\d_][^\W\d_. -]*(?: [^\W\d_]+){0,3})\s*(?=[,.;|]|$)")
_FORM_ROUTE = re.compile(r"\s*([^,|]+?) to ([^,|]+?)\s*[,|]")


def _label(name: str) -> str:
    cleaned = " ".join(name.split())
    return cleaned.upper() if len(cleaned) == 3 else cleaned.title()


def _with_country(text: str, match: re.Match[str], group: int) -> str:
    """ "Cordoba, Spain": the country after the comma belongs to the name."""
    name = match.group(group)
    after = _IN_COUNTRY.match(text, match.end(group))
    if after is not None and world.country_named(after.group(1)) is not None:
        return f"{name}, {after.group(1)}"
    return name


def _prepared_in(text: str) -> list[str]:
    """Prepared cities named anywhere in the text, in the order they are named."""
    names = prepared_names()
    if not names:
        return []
    pattern = "|".join(re.escape(name) for name in sorted(names, key=len, reverse=True))
    found = re.finditer(rf"\b({pattern})\b", world.fold(text))
    return list(dict.fromkeys(names[match.group(1)] for match in found))


def _named_route(text: str, *, form: bool) -> tuple[str | None, str | None, list[str]]:
    """(starting place, destination, other places that may be the destination), as written."""
    if form and (route := _FORM_ROUTE.match(text)):
        return route.group(1), route.group(2), []
    origin: str | None = None
    destination: str | None = None
    for pair in _PAIR.finditer(text):
        first = re.sub(r"^from\s+", "", pair.group(1), flags=re.I)
        if not _NOT_PLACES.match(first) and not _NOT_PLACES.match(pair.group(2)):
            origin, destination = first, _with_country(text, pair, 2)
            break
    if origin is None:
        for match in _FROM.finditer(text):
            if not _NOT_PLACES.match(match.group(1)):
                origin = _with_country(text, match, 1)
                break
    going = [
        _with_country(text, match, 1)
        for match in _GOING.finditer(text)
        if not _NOT_PLACES.match(match.group(1))
    ]
    return origin, destination, going


def _second_place(text: str, name: str, code: str) -> str | None:
    """"Tokyo and Kyoto": a second place asked for in the same breath, as its code."""
    at = text.casefold().find(name.partition(",")[0].casefold())
    also = _ALSO.match(text, at + len(name.partition(",")[0])) if at >= 0 else None
    if also is None or _NOT_PLACES.match(also.group(1)):
        return None
    second = what_place(also.group(1)).code
    # A short common word is a tiny town somewhere, so only a capital letter says it is one here.
    return second if second != code and also.group(1)[:1].isupper() else None


def _read_route(text: str, *, form: bool = False) -> tuple[str | None, str | None, list[str]]:
    """(origin code, destination code, problems). Unknown places are named, never guessed."""
    origin_name, destination_name, going = _named_route(text, form=form)
    problems: list[str] = []

    origin: str | None = None
    origin_problem: str | None = None
    if origin_name:
        answer = what_place(origin_name)
        origin, origin_problem = answer.code, answer.problem
        if origin is None and (inside := _prepared_in(origin_name)):
            origin = inside[0]  # "from Delhi airport"

    destination: str | None = None
    destination_problem: str | None = None
    prepared = [code for code in _prepared_in(text) if code != origin]
    if destination_name:
        answer = what_place(destination_name)
        destination, destination_problem = answer.code, answer.problem
        if destination is None and (inside := _prepared_in(destination_name)):
            destination = inside[0]
        if destination in prepared and len(prepared) > 1:
            names = " and ".join(place_name(code) for code in prepared)
            problems.append(f"one destination per trip: you mentioned {names}; choose one")
    elif prepared:
        destination = prepared[0]
        if len(prepared) > 1:
            names = " and ".join(place_name(code) for code in prepared)
            problems.append(f"one destination per trip: you mentioned {names}; choose one")
    else:
        for name in going:
            answer = what_place(name)
            destination_name = destination_name or name
            destination_problem = destination_problem or answer.problem
            if answer.code is not None and answer.code != origin:
                destination, destination_name = answer.code, name
                break
    if destination and destination_name and not problems:
        second = _second_place(text, destination_name, destination)
        if second is not None:
            names = f"{place_name(destination)} and {place_name(second)}"
            problems.append(f"one destination per trip: you mentioned {names}; choose one")

    if destination is not None and destination == origin:
        problems.append("origin and destination are the same place; choose a different destination")
    elif destination is None and destination_problem:
        problems.append(destination_problem)
    elif destination is None and destination_name:
        problems.append(
            f'we could not find a place called "{_label(destination_name)}"; check the spelling '
            "or name the nearest town"
        )
    elif destination is None:
        problems.append(f"missing destination. {ANY_PLACE_TEXT}")

    if origin is None:
        problems.append(
            origin_problem
            or (
                f'we could not find a starting place called "{_label(origin_name)}"; check the '
                "spelling or name the nearest town"
                if origin_name
                else "missing starting city: say where you leave from, for example from Delhi"
            )
        )
    elif home_country_of(origin) is None:
        problems.append(f"trips cannot start from {place_name(origin)} yet. {START_TEXT}")
    return origin, destination, problems


def places_named(raw_request: str) -> tuple[str | None, str | None]:
    """(origin, destination) the traveler wrote, where that is certain. For checking a model."""
    text = " ".join(raw_request.split())[:MAX_REQUEST_CHARS]
    text = re.sub(r"\|\s*(?:to|until|till|-|–)\s*\|", "|", _DATES.sub(" | ", text))
    origin, destination, _going = _named_route(text, form=is_form_text(raw_request))
    return (
        what_place(origin).code if origin else None,
        what_place(destination).code if destination else None,
    )


def _nights_asked(text: str) -> int | None:
    """The length of stay the traveler gave, in nights, or None when they gave none."""
    if (length := _LENGTH.search(text)) is not None:
        nights = _number(length.group(1))
        return nights - 1 if length.group(2).casefold().startswith("day") else nights
    if (weeks := _WEEKS.search(text)) is not None:
        return 7 * _number(weeks.group(1))
    return 7 if _WEEK.search(text) else None


def _last_day(year: int, month: int) -> date:
    return date(year + month // 12, month % 12 + 1, 1) - timedelta(days=1)


def window_note(start: date, latest_end: date, nights: int) -> str:
    return (
        f"You gave {nights} nights between {start:%-d %B %Y} and {latest_end:%-d %B %Y}, so the "
        "trip leaves on the day with the lowest flight price we find in that window."
    )


def read_date_window(text: str, today: date) -> tuple[date, date, int] | None:
    """(earliest day to leave, latest day to be back, nights) when the traveler gave a window
    and a length, as in "a week in March" or "5 nights between 1 and 20 March 2027"."""
    text = " ".join(text.split())
    # "between 1 and 20 March" is the range "1 to 20 March".
    text = re.sub(
        r"\bbetween\s+(\d{1,2})(?:st|nd|rd|th)?\s+and\s+", r"\1 to ", text, flags=re.IGNORECASE
    )
    without_dates = re.sub(r"\|\s*(?:to|until|till|-|–)\s*\|", "|", _DATES.sub(" | ", text))
    nights = _nights_asked(without_dates)
    if nights is None or nights < MIN_NIGHTS:
        return None
    start, end, problems, _ = _read_dates(text, today)
    if problems:
        return None
    if start is not None and end is not None:
        # A length that fills the dates ("5 days, 10 to 15 Feb") is not a window.
        return (start, end, nights) if nights + 1 < (end - start).days else None
    if start is not None:
        return None
    month = _IN_MONTH.search(without_dates)
    if month is None:
        return None
    number = _month(month.group(1))
    year = int(month.group(2)) if month.group(2) else today.year
    if month.group(2) is None and (year, number) < (today.year, today.month):
        year += 1
    first = max(date(year, number, 1), today + timedelta(days=1))
    last = _last_day(year, number)
    if first > last:
        return None
    return first, max(last, first + timedelta(days=nights)), nights


# --------------------------------------------------------------------------- #
# Preferences                                                                  #
# --------------------------------------------------------------------------- #

_LUXURY = re.compile(r"\b(?:luxury|luxurious|premium|five[- ]star|5[- ]star)\b", re.IGNORECASE)
_BUDGET_STYLE = re.compile(
    r"(?:^|,)\s*budget\s*(?=,|$)|\b(?:on a (?:tight |small )?budget(?!\s+of\b)|cheap(?:ly)?"
    r"|low[- ]cost|budget[- ](?:trip|travel|style|friendly|hotels?|stay)|backpack(?:ing|er)?)\b",
    re.IGNORECASE,
)
_RELAXED = re.compile(r"\b(?:relaxed|relaxing|slow|easy|leisurely)\b", re.IGNORECASE)
_PACKED = re.compile(r"\b(?:packed|fast|busy|action[- ]packed)\b", re.IGNORECASE)
_DIETS = {
    "vegetarian": r"\bvegetarian\b|\bveg food\b",
    "vegan": r"\bvegan\b",
    "jain": r"\bjain\b",
    "halal": r"\bhalal\b",
    "kosher": r"\bkosher\b",
    "gluten-free": r"\bgluten[- ]free\b",
}
_EXTRA_INTERESTS = (
    "shopping", "nightlife", "beaches", "beach", "adventure", "theme parks", "family", "kids",
    "wildlife", "zoo", "music", "sports",
)  # fmt: skip
_WIZARD_WORDS = frozenset(
    {"budget", "balanced", "luxury", "relaxed pace", "moderate pace", "packed pace"}
)


def _is_diet(part: str) -> bool:
    return any(re.fullmatch(p, part, re.IGNORECASE) for p in _DIETS.values())


def known_diet(value: str) -> str | None:
    """The diet a stored or typed value names, or None when it is not one we know."""
    text = value.strip().replace("_", " ")
    return next(
        (name for name, pattern in _DIETS.items() if re.fullmatch(pattern, text, re.I)), None
    )


def is_form_text(text: str) -> bool:
    """"DEL to SIN, 2027-02-10 to 2027-02-15, ...": the shape composeRequest.ts produces."""
    parts = [part.strip() for part in text.split(",")]
    return (
        len(parts) >= 2
        and re.fullmatch(r"[^,]+ to [^,]+", parts[0]) is not None
        and re.fullmatch(r"\d{4}-\d{2}-\d{2}(?: to \d{4}-\d{2}-\d{2})?", parts[1]) is not None
    )


def _read_interests(text: str) -> list[str]:
    interests: dict[str, None] = {}
    if is_form_text(text):
        # Everything after the known fields is the traveler's own interest list.
        for part in (
            value.strip() for value in re.split(r",|\band\b|&", ",".join(text.split(",")[2:]))
        ):
            known = part.casefold() in _WIZARD_WORDS or _PARTY.fullmatch(part) or _is_diet(part)
            if part and not known and len(part) <= 40:
                interests.setdefault(part, None)
        return list(interests)
    lowered = text.casefold()
    for word in re.findall(r"[a-zé]+", lowered):
        if canonical_travel_category(word) is not TravelCategory.OTHER:
            interests.setdefault(word, None)
    for phrase in _EXTRA_INTERESTS:
        if re.search(rf"\b{phrase}\b", lowered):
            interests.setdefault(phrase, None)
    return list(interests)


def _read_wallet(text: str, kb: KnowledgeBase) -> tuple[UserWallet, list[str]]:
    """Cards named in the text, by catalog id or full 'bank + card' name only."""
    lowered = text.casefold()
    card_ids: list[str] = []
    for card in kb.cards():
        bank = card.issuer.casefold().replace(" bank", "").replace(" card", "")
        name = card.name.casefold()
        short = name.split()[0]
        if any(
            re.search(rf"\b{re.escape(value)}\b", lowered)
            for value in {card.id.casefold(), f"{bank} {name}", f"{bank} {short}"}
        ):
            card_ids.append(card.id)
    notes: list[str] = []
    if not card_ids and re.search(r"\b(?:credit card|my .{0,20}card)\b", lowered):
        notes.append(
            "Your request mentions a card that could not be matched, so no card benefit is "
            "included. Add the card to your wallet to include it."
        )
    if re.search(r"\d\s.{0,30}\b(?:points|miles)\b", lowered):
        notes.append(
            "Points balances written in the request text are not used. Add them to your wallet to "
            "include them."
        )
    return UserWallet(card_ids=card_ids), notes


# --------------------------------------------------------------------------- #
# Entry point                                                                  #
# --------------------------------------------------------------------------- #


def parse_trip_request(
    raw_request: str, kb: KnowledgeBase, *, today: date, wallet_supplied: bool = False
) -> ParsedRequest:
    text = " ".join(raw_request.split())
    if len(text) > MAX_REQUEST_CHARS:
        return ParsedRequest(
            unresolved=[f"the request is too long; keep it under {MAX_REQUEST_CHARS} characters"]
        )
    problems: list[str] = []
    assumptions: list[str] = []

    without_dates = _DATES.sub(" | ", text)
    without_dates = re.sub(r"\|\s*(?:to|until|till|-|–)\s*\|", "|", without_dates)
    origin, destination, route_problems = _read_route(without_dates, form=is_form_text(text))
    problems.extend(route_problems)

    start, end, date_problems, date_assumptions = _read_dates(text, today)
    window_end: date | None = None
    if (window := read_date_window(text, today)) is not None:
        start, window_end, window_nights = window
        end = start + timedelta(days=window_nights)
        date_problems, date_assumptions = [], [window_note(start, window_end, window_nights)]
    problems.extend(date_problems)
    assumptions.extend(date_assumptions)
    nights = _nights_asked(without_dates)
    if start is not None and end is None and nights is not None:
        end = start + timedelta(days=nights)
        assumptions.append(
            f"The end date was worked out from the length you gave: {end.isoformat()}."
        )
    if not date_problems:
        if start is None:
            problems.append(
                f"missing travel dates: add a start date and an end date, {DATE_EXAMPLE}"
            )
        elif end is None:
            problems.append(f"missing end date: say when you return, {DATE_EXAMPLE}")
        elif end <= start:
            problems.append("the end date must be after the start date")
        elif start < today:
            problems.append(f"the start date {start.isoformat()} has already passed")
        elif (length_problem := trip_length_problem((end - start).days)) is not None:
            problems.append(f"{length_problem}; your dates give {(end - start).days}")

    travelers = _read_travelers(without_dates)
    if travelers == 0 or (travelers or 1) > 20:
        problems.append("the number of travelers must be between 1 and 20")
    elif _NO_ADULTS.search(without_dates):
        problems.append("at least one adult must be traveling")
    budget = _read_budget(without_dates)

    if problems or origin is None or destination is None or start is None or end is None:
        return ParsedRequest(unresolved=list(dict.fromkeys(problems)))

    style: Style | None = None
    if _LUXURY.search(text):
        style = "luxury"
    elif _BUDGET_STYLE.search(text):
        style = "budget"
    pace: Pace | None = None
    if _RELAXED.search(text):
        pace = "relaxed"
    elif _PACKED.search(text):
        pace = "packed"
    defaults = [
        label
        for label, value in (("1 traveler", travelers), ("balanced style", style),
                             ("moderate pace", pace))
        if value is None
    ]  # fmt: skip
    if defaults:
        assumptions.append(
            f"Not stated in the request, so defaults were used: {', '.join(defaults)}."
        )

    wallet, wallet_notes = UserWallet(card_ids=[]), list[str]()
    if not wallet_supplied:
        wallet, wallet_notes = _read_wallet(text, kb)
    assumptions.extend(wallet_notes)
    country = home_country_of(origin)
    assert country is not None  # _read_route refuses any other start
    spec = TripSpec(
        home_country=country,
        origin_city=origin,
        destination_city=destination,
        start_date=start,
        end_date=end,
        travelers=travelers or 1,
        budget_minor=budget[0] if budget else None,
        budget_currency=(budget[1] if budget else None) or HOME_CURRENCY_BY_COUNTRY[country],
        style=style or "balanced",
        interests=_read_interests(text if is_form_text(text) else without_dates),
        pace=pace or "moderate",
        dietary=[name for name, pattern in _DIETS.items() if re.search(pattern, text, re.I)],
        wallet=wallet,
        date_window_end=window_end,
    )
    return ParsedRequest(spec=spec, assumptions=assumptions)
