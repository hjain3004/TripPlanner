"""Shared prompt-injection sanitizer for Gondola provider free text.

Best-effort, not a formal guarantee — no substring sanitizer catches every
adversarial rephrasing. Applied uniformly to every provider free-text field
across both hotel and flight normalization (name, cancellation text,
review-adjacent notes, raw notes) so a future LLM call site never sees
unsanitized provider text from any Gondola result type.

Unicode NFKC normalization and whitespace collapsing run before matching,
closing the cheapest bypasses (fullwidth Unicode variants, extra internal
whitespace, embedded newlines) without materially increasing complexity.
"""

from __future__ import annotations

from gateway.untrusted import clean_line, looks_like_instructions

REDACTED = "[redacted: provider text contained a suspected prompt-injection marker]"


def sanitize_provider_text(text: str | None) -> str | None:
    if text is None:
        return None
    return REDACTED if looks_like_instructions(text) else clean_line(text)
