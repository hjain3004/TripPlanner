"""Deterministic parsers for financial notation found in source material."""

from __future__ import annotations

import re
import unicodedata
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from math import gcd
from typing import Any, Final


class UnresolvedValueError(ValueError):
    """The source notation is unsupported or ambiguous."""


_MAX_INTEGER_DIGITS = 24
_MAX_FRACTION_DIGITS = 24


_SPENDING_LIMIT: Final = re.compile(
    r"(\d{1,2})\s?(?:X\b|points)(?:(?!\d\s?X\b)[^$]|\$1(?!\d))*? \(?(?:on )?up to \$([\d,]+)"
    r" (?:in|on)(?: \w+){0,2} purchases\b",
    re.I,
)
# HDFC prints "8 Points per ₹150 up to a monthly spend threshold of INR 10 Lakh" down one column,
# so words of the next column may stand between; another figure may not.
_RUPEE_SPENDING_LIMIT: Final = re.compile(
    r"(\d{1,2})\s[^\d₹]{0,60}?points\s[^\d₹]{0,60}?(?:₹|INR|Rs\.?)\s?(\d+)\s[^\d₹]{0,60}?"
    r"up to a monthly spend\s[^\d₹]{0,60}?threshold of (?:₹|INR|Rs\.?)\s?(\d+(?:\.\d+)?)\slakh",
    re.I,
)


def _text(raw: Any) -> str:
    if isinstance(raw, bool) or raw is None:
        raise UnresolvedValueError("value is missing or boolean")
    return unicodedata.normalize("NFKC", str(raw)).replace("\u00a0", " ").strip()


def _decimal(raw: Any, *, suffix: str = "") -> Decimal:
    text = _text(raw)
    if suffix and text.lower().endswith(suffix):
        text = text[: -len(suffix)].strip()
    text = _normalize_number(text, raw)
    if not re.fullmatch(r"[-+]?\d+(?:\.\d+)?", text):
        raise UnresolvedValueError(f"unsupported numeric notation: {raw!r}")
    try:
        return Decimal(text)
    except InvalidOperation as error:
        raise UnresolvedValueError(f"invalid number: {raw!r}") from error


def _normalize_number(text: str, raw: Any) -> str:
    """Validate recognized grouping before removing visual separators."""
    sign = ""
    if text[:1] in {"+", "-"}:
        sign, text = text[0], text[1:]
    if not text:
        raise UnresolvedValueError(f"unsupported numeric notation: {raw!r}")

    integer, separator, fraction = text.partition(".")
    if separator and (not fraction or not fraction.isascii() or not fraction.isdigit()):
        raise UnresolvedValueError(f"unsupported numeric notation: {raw!r}")
    if "," in integer and " " in integer:
        raise UnresolvedValueError(f"unsupported numeric notation: {raw!r}")

    grouping = "," if "," in integer else " " if " " in integer else None
    if grouping is None:
        if not integer.isascii() or not integer.isdigit():
            raise UnresolvedValueError(f"unsupported numeric notation: {raw!r}")
    else:
        groups = integer.split(grouping)
        if (
            not all(group.isascii() and group.isdigit() for group in groups)
            or not 1 <= len(groups[0]) <= 3
            or not all(len(group) == 3 for group in groups[1:])
        ):
            # Commas also support the recognized Indian lakh/crore form:
            # 1,23,456 and 12,34,567. Spaces are deliberately only accepted
            # for unambiguous three-digit grouping.
            if grouping != "," or not (
                all(group.isascii() and group.isdigit() for group in groups)
                and 1 <= len(groups[0]) <= 3
                and len(groups[-1]) == 3
                and all(len(group) == 2 for group in groups[1:-1])
            ):
                raise UnresolvedValueError(f"unsupported numeric notation: {raw!r}")
        integer = "".join(groups)
    if len(integer.lstrip("0")) > _MAX_INTEGER_DIGITS:
        raise UnresolvedValueError(f"numeric value exceeds supported bounds: {raw!r}")
    if len(fraction) > _MAX_FRACTION_DIGITS:
        raise UnresolvedValueError(f"numeric value exceeds supported bounds: {raw!r}")

    return f"{sign}{integer}{separator}{fraction}" if separator else f"{sign}{integer}"


