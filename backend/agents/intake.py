from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field

from agents.llm import (
    LLMCallError,
    LLMClient,
    LLMTimeoutError,
    ModelNotUsed,
    complete_with_repair,
    llm_error_code,
)
from agents.models import TripSpec
from agents.request_parser import (
    ORIGIN_NAMES,
    is_form_text,
    parse_trip_request,
    supported_route_text,
)
from core.db import KnowledgeBase
from gateway.catalog.regions import DEFAULT_REGIONS_PATH, load_regions

# India is the initial corridor origin (CLAUDE.md). Unrelated to which regional
# catalogs exist - this is the traveler's home airport, not a destination.
ORIGIN_CITIES = set(ORIGIN_NAMES)

IATA_ALIASES: dict[str, str] = {
    "CDG": "PAR",
    "ORY": "PAR",
    "LHR": "LON",
    "LGW": "LON",
    "STN": "LON",
    "LCY": "LON",
    "LTN": "LON",
    "JFK": "NYC",
    "EWR": "NYC",
    "LGA": "NYC",
    "DWC": "DXB",
    "MXP": "MIL",
    "LIN": "MIL",
    "BGY": "MIL",
}


def _supported_destinations() -> set[str]:
    """A destination is supported when it has a registered Region entry.

    Derived from regions.yaml rather than hardcoded, so Task 7/8 additions make
    a destination selectable without another edit here. Whether that region's
    catalog is actually *built* is a separate, request-time concern reported by
    RegionCapability - not something intake-time route validation checks.
    """
    return set(load_regions(DEFAULT_REGIONS_PATH).keys())


class IntakeResult(BaseModel):
    trip_spec: TripSpec | None = None
    unresolved: list[str] = Field(default_factory=list)
    needs_clarification: bool = False
    # What intake filled in that the traveler did not state; shown in the report.
    assumptions: list[str] = Field(default_factory=list)
    runtime_error: str | None = None
    runtime_error_code: str | None = None


def _card_catalog(kb: KnowledgeBase) -> str:
    return "\n".join(f"{card.id} | {card.issuer} | {card.name}" for card in kb.cards())


def _validate_intake(spec: TripSpec, kb: KnowledgeBase) -> list[str]:
    spec.destination_city = IATA_ALIASES.get(spec.destination_city, spec.destination_city)
    spec.origin_city = IATA_ALIASES.get(spec.origin_city, spec.origin_city)
    unresolved = list(spec.unresolved)
    for card_id in spec.wallet.card_ids:
        if not kb.has_card(card_id):
            unresolved.append(f"unknown card id: {card_id}")
    unsupported_origin = spec.origin_city not in ORIGIN_CITIES
    unsupported_destination = spec.destination_city not in _supported_destinations()
    if unsupported_origin or unsupported_destination:
        unresolved.append(
            f"unsupported route: {spec.origin_city}->{spec.destination_city}. "
            f"{supported_route_text(kb)}"
        )
    elif spec.origin_city == spec.destination_city:
        unresolved.append(
            "origin and destination are the same place; choose a different destination"
        )
    return sorted(set(unresolved))


def validate_trip_spec(spec: TripSpec, kb: KnowledgeBase) -> list[str]:
    """The intake rules (IATA aliases, supported route, known cards) as a public entry point,
    so a deterministic projection is held to exactly what a model-read request is."""
    return _validate_intake(spec, kb)


def _intake_without_model(
    raw_request: str,
    kb: KnowledgeBase,
    authority: TripSpec | None,
    today: date | None,
    wallet_supplied: bool,
) -> IntakeResult:
    """Confirmed facts when the server holds them, otherwise a rule-based reading of the text."""
    if authority is not None:
        spec: TripSpec | None = authority.model_copy(deep=True)
        assumptions: list[str] = []
    else:
        parsed = parse_trip_request(
            raw_request, kb, today=today or date.today(), wallet_supplied=wallet_supplied
        )
        if parsed.unresolved:
            return IntakeResult(unresolved=parsed.unresolved, needs_clarification=True)
        spec, assumptions = parsed.spec, parsed.assumptions
    assert spec is not None
    unresolved = _validate_intake(spec, kb)
    if unresolved:
        return IntakeResult(unresolved=unresolved, needs_clarification=True)
    return IntakeResult(trip_spec=spec, assumptions=assumptions)


