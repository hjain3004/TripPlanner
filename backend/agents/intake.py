from __future__ import annotations

import logging
from datetime import date, timedelta

from pydantic import BaseModel, Field

from agents.destination_ideas import (
    IDEAS_NODE,
    IDEAS_SYSTEM,
    IdeasReply,
    ideas_prompt,
    ideas_question,
    names_a_destination,
    resolve_ideas,
)
from agents.llm import (
    LLMCallError,
    LLMClient,
    LLMTimeoutError,
    ModelNotUsed,
    complete_with_repair,
    llm_error_code,
)
from agents.models import DestinationIdea, TripSpec
from agents.places import home_country_of, place_name, what_place
from agents.request_parser import (
    START_TEXT,
    is_form_text,
    parse_trip_request,
    places_named,
    read_date_window,
    window_note,
)
from core.db import KnowledgeBase

logger = logging.getLogger(__name__)


class IntakeResult(BaseModel):
    trip_spec: TripSpec | None = None
    unresolved: list[str] = Field(default_factory=list)
    needs_clarification: bool = False
    # What intake filled in that the traveler did not state; shown in the report.
    assumptions: list[str] = Field(default_factory=list)
    runtime_error: str | None = None
    runtime_error_code: str | None = None
    # Places that fit a request which named none, for the traveler to choose from.
    destination_ideas: list[DestinationIdea] = Field(default_factory=list)


def _card_catalog(kb: KnowledgeBase) -> str:
    return "\n".join(f"{card.id} | {card.issuer} | {card.name}" for card in kb.cards())


def _validate_intake(spec: TripSpec, kb: KnowledgeBase) -> list[str]:
    unresolved = list(spec.unresolved)
    for card_id in spec.wallet.card_ids:
        if not kb.has_card(card_id):
            unresolved.append(f"unknown card id: {card_id}")
    origin, destination = what_place(spec.origin_city), what_place(spec.destination_city)
    for asked, answer in ((spec.origin_city, origin), (spec.destination_city, destination)):
        if answer.code is None:
            unresolved.append(answer.problem or f"we could not find a place with the code {asked}")
    if origin.code is not None:
        spec.origin_city = origin.code
        if home_country_of(origin.code) is None:
            unresolved.append(
                f"trips cannot start from {place_name(origin.code)} yet. {START_TEXT}"
            )
    if destination.code is not None:
        spec.destination_city = destination.code
    if origin.code is not None and origin.code == destination.code:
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


def suggest_destinations(
    raw_request: str, origin: str | None, llm: LLMClient
) -> list[DestinationIdea]:
    """Up to three real places that fit a request which named none. Part of the intake step:
    it reads the request and never prices or plans anything."""
    try:
        reply = complete_with_repair(
            llm,
            node=IDEAS_NODE,
            system=IDEAS_SYSTEM,
            user=ideas_prompt(raw_request, origin),
            schema=IdeasReply,
            temperature=0.3,
        )
    except LLMCallError as exc:
        if not isinstance(exc, ModelNotUsed):
            logger.warning("destination ideas unavailable: %s", type(exc).__name__)
        return []
    return resolve_ideas(reply, origin)


RULES_READ_NOTE = (
    "Our AI could not read your request, so simple rules read it. Please check the dates, places "
    "and number of travelers. Anything else you asked for, such as food, access or children's "
    "needs, may be missing."
)


def _rules_after_failure(
    raw_request: str,
    kb: KnowledgeBase,
    authority: TripSpec | None,
    today: date | None,
    wallet_supplied: bool,
) -> IntakeResult | None:
    """The rules' reading when the model failed, or None when they cannot read the trip."""
    result = _intake_without_model(raw_request, kb, authority, today, wallet_supplied)
    if result.trip_spec is None or result.needs_clarification:
        return None
    return result.model_copy(update={"assumptions": [*result.assumptions, RULES_READ_NOTE]})


def run_intake(
    raw_request: str,
    kb: KnowledgeBase,
    llm: LLMClient,
    *,
    authority: TripSpec | None = None,
    today: date | None = None,
    wallet_supplied: bool = False,
    skip_model_when_known: bool = False,
    destination: str | None = None,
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
        fallback = _rules_after_failure(raw_request, kb, authority, today, wallet_supplied)
        if fallback is not None:
            return fallback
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
        fallback = _rules_after_failure(raw_request, kb, authority, today, wallet_supplied)
        if fallback is not None:
            return fallback
        return IntakeResult(
            runtime_error=f"intake failed: {message}",
            runtime_error_code=llm_error_code(exc),
            needs_clarification=False,
        )

    window = read_date_window(raw_request, today or date.today()) if authority is None else None
    window_notes: list[str] = []
    if window is not None:
        # "A week in March": the traveler gave a window, not days. The cheapest day is found
        # when prices are read; the model's own pick of days would only be a guess.
        earliest, latest, nights = window
        spec = spec.model_copy(
            update={
                "start_date": earliest,
                "end_date": earliest + timedelta(days=nights),
                "date_window_end": latest,
                "unresolved": [item for item in spec.unresolved if "date" not in item.casefold()],
            }
        )
        window_notes.append(window_note(earliest, latest, nights))
    # A model answers with airport codes, which cannot say "Hallstatt". The name wins.
    origin, named = places_named(raw_request)
    # A place the traveler picked from the ones offered wins over any reading of the words.
    named = destination or named
    spec.origin_city = origin or spec.origin_city
    spec.destination_city = named or spec.destination_city
    unresolved = _validate_intake(spec, kb)
    if unresolved:
        return IntakeResult(unresolved=unresolved, needs_clarification=True)
    if (
        authority is None
        and named is None
        and not names_a_destination(raw_request, spec.destination_city)
    ):
        # The request named no place, so the model's pick would be a guess: offer choices.
        ideas = suggest_destinations(raw_request, spec.origin_city, llm)
        return IntakeResult(
            unresolved=[ideas_question(ideas)], needs_clarification=True, destination_ideas=ideas
        )
    return IntakeResult(
        trip_spec=spec, unresolved=[], needs_clarification=False, assumptions=window_notes
    )