def _scaled(value: Decimal, scale: int) -> int:
    if value < 0:
        raise UnresolvedValueError("financial values cannot be negative")
    try:
        result = (value * scale).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, OverflowError, ValueError) as error:
        raise UnresolvedValueError("financial value exceeds supported bounds") from error
    if result < 0:
        raise UnresolvedValueError("financial values cannot be negative")
    return int(result)


# The new dirham sign is U+20C3; FAB's web font still has it at U+EADF.
# Older IndusInd PDFs print ₹ as a backtick.
_CURRENCY = r"(?:₹|Rs\.?|Re\.?|INR|USD|US\$|\$|AED|Dhs?\.?|\u20c3|\ueadf|SGD|`)"
_UNIT = r"(?:rupee|dollar|dirham)s?"
_HUNDREDTH = r"(?:paise|paisa|p|cents?|¢|fils)"
# How banks print "no charge". "Waived" is not here: it always has a condition.
_NOTHING = re.compile(
    rf"{_CURRENCY}?\s*(?:nil|zero|free|life\s?-?time[\s-]free(?: (?:credit )?card)?"
    r"|no (?:annual |joining )?fees?"
    r"|(?:no|zero|\$0) foreign (?:currency )?(?:transaction|conversion|exchange) fees?"
    r"|foreign (?:purchase )?transactions? none"
    r"|(?:does not have|without incurring) foreign transaction fees"
    # Several fees named together count only when the yearly one comes last.
    r"|(?:no|zero|nil) (?:(?:joining|membership|renewal)\s*(?:/|&|,|and)\s*)*annual fees?)",
    re.IGNORECASE,
)
# How banks print that some spending earns no points at all.
_NO_POINTS = re.compile(
    r"no (?:[a-z]+ ){0,2}(?:points?|miles?|coins?|cash\s?-?back)"
    r"|(?:will |are |is |do |does )?not (?:be )?(?:given|earned|earn|accrued|awarded|eligible)"
    r"|(?:is |are )?excluded from (?:earning )?(?:reward )?(?:points?|miles?|coins?|cash\s?-?back)",
    re.IGNORECASE,
)
_CASHBACK = re.compile(
    r"(\d+(?:\.\d+)?)\s*%\s*\*?\s*(?:[a-z]+\s+){0,2}cash(?:\s?-?back| rewards?)"
    r"|cash\s?-?back of (\d+(?:\.\d+)?)\s*%",
    re.IGNORECASE,
)
# "6% cashback on dining, 2% on groceries": the last rate of one list that opens with the word.
_CASHBACK_LIST = re.compile(
    r"\d+(?:\.\d+)?\s*%\s+cash\s?-?back\s+on\s+"
    r"(?:(?!\.\s|points?\b|miles?\b|up\s+to\b|off\b|discount).)*?"
    r"(?:,|\band)\s+(\d+(?:\.\d+)?)\s*%\s+on\s+[a-z][a-z\s]*",
    re.IGNORECASE | re.DOTALL,
)
_WORTH = re.compile(
    r"(\d[\d,]*(?:\.\d+)?)\s*(?:[^\W\d]+\s+){0,4}?(?:points?|miles?|coins?|credits?|rps?)\s*"
    r"(?:=|equals?(?: to)?|is equal to|(?:will be )?equivalent to|is worth|worth|are worth)\s*"
    rf"({_CURRENCY}\s*\d[\d,]*(?:\.\d+)?|\d[\d,]*(?:\.\d+)?\s*{_HUNDREDTH}"
    rf"|\d[\d,]*(?:\.\d+)?(?= {_UNIT}$))(?: {_UNIT})?",
    re.IGNORECASE,
)
# "25,000 online bonus points offer (a $250 value)" and "52,800 miles per year, that's $528".
# Nothing with a figure or "up to" may stand between the points and the money.
_WORTH_AS_VALUE = re.compile(
    r"(\d[\d,]*)\s+(?:[a-z]+\s+){0,3}?(?:points?|miles?)"
    r"(?:\s+(?:offer|per year|in your first year))?\s*[,(—–-]?\s*"
    rf"(?:a ({_CURRENCY}\s*\d[\d,]*) value\)?|that[’']s ({_CURRENCY}\s*\d[\d,]*)"
    rf"|for a ({_CURRENCY}\s*\d[\d,]*) (?:direct deposit|statement credit)"
    rf"|equal to ({_CURRENCY}\s*\d[\d,]*) towards? travel\)?"
    rf"|(?:after spending {_CURRENCY}\s*\d[\d,]* in the first \d+ months of account opening, )?"
    rf"redeemable for ({_CURRENCY}\s*\d[\d,]*) in gift cards(?: or travel rewards)?)",
    re.IGNORECASE,
)
# "3.5 Example Rewards per AED 1 spent": the whole phrase, because half a point cannot be stored.
_POINTS_PER = re.compile(
    r"(\d+(?:\.\d+)?)(?:\s*x)?\s+(?:[^\W\d]+\s+){0,3}?(?:points?|miles?|coins?|rewards?)\s*"
    rf"(?:/|per|for every|for each|on every)\s*(?:(?:{_CURRENCY}|\bd)\s*)?(\d[\d,]*|dollar|dirham)"
    r"(?:\s+(?:you\s+)?spen[dt])?",
    re.IGNORECASE,
)
# The same, printed the other way round: "For every AED 1 spent abroad, earn 3.5 Example Rewards".
_PER_POINTS = re.compile(
    rf"for every\s+(?:{_CURRENCY}\s*)?(\d[\d,]*)\s+spen[dt]\b(?:(?!up\s+to\b)[^\d%])*?"
    r"(\d+(?:\.\d+)?)\s*(?:[^\W\d]+\s+){0,3}?(?:points?|miles?|coins?|rewards?)",
    re.IGNORECASE,
)
# "3% Reward Points" or "1.5% back as NeuCoins": that many points on 100 spent.
_POINTS_PERCENT = re.compile(
    r"(\d+(?:\.\d+)?)\s*%\s*(?:[a-z]+\s+){0,6}?"
    r"(?:reward\s+|(?:cash|neu)\s?)?(?:points?|miles?|coins?|rewards?)",
    re.IGNORECASE,
)
# "Rewards points earned on every transaction 3% On Domestic Spends 2%": the last rate listed.
_LISTED_PERCENT = re.compile(
    r"(?:earn points on every spend|rewards? points earned on every transaction)"
    r"(?:\s+\d+(?:\.\d+)?%\s+on\s+[a-z][a-z\s]*?)*?\s+(\d+(?:\.\d+)?)%",
    re.IGNORECASE,
)
# "Earn Points on every ₹100 spend 4 On International Spend 2 On Domestic": the last rate listed.
_LISTED_RATE = re.compile(
    r"earn\s+(?:[a-z]+\s+){0,3}?(?:points|miles)\s+on every\s+"
    rf"{_CURRENCY}\s*(\d[\d,]*)\s+spen[dt]"
    r"(?:\s+\d+(?:\.\d+)?\s+on\s+[a-z&][a-z&\s]*?)*?"
    r"\s+(\d+(?:\.\d+)?)\s+on\s+[a-z&][a-z&\s]*",
    re.IGNORECASE,
)
# "400,000 Example Rewards (d 1,000)", where the new dirham sign comes out of a PDF as the letter d,
# and "What can you do with 50,000 Example Rewards? 200 Cashback" on a bank's calculator.
_WORTH_IN_DIRHAMS = re.compile(
    r"(\d[\d,]*)\s+(?:[^\W\d]+\s+){0,3}?(?:points?|miles?|rewards?)\s*"
    r"(?:\((?:AED|d)\s*(\d[\d,]*)\s*\)|\?\s*(?:(?:AED|\u20c3|\ueadf)\s*)?(\d[\d,]*)\s+cash\s?-?back)",
    re.IGNORECASE,
)
_PAISE = re.compile(
    rf"(\d+(?:\.\d+)?)\s*{_HUNDREDTH}(?:\s*(?:/|per)\s*(?:reward )?(?:point|mile))?", re.IGNORECASE
)
_NUMBER_WORDS = ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")


