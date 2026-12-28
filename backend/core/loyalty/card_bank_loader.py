"""Read-only SQLite card-data-bank overlay loader for transfer graphs & live bonuses."""

from __future__ import annotations

import os
import re
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from pathlib import Path
from typing import Any, Literal

from core.db import KnowledgeBase
from core.loyalty.program_aliases import (
    AVIOS_BRIDGE_EDGES,
    resolve_observation_source_cards,
    resolve_program_id,
)
from core.models import LoyaltyProgram, PointValuation, Provenance, TransferBonus, TransferEdge

_FALLBACK_DATE = date(2026, 11, 28)

_NUMBER_TOKEN = r"(?:[0-9][0-9,]*(?:\.[0-9]+)?[Kk]?)"
_RATIO_RE = re.compile(
    rf"^\s*({_NUMBER_TOKEN})\s*(?:points?|pts?|miles?)?\s*(?:to|:|=)\s*({_NUMBER_TOKEN})"
    r"(?:\s+([a-zA-Z].*?))?\s*$",
    re.IGNORECASE,
)
_BONUS_PCT_RE = re.compile(
    r"^\s*([0-9]+)%\s+transfer\s+bonus\s+from\s+(.+?)\s+to\s+(.+?)\s*$",
    re.IGNORECASE,
)
_RANGE_NUM_RE = re.compile(r"(\d+)\s*(?:-|to)\s*(\d+)\s*(day|days|hour|hours|hr|hrs)", re.I)
_SINGLE_NUM_RE = re.compile(r"~?\s*(\d+)\s*(day|days|hour|hours|hr|hrs)", re.I)

_HOTEL_SLUGS: frozenset[str] = frozenset(
    {
        "marriott-bonvoy",
        "world-of-hyatt",
        "hilton-honors",
        "ihg-one-rewards",
        "accor-all",
        "wyndham-rewards",
        "choice-privileges",
        "radisson-rewards",
        "shangri-la-circle",
        "lhw-leaders-club",
        "iprefer-rewards",
        "club-itc",
        "jumeirah-one",
        "orchid-rewards",
        "postcard-sunshine-club",
    }
)


class CardBankUnavailableError(FileNotFoundError):
    """Raised when no readable card-bank SQLite file is configured or present."""


@dataclass(frozen=True)
class CardBankOverlayResult:
    """In-memory overlay summary returned by ``load_card_bank_overlay``."""

    kb: KnowledgeBase
    programs_added: int
    edges_added: int
    bonuses_added: int
    skipped_rows: int


def _parse_scaled_number(token: str) -> tuple[Decimal, bool] | None:
    cleaned = token.strip().replace(",", "")
    if not cleaned:
        return None
    has_k = cleaned[-1] in {"k", "K"}
    num_part = cleaned[:-1] if has_k else cleaned
    try:
        dec = Decimal(num_part)
    except InvalidOperation:
        return None
    if dec <= 0:
        return None
    if has_k:
        dec *= Decimal(1000)
    return dec, dec >= Decimal(100) and dec == dec.to_integral_value()


def parse_transfer_ratio(ratio_raw: str | None) -> tuple[int, int, int, int] | None:
    """Parse textual transfer ratio into integer ``(ratio_from, ratio_to, min_xfer, inc)``.

    Returns ``None`` cleanly for count summaries or portal-check notes. Never uses floats.
    """
    if not ratio_raw or not isinstance(ratio_raw, str):
        return None
    # "1:1 or 4:3**" depends on the card held. The bank row does not say which card, so the
    # worse rate is used: a transfer may then bring more points than shown, never fewer.
    readings = [
        parsed
        for part in re.split(r"\bor\b", ratio_raw, flags=re.IGNORECASE)
        if (parsed := _parse_one_ratio(part)) is not None
    ]
    return max(readings, key=lambda r: Fraction(r[0], r[1]), default=None)


def _parse_one_ratio(ratio_raw: str) -> tuple[int, int, int, int] | None:
    candidate = ratio_raw.replace(")", " ").replace("*", " ").strip()
    match = _RATIO_RE.match(candidate)
    if not match:
        return None
    left_raw, right_raw, suffix = match.group(1), match.group(2), (match.group(3) or "").lower()
    if any(word in suffix for word in ("plus ",)):
        pass  # excise tax note still preserves nominal 1:1 or 250:200 ratio
    left_parsed = _parse_scaled_number(left_raw)
    right_parsed = _parse_scaled_number(right_raw)
    if left_parsed is None or right_parsed is None:
        return None
    left_val, left_is_block = left_parsed
    right_val, _ = right_parsed

    frac = Fraction(left_val) / Fraction(right_val)
    ratio_from = frac.numerator
    ratio_to = frac.denominator
    if ratio_from <= 0 or ratio_to <= 0:
        return None

    min_transfer = int(left_val) if left_is_block else 1000
    increment = max(1, min(100, min_transfer))
    if min_transfer >= 1000:
        increment = 1000 if ratio_from == 1 else max(ratio_from, 100)
        # Ensure increment works evenly for common step sizes when ratio_from divides it.
        if increment % ratio_from != 0:
            increment = ratio_from
    return ratio_from, ratio_to, min_transfer, increment


