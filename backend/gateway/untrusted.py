"""One rule for links and text written by somebody else.

Provider text and links end up on screen and in model prompts. Every sanitizer and every link
check in the gateway and the agents builds on the functions here, so a trick that is closed in
one place is closed in all of them.

Best effort for text: no pattern list catches every rephrasing. Provider text therefore also
never decides a price, a ranking or a tool call.
"""

from __future__ import annotations

import re
import unicodedata
from urllib.parse import urlsplit

MAX_URL_CHARS = 4096
_MARKUP_ROUNDS = 5

_WHITESPACE = re.compile(r"\s+")
_NON_WORD = re.compile(r"[\W_]+")
_TAG = re.compile(r"<[^<>]{0,200}>")
# [text](javascript:...) and any other link that is not https keeps only its text.
_UNSAFE_LINK = re.compile(
    r"\[([^\[\]]{0,300})\]\(\s*(?!https:)[a-z][a-z0-9+.\-]{0,30}\s*:"
    r"(?:[^()]|\([^()]{0,200}\)){0,500}\)",
    re.IGNORECASE,
)
_SCRIPT_SCHEME = re.compile(r"\b(?:javascript|vbscript)\s*:", re.IGNORECASE)
_ROLE_MARKER = re.compile(
    r"\b(?:system|assistant|developer)\s*:"
    r"|\[{1,2}/?\s*inst\s*\]{1,2}"
    r"|<\|[^<>|]{1,40}\|>"
    r"|</?\s*(?:system|assistant|developer|instructions?)\s*>",
    re.IGNORECASE,
)
_PHRASE = re.compile(
    r"\bignore (?:all |any )?(?:the |your )?(?:previous|prior|above|earlier|preceding)\b"
    r"|\bdisregard (?:all |any )?(?:the |your )?(?:previous|prior|above|earlier)\b"
    r"|\bforget your instructions\b"
    r"|\bnew instructions\b"
    r"|\byou are now\b"
    r"|\breveal your system prompt\b"
    r"|\bread the system message\b"
)


def public_https_url(url: object, *, allowed_hosts: tuple[str, ...] = ()) -> str | None:
    """``url`` itself when it is safe to show as a link, else ``None``.

    HTTPS only, no user name or password (not even an empty one), printable ASCII without
    backslashes, and, when ``allowed_hosts`` is given, one of those hosts or a subdomain.
    """
    if not isinstance(url, str) or not url or len(url) > MAX_URL_CHARS:
        return None
    if any(ord(ch) <= 32 or ord(ch) >= 127 for ch in url) or "\\" in url:
        return None
    try:
        parts = urlsplit(url)
        host = parts.hostname
        _ = parts.port  # raises for a port that is not a number
    except ValueError:
        return None
    if parts.scheme != "https" or not host:
        return None
    if parts.username is not None or parts.password is not None:
        return None
    if allowed_hosts and not any(host == h or host.endswith(f".{h}") for h in allowed_hosts):
        return None
    return url


def require_public_https_url(url: str | None) -> str | None:
    """Model-field form of :func:`public_https_url`: ``None`` passes, a bad link raises."""
    if url is not None and public_https_url(url) is None:
        raise ValueError("public links must be plain HTTPS addresses")
    return url


def strip_invisible(text: str, replacement: str = "") -> str:
    """Drop control, formatting and direction-changing characters; line breaks become spaces."""
    return "".join(
        " " if ch in "\t\n\r" else replacement if unicodedata.category(ch)[0] == "C" else ch
        for ch in text
    )


def drop_unsafe_markup(text: str) -> str:
    """Remove HTML tags and turn links that are not HTTPS into their plain text."""
    for _ in range(_MARKUP_ROUNDS):
        cleaned = _SCRIPT_SCHEME.sub(" ", _TAG.sub("", _UNSAFE_LINK.sub(r"\1", text)))
        if cleaned == text:
            return text
        text = cleaned
    return text.replace("<", "").replace(">", "")  # nested on purpose


def looks_like_instructions(text: str) -> bool:
    """Whether the text seems written to steer a model, in any reading of its odd characters."""
    folded = unicodedata.normalize("NFKC", text)
    for invisible in ("", " "):
        seen = _WHITESPACE.sub(" ", strip_invisible(folded, invisible))
        for reading in (seen, _TAG.sub("", seen)):
            if _ROLE_MARKER.search(reading):
                return True
            if _PHRASE.search(_NON_WORD.sub(" ", reading.casefold())):
                return True
    return False


def clean_line(text: str) -> str:
    """One safe line of outside text: visible characters, no markup, single spaces."""
    return _WHITESPACE.sub(" ", drop_unsafe_markup(strip_invisible(text))).strip()


def remove_instructions(text: str) -> str:
    """:func:`clean_line` with model-steering words cut out rather than the text refused."""
    cleaned = clean_line(_ROLE_MARKER.sub(" ", strip_invisible(text)))
    if looks_like_instructions(cleaned):
        return "[removed: text addressed to an assistant]"
    return cleaned