def _means_nothing(raw: Any) -> bool:
    return not isinstance(raw, int) and _NOTHING.fullmatch(_text(raw)) is not None


def cashback_rate(raw: Any) -> tuple[int, int] | None:
    """ "5% cashback" as (5 points, per 10,000 paise), where one point is one rupee.

    ``parse_field_value`` makes it one cent or fils for a card in dollars or dirhams.

    A part percentage becomes whole points on a larger amount: 1.5% is 3 points per 200 rupees.
    """
    if isinstance(raw, int) or raw is None:
        return None
    text = _text(raw)
    match = _CASHBACK.fullmatch(text) or _CASHBACK_LIST.fullmatch(text)
    if match is None:
        return None
    bp = _scaled(Decimal(match[match.lastindex or 1]), 100)
    if bp % 100 == 0:
        return bp // 100, 10_000
    shared = gcd(bp, 10_000)
    return bp // shared, 10_000 // shared * 100


def points_rate(raw: Any) -> tuple[int, int] | None:
    """ "1.5 points per AED 100" as (3 points, per 20,000 fils): whole points, never rounded."""
    if isinstance(raw, int) or raw is None:
        return None
    text = re.sub(r"\s*[®™℠]", "", _text(raw))
    if match := _POINTS_PER.fullmatch(text):
        rate, spent = match[1], match[2]
    elif match := _PER_POINTS.fullmatch(text) or _LISTED_RATE.fullmatch(text):
        rate, spent = match[2], match[1]
    elif match := _POINTS_PERCENT.fullmatch(text) or _LISTED_PERCENT.fullmatch(text):
        rate, spent = match[1], "100"
    else:
        return None
    points, blocks = _decimal(rate).as_integer_ratio()
    amount = parse_money_minor(spent) * blocks
    if points == 0 or amount == 0:
        raise UnresolvedValueError("a rate needs points and an amount above zero")
    return _bounded_integer(points, label="points"), _bounded_integer(amount, label="amount")