def parse_transfer_time_hours(transfer_time_raw: str | None) -> tuple[int, int]:
    """Parse textual transfer timing string into ``(typical_hours, max_hours)``."""
    if not transfer_time_raw:
        return 24, 72
    text = transfer_time_raw.strip().lower()
    if "instant" in text:
        return 0, 0
    range_match = _RANGE_NUM_RE.search(text)
    if range_match:
        low = int(range_match.group(1))
        high = int(range_match.group(2))
        unit = range_match.group(3).lower()
        mult = 24 if unit.startswith("day") else 1
        return low * mult, high * mult
    single_match = _SINGLE_NUM_RE.search(text)
    if single_match:
        val = int(single_match.group(1))
        unit = single_match.group(2).lower()
        mult = 24 if unit.startswith("day") else 1
        hours = val * mult
        return hours, hours
    return 24, 72


def _parse_bonus_date(raw: str | None) -> date | None:
    if not raw or not isinstance(raw, str):
        return None
    cleaned = raw.strip()
    for fmt in ("%m/%d/%y", "%m/%d/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
    return None


def _unverified_provenance(source_url: str | None, notes: str | None = None) -> Provenance:
    clean_url = source_url.strip() if isinstance(source_url, str) and source_url.strip() else None
    return Provenance(
        source_url=clean_url,
        source_type="manual_curation",
        last_verified=_FALLBACK_DATE,
        verified_by="UNVERIFIED",
        needs_verification=True,
        confidence=0.65,
        notes=notes,
    )


def _program_kind(
    program_id: str, partner_type: str | None = None
) -> Literal["airline", "hotel", "card_currency"]:
    if partner_type == "hotel" or program_id in _HOTEL_SLUGS:
        return "hotel"
    if program_id.startswith(("hdfc-", "axis-", "amex-mr-", "chase-", "capital-one-", "citi-")):
        return "card_currency"
    return "airline"


def _ensure_program(
    programs_by_id: dict[str, LoyaltyProgram],
    program_id: str,
    *,
    name: str,
    kind: Literal["airline", "hotel", "card_currency"],
    source_url: str | None,
    notes: str | None,
    added_counter: list[int],
) -> None:
    if program_id in programs_by_id:
        return
    programs_by_id[program_id] = LoyaltyProgram(
        id=program_id,
        kind=kind,
        name=name,
        provenance=_unverified_provenance(source_url, notes),
    )
    added_counter[0] += 1


def _open_readonly_sqlite(sqlite_path: str | Path | None) -> sqlite3.Connection:
    raw = (
        str(sqlite_path)
        if sqlite_path is not None
        else os.environ.get("TRIPWISE_CARD_BANK_PATH", "")
    )
    cleaned = raw.strip()
    if not cleaned:
        raise CardBankUnavailableError(
            "No card-bank SQLite path provided and TRIPWISE_CARD_BANK_PATH is not set."
        )
    resolved = Path(cleaned).expanduser().resolve()
    if not resolved.is_file():
        raise CardBankUnavailableError(f"Card-bank SQLite file not found: {resolved}")
    uri = f"{resolved.as_uri()}?mode=ro"
    return sqlite3.connect(uri, uri=True)


def load_card_bank_overlay(
    base_kb: KnowledgeBase,
    *,
    sqlite_path: str | Path | None = None,
    include_avios_bridge: bool = True,
) -> CardBankOverlayResult:
    """Open ``structured_cards_bank.sqlite3`` read-only and overlay parsed facts onto ``base_kb``.

    Reads ``transfer_partners``, ``transfer_partner_observations``, and ``transfer_bonuses``;
    never mutates ``base_kb`` or SQLite; marks every added program, edge, and bonus with
    ``verified_by="UNVERIFIED"`` and ``needs_verification=True``.
    """
    conn = _open_readonly_sqlite(sqlite_path)
    programs_added = [0]
    edges_added = 0
    bonuses_added = 0
    skipped_rows = 0

    try:
        cur = conn.cursor()
        tp_rows = cur.execute(
            "SELECT edge_id, from_program_id, to_partner_name, partner_type, ratio_raw, "
            "transfer_time_raw, source_url, source_name FROM transfer_partners"
        ).fetchall()
        obs_rows = cur.execute(
            "SELECT observation_id, source_program, card_scope, partner_program, ratio_raw, "
            "source_url, notes, observation_kind FROM transfer_partner_observations "
            "ORDER BY CASE WHEN observation_kind = 'partner_specific_table' THEN 0 ELSE 1 END, "
            "observation_id"
        ).fetchall()
        bonus_rows = cur.execute(
            "SELECT bonus_id, from_program_name, bonus_details_raw, start_date_raw, "
            "end_date_raw, source_url FROM transfer_bonuses ORDER BY bonus_id"
        ).fetchall()
    finally:
        conn.close()

    programs_by_id: dict[str, LoyaltyProgram] = {p.id: p for p in base_kb.programs()}
    existing_edges: Sequence[TransferEdge] = getattr(base_kb, "_transfer_edges", ())
    edges_by_id: dict[str, TransferEdge] = {e.id: e for e in existing_edges}
    existing_bonuses: Sequence[TransferBonus] = getattr(base_kb, "_transfer_bonuses", ())
    bonuses_by_id: dict[str, TransferBonus] = {b.id: b for b in existing_bonuses}

    # Keep at most one authoritative TransferEdge per directed (from_id, to_id) pair.
    edges_by_pair: dict[tuple[str, str], list[TransferEdge]] = {}
    for edge in existing_edges:
        edges_by_pair.setdefault((edge.from_id, edge.to_id), []).append(edge)

    def _add_edge(edge: TransferEdge) -> None:
        nonlocal edges_added
        pair = (edge.from_id, edge.to_id)
        if edge.id in edges_by_id or pair in edges_by_pair:
            return
        edges_by_id[edge.id] = edge
        edges_by_pair[pair] = [edge]
        edges_added += 1

    # 1. Card-scoped India/global observations (458+ rows) take priority per (card, partner),
    # with `partner_specific_table` exceptions ordered ahead of `base_ratio` defaults.
    for (
        obs_id,
        src_prog,
        card_scope,
        partner_raw,
        ratio_raw,
        src_url,
        obs_notes,
        _obs_kind,
    ) in obs_rows:
        to_id = resolve_program_id(str(partner_raw or ""))
        parsed_ratio = parse_transfer_ratio(ratio_raw)
        source_cards = resolve_observation_source_cards(str(src_prog or ""), str(card_scope or ""))
        if to_id is None or parsed_ratio is None or not source_cards:
            skipped_rows += 1
            continue
        ratio_from, ratio_to, min_xfer, inc = parsed_ratio
        _ensure_program(
            programs_by_id,
            to_id,
            name=str(partner_raw).strip(),
            kind=_program_kind(to_id),
            source_url=src_url,
            notes="Loaded read-only from structured_cards_bank transfer_partner_observations.",
            added_counter=programs_added,
        )
        for card_slug in source_cards:
            if card_slug == to_id:
                continue
            pair = (card_slug, to_id)
            if pair in edges_by_pair:
                continue
            _ensure_program(
                programs_by_id,
                card_slug,
                name=f"{src_prog} ({card_slug})",
                kind="card_currency",
                source_url=src_url,
                notes=f"Card scope: {card_scope}",
                added_counter=programs_added,
            )
            _add_edge(
                TransferEdge(
                    id=f"cb-obs-{obs_id}-{card_slug}",
                    from_id=card_slug,
                    to_id=to_id,
                    ratio_from=ratio_from,
                    ratio_to=ratio_to,
                    min_transfer=min_xfer,
                    increment=inc,
                    transfer_time_hours_typical=24,
                    transfer_time_hours_max=72,
                    provenance=_unverified_provenance(
                        src_url,
                        f"card_scope={card_scope}; ratio_raw={ratio_raw}; {obs_notes or ''}",
                    ),
                )
            )

    # 2. US/global transfer partners (409+ rows). Prefer Frequent Miler / official sources and
    # direct ratios ahead of secondary/indirect rows; keep one edge per (from_id, to_id).
    def _tp_sort_key(row: tuple[Any, ...]) -> tuple[int, int, str]:
        edge_id, _f, _t, _pt, ratio_raw, _tm, _u, src_name = row
        via_rank = 1 if "via" in str(ratio_raw or "").lower() else 0
        src_lower = str(src_name or "").lower()
        src_rank = 0 if ("frequent miler" in src_lower or "official" in src_lower) else 1
        return (via_rank, src_rank, str(edge_id))

    for (
        edge_id,
        from_raw,
        to_raw,
        partner_type,
        ratio_raw,
        time_raw,
        src_url,
        _src_name,
    ) in sorted(tp_rows, key=_tp_sort_key):
        from_id = resolve_program_id(str(from_raw or ""))
        to_id = resolve_program_id(str(to_raw or ""))
        parsed_ratio = parse_transfer_ratio(ratio_raw)
        if from_id is None or to_id is None or parsed_ratio is None or from_id == to_id:
            skipped_rows += 1
            continue
        pair = (from_id, to_id)
        if pair in edges_by_pair:
            continue
        ratio_from, ratio_to, min_xfer, inc = parsed_ratio
        typ_h, max_h = parse_transfer_time_hours(time_raw)
        _ensure_program(
            programs_by_id,
            from_id,
            name=from_id.replace("-", " ").title(),
            kind="card_currency",
            source_url=src_url,
            notes="Loaded read-only from structured_cards_bank transfer_partners.",
            added_counter=programs_added,
        )
        _ensure_program(
            programs_by_id,
            to_id,
            name=str(to_raw).strip(),
            kind=_program_kind(to_id, partner_type),
            source_url=src_url,
            notes="Loaded read-only from structured_cards_bank transfer_partners.",
            added_counter=programs_added,
        )
        _add_edge(
            TransferEdge(
                id=f"cb-tp-{edge_id}",
                from_id=from_id,
                to_id=to_id,
                ratio_from=ratio_from,
                ratio_to=ratio_to,
                min_transfer=min_xfer,
                increment=inc,
                transfer_time_hours_typical=typ_h,
                transfer_time_hours_max=max_h,
                provenance=_unverified_provenance(src_url, f"ratio_raw={ratio_raw}"),
            )
        )

    # 3. Free instant intra-Avios bridge (1:1, BA to or from Finnair, Qatar, Iberia, Aer Lingus).
    if include_avios_bridge:
        for bridge_edge in AVIOS_BRIDGE_EDGES:
            for hub_id in (bridge_edge.from_id, bridge_edge.to_id):
                _ensure_program(
                    programs_by_id,
                    hub_id,
                    name=hub_id.replace("-", " ").title(),
                    kind="airline",
                    source_url="https://www.avios.com/",
                    notes="Avios ecosystem partner program.",
                    added_counter=programs_added,
                )
            _add_edge(bridge_edge)

    # 4. Live transfer bonuses parsed cleanly into TransferBonus objects linked to edges.
    for bonus_id, from_prog_raw, details_raw, start_raw, end_raw, src_url in bonus_rows:
        pct_match = _BONUS_PCT_RE.match(str(details_raw or ""))
        valid_from = _parse_bonus_date(start_raw)
        valid_to = _parse_bonus_date(end_raw)
        if not pct_match or valid_from is None or valid_to is None or valid_to < valid_from:
            skipped_rows += 1
            continue
        bonus_bp = int(pct_match.group(1)) * 100
        src_name = str(from_prog_raw or pct_match.group(2))
        dst_name = pct_match.group(3)
        from_id = resolve_program_id(src_name)
        to_id = resolve_program_id(dst_name)
        if from_id is None or to_id is None:
            skipped_rows += 1
            continue
        matching_edges = edges_by_pair.get((from_id, to_id), [])
        if not matching_edges:
            skipped_rows += 1
            continue
        prov = _unverified_provenance(src_url, str(details_raw))
        for edge in matching_edges:
            bid = f"cb-bonus-{bonus_id}-{edge.id}"
            if bid in bonuses_by_id:
                continue
            bonuses_by_id[bid] = TransferBonus(
                id=bid,
                edge_id=edge.id,
                bonus_bp=bonus_bp,
                valid_from=valid_from,
                valid_to=valid_to,
                provenance=prov,
            )
            bonuses_added += 1

    card_ids = [c.id for c in base_kb.cards()]
    valuations: list[PointValuation] = []
    seen_val_ids: set[str] = set()
    for cid in card_ids:
        for val in base_kb.valuations_for_card(cid):
            valuations.append(val)
            seen_val_ids.add(val.id)
    for vals in getattr(base_kb, "_valuations_by_card", {}).values():
        for val in vals:
            if val.id not in seen_val_ids:
                valuations.append(val)
                seen_val_ids.add(val.id)

    merged_kb = KnowledgeBase.from_models(
        cards=base_kb.cards(),
        reward_rules=base_kb.rules_for_cards(card_ids),
        offers=list(getattr(base_kb, "_offers", ())),
        point_valuations=valuations,
        fx_rates=list(getattr(base_kb, "_fx", {}).values()),
        pois=list(getattr(base_kb, "_pois", ())),
        areas=list(getattr(base_kb, "_areas", ())),
        sample_flights=list(getattr(base_kb, "_flights", ())),
        sample_hotels=list(getattr(base_kb, "_hotels", ())),
        loyalty_programs=list(programs_by_id.values()),
        transfer_edges=list(edges_by_id.values()),
        transfer_bonuses=list(bonuses_by_id.values()),
        award_chart_entries=list(getattr(base_kb, "_award_chart_entries", ())),
    )
    return CardBankOverlayResult(
        kb=merged_kb,
        programs_added=programs_added[0],
        edges_added=edges_added,
        bonuses_added=bonuses_added,
        skipped_rows=skipped_rows,
    )