def run_intake(
    raw_request: str,
    kb: KnowledgeBase,
    llm: LLMClient,
    *,
    authority: TripSpec | None = None,
    today: date | None = None,
    wallet_supplied: bool = False,
    skip_model_when_known: bool = False,
) -> IntakeResult:
    if skip_model_when_known and (
        authority is not None or is_form_text(" ".join(raw_request.split()))
    ):
        # Confirmed facts and the trip form's own text need no interpretation.
        return _intake_without_model(raw_request, kb, authority, today, wallet_supplied)
    system = (
        "You convert a travel request into strict JSON conforming to TripSpec. "
        "Convert origin_city and destination_city to 3-letter uppercase IATA codes "
        "(e.g. DEL, BOM, SIN, DXB, LON, PAR, NYC). "
        "Use only card IDs from the catalog. "
        "If the user explicitly specifies a card not present in the card catalog, "
        "add 'unknown card: <name>' to `unresolved`. "
        "If required travel dates or origin city are completely omitted from the request, "
        "add 'missing travel dates' or 'missing origin' to `unresolved`. "
        "Otherwise, leave `unresolved` empty unless a REQUIRED field genuinely cannot be "
        "determined from the request. Vague-but-usable preferences such as "
        "interests or style are not unresolved - record your best reading."
    )
    user = f"Request:\n{raw_request}\n\nCard catalog:\n{_card_catalog(kb)}"
    try:
        spec = complete_with_repair(
            llm,
            node="intake",
            system=system,
            user=user,
            schema=TripSpec,
            temperature=0.0,
        )
    except ModelNotUsed:
        return _intake_without_model(raw_request, kb, authority, today, wallet_supplied)
    except LLMTimeoutError as exc:
        fallback = _intake_without_model(raw_request, kb, authority, today, wallet_supplied)
        if fallback.trip_spec is not None and not fallback.needs_clarification:
            return fallback.model_copy(
                update={
                    "assumptions": [
                        *fallback.assumptions,
                        "Our AI could not read your request, so simple rules read it. "
                        "Please check the dates, places and number of travelers.",
                    ]
                }
            )
        return IntakeResult(
            runtime_error=f"intake failed: {exc}",
            runtime_error_code=llm_error_code(exc),
            needs_clarification=False,
        )
    except LLMCallError as exc:
        message = str(exc)
        if "schema repair failed" in message or message.startswith("No recording for"):
            return IntakeResult(
                unresolved=[f"intake failed: {message}"],
                needs_clarification=True,
            )
        if message.startswith("no scripted response for"):
            return IntakeResult(
                runtime_error=f"intake failed: {message}",
                runtime_error_code=llm_error_code(exc),
                needs_clarification=False,
            )
        fallback = _intake_without_model(raw_request, kb, authority, today, wallet_supplied)
        if fallback.trip_spec is not None and not fallback.needs_clarification:
            return fallback.model_copy(
                update={
                    "assumptions": [
                        *fallback.assumptions,
                        "Our AI could not read your request, so simple rules read it. "
                        "Please check the dates, places and number of travelers.",
                    ]
                }
            )
        return IntakeResult(
            runtime_error=f"intake failed: {message}",
            runtime_error_code=llm_error_code(exc),
            needs_clarification=False,
        )

    unresolved = _validate_intake(spec, kb)
    if unresolved:
        return IntakeResult(unresolved=unresolved, needs_clarification=True)
    return IntakeResult(trip_spec=spec, unresolved=[], needs_clarification=False)