def parse_money_minor(raw: Any) -> int:
    """Parse a major-unit money amount into integer minor units."""
    if _means_nothing(raw):
        return 0
    text = _text(raw)
    if re.fullmatch(r"(?:(?:1|one|each|every|per) )?(?:dollar|dirham)", text, re.IGNORECASE):
        return 100  # "2 points per dollar"
    text = re.sub(rf"^{_CURRENCY}\s*", "", text, flags=re.I)
    text = re.sub(r"(?<=\d)\s*(?:AED|USD|dollars?|dirhams?)$", "", text, flags=re.I)
    if not text:
        raise UnresolvedValueError("money amount is empty")
    return _scaled(_decimal(text), 100)


def _bounded_integer(raw: int, *, label: str) -> int:
    if raw < 0:
        raise UnresolvedValueError(f"{label} must be non-negative")
    if raw >= 10**_MAX_INTEGER_DIGITS:
        raise UnresolvedValueError("numeric value exceeds supported bounds")
    return raw


def parse_basis_points(raw: Any) -> int:
    if isinstance(raw, int) and not isinstance(raw, bool) and raw >= 0:
        return _bounded_integer(raw, label="basis points")
    if _means_nothing(raw):
        return 0
    text = _text(raw).lower()
    if text.endswith("bp"):
        return _scaled(_decimal(text[:-2].strip()), 1)
    if text.endswith("%"):
        return _scaled(_decimal(text[:-1].strip()), 100)
    raise UnresolvedValueError("percentage must include % or bp")


def parse_points(raw: Any) -> int:
    if isinstance(raw, int) and not isinstance(raw, bool) and raw >= 0:
        return _bounded_integer(raw, label="points")
    text = _text(raw).lower()
    if _NO_POINTS.fullmatch(text):
        return 0
    text = re.sub(r"\s*(?:points?|pts?)\s*$", "", text)
    if times := re.fullmatch(r"(\d{1,2})\s?x", text, re.IGNORECASE):
        text = times[1]  # "3X": three times one point; ``auto_facts`` checks what 1X is
    if text in _NUMBER_WORDS:
        return _NUMBER_WORDS.index(text) + 1
    value = _decimal(text)
    if value != value.to_integral_value() or value < 0:
        raise UnresolvedValueError("points must be a non-negative integer")
    return int(value)


def spending_limit(raw: Any) -> tuple[int, int, int] | None:
    """ "4 points for each $1, on up to $50,000 in purchases": 4 points per 100 cents, 5,000,000."""
    text = " ".join(str(raw).split())
    if found := _SPENDING_LIMIT.fullmatch(text):
        return int(found[1]), 100, int(found[2].replace(",", "")) * 100
    if found := _RUPEE_SPENDING_LIMIT.fullmatch(text):
        return int(found[1]), int(found[2]) * 100, _scaled(_decimal(found[3]), 10_000_000)
    return None


def parse_ratio(raw: Any) -> tuple[int, int]:
    text = _text(raw)
    match = re.fullmatch(r"(\d+)\s*[:/]\s*(\d+)", text)
    if match is None:
        raise UnresolvedValueError("ratio must be two positive integers")
    try:
        left = _bounded_integer(int(match.group(1)), label="ratio")
        right = _bounded_integer(int(match.group(2)), label="ratio")
    except (ValueError, UnresolvedValueError) as error:
        raise UnresolvedValueError("ratio must be two positive integers") from error
    if left <= 0 or right <= 0:
        raise UnresolvedValueError("ratio must be two positive integers")
    return left, right


_MONTHS = {
    name: index
    for index, names in enumerate(
        (
            ("january", "jan"),
            ("february", "feb"),
            ("march", "mar"),
            ("april", "apr"),
            ("may",),
            ("june", "jun"),
            ("july", "jul"),
            ("august", "aug"),
            ("september", "sept", "sep"),
            ("october", "oct"),
            ("november", "nov"),
            ("december", "dec"),
        ),
        start=1,
    )
    for name in names
}
_MONTH_WORDS = "|".join(sorted(_MONTHS, key=len, reverse=True))
# Written-month notation only. Numeric day/month/year forms are ambiguous (01/02/2026) and are
# deliberately not read.
_WRITTEN_DATE = re.compile(
    rf"(?<![\w])(?:(?P<d1>\d{{1,2}})(?:st|nd|rd|th)?[\s-]+(?P<m1>{_MONTH_WORDS})\.?,?[\s-]+(?P<y1>\d{{4}})"
    rf"|(?P<m2>{_MONTH_WORDS})\.?\s+(?P<d2>\d{{1,2}})(?:st|nd|rd|th)?,?\s+(?P<y2>\d{{4}}))(?![\w])",
    re.IGNORECASE,
)


def _written_match_date(match: re.Match[str]) -> date | None:
    day = match.group("d1") or match.group("d2")
    month = match.group("m1") or match.group("m2")
    year = match.group("y1") or match.group("y2")
    try:
        return date(int(year), _MONTHS[month.lower()], int(day))
    except (ValueError, KeyError):
        return None


def find_written_dates(text: str) -> list[date]:
    """Every date written with a month name inside ``text`` (invalid calendar dates are skipped)."""
    found = (_written_match_date(match) for match in _WRITTEN_DATE.finditer(_text(text)))
    return [value for value in found if value is not None]


def parse_date_value(raw: Any) -> date:
    if isinstance(raw, date):
        return raw
    text = _text(raw)
    written = _WRITTEN_DATE.fullmatch(text)
    if written is not None:
        parsed = _written_match_date(written)
        if parsed is None:
            raise UnresolvedValueError("not a calendar date")
        return parsed
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text) is None:
            raise ValueError("date must use extended ISO form")
        return date.fromisoformat(text)
    except ValueError as error:
        raise UnresolvedValueError(
            "dates must use ISO YYYY-MM-DD notation or a written month (30 November 2026)"
        ) from error


def cashback_point_micro(currency: str) -> int:
    """What one point of cashback is worth: one rupee, or a hundredth of a dollar or dirham."""
    return 1_000_000 if currency == "INR" else 10_000


def parse_rate_micro(raw: Any) -> int:
    if isinstance(raw, int) and not isinstance(raw, bool) and raw >= 0:
        return _bounded_integer(raw, label="rate")
    text = _text(raw)
    if worth := _WORTH.fullmatch(text):
        count = _decimal(worth[1])
        if count <= 0:
            raise UnresolvedValueError("a value needs at least one point")
        return int(Decimal(parse_rate_micro(worth[2])) / count)  # never rounded up
    if value := _WORTH_AS_VALUE.fullmatch(re.sub(r"\s*[®™℠]", "", text)):
        points = parse_points(value[1])
        if points == 0:
            raise UnresolvedValueError("a value needs at least one point")
        money = next(filter(None, value.groups()[1:]))
        return parse_rate_micro(money) // points
    if paise := _PAISE.fullmatch(text):
        return _scaled(_decimal(paise[1]), 10_000)
    text = re.sub(rf"^{_CURRENCY}\s*", "", text, flags=re.I)
    return _scaled(_decimal(text), 1_000_000)


def money_of(row: Any, field_path: str) -> str:
    """The currency of the row's money that this field is counted in."""
    group = {"base_earn": "base_earn", "earn": "earn", "cap": "earn"}.get(field_path.split(".")[0])
    holder = row.get(group) if group and isinstance(row, dict) else row
    return str((isinstance(holder, dict) and holder.get("currency")) or "INR")


def parse_field_value(field_path: str, raw: Any, *, expected: Any, currency: str = "INR") -> Any:
    """Parse one raw source value according to the existing field type/name.

    ``currency`` matters only for cashback. One point of it is one rupee, but one cent or fils on
    a card in dollars or dirhams: points are whole numbers for each payment, so 1% of USD 99 would
    otherwise be nothing.
    """
    leaf = field_path.rsplit(".", 1)[-1]
    if field_path.endswith(("earn.points", "earn.per_amount_minor")):
        rate = cashback_rate(raw)
        if rate is not None:
            per_amount = rate[1] if currency == "INR" else rate[1] // 100
            return rate[0] if leaf == "points" else per_amount
        printed = points_rate(raw)
        if printed is not None:
            return printed[0] if leaf == "points" else printed[1]
    if leaf == "max_points" and (spending := spending_limit(raw)) is not None:
        points, per_amount, limit = spending
        return points * (limit // per_amount)
    if leaf == "max_points" and not isinstance(raw, int):
        # A limit printed in money, which only a cashback rate may use (see ``auto_facts``).
        amount = re.sub(rf"^{_CURRENCY}\s*", "", _text(raw), flags=re.IGNORECASE)
        if amount != _text(raw) and currency != "INR":
            return parse_money_minor(raw)
        raw = amount
    if leaf.endswith("_minor") or leaf in {"price_minor", "fees_minor"}:
        return parse_money_minor(raw)
    if leaf.endswith("_bp") or leaf == "discount_bp":
        return parse_basis_points(raw)
    if leaf == "value_micro_major_per_point" and cashback_rate(raw) is not None:
        return cashback_point_micro(currency)
    if leaf == "value_micro_major_per_point" and currency == "AED" and not isinstance(raw, int):
        if worth := _WORTH_IN_DIRHAMS.fullmatch(_text(raw)):
            points = parse_points(worth[1])
            if points == 0:
                raise UnresolvedValueError("a value needs at least one point")
            return parse_rate_micro(worth[2] or worth[3]) // points  # never rounded up
    if leaf == "rate_micro" or leaf == "value_micro_major_per_point":
        return parse_rate_micro(raw)
    if leaf in {"ratio_from", "ratio_to"}:
        ratio_from, ratio_to = parse_ratio(raw)
        return ratio_from if leaf == "ratio_from" else ratio_to
    if leaf in {"points", "max_points", "min_points", "miles_cost", "min_transfer", "increment"}:
        return parse_points(raw)
    if leaf in {"valid_from", "valid_to", "as_of"} or getattr(expected, "__class__", None) is date:
        return parse_date_value(raw)
    if leaf == "lounge_intl_visits_per_year":
        # A count or one word, so the type of the value it replaces cannot decide.
        if _text(raw).casefold() == "unlimited":
            return "unlimited"
        expected = 0
    if isinstance(expected, bool):
        if isinstance(raw, bool):
            return raw
        raise UnresolvedValueError("boolean fields require a boolean value")
    if isinstance(expected, int):
        value = _decimal(raw)
        if value != value.to_integral_value() or value < 0:
            raise UnresolvedValueError("integer field requires a non-negative integer")
        return int(value)
    if isinstance(expected, str):
        return _text(raw)
    if isinstance(expected, list):
        if not isinstance(raw, list):
            raise UnresolvedValueError("list field requires a list")
        return raw
    return raw
