"""Deterministic projection of a confirmed conversational brief.

This module is deliberately data-only.  It is the authority boundary between
the authenticated planning conversation and the existing intake/pipeline: the
LLM still parses the request, but its result must match these confirmed facts
before any inventory adapter can be called.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from agents.places import flight_airports, hotel_search_name
from core.db import KnowledgeBase
from core.models import OptimizationPrefs
from core.trip_models import DraftItinerary, TripSpec
from gateway.travel.contracts import (
    AwardSearchRequest,
    FlightSearchRequest,
    HotelSearchRequest,
    TravelerMix,
)
from planning.contracts import ConfirmedBriefSnapshot, TripBrief

OBJECTIVE_MAP = {
    "lowest_cash": "min_cash_outlay",
    "highest_value": "max_savings",
    "balanced": "max_savings",
    "convenience": "simplicity",
}


class ConfirmedInputMismatchError(ValueError):
    """The intake model contradicted server-confirmed facts."""

    def __init__(self, fields: list[str]) -> None:
        self.fields = tuple(sorted(set(fields)))
        super().__init__("Confirmed trip facts do not match intake: " + ", ".join(self.fields))


@dataclass(frozen=True)
class ConfirmedTripInput:
    snapshot: ConfirmedBriefSnapshot
    raw_request: str
    expected_fields: dict[str, object]
    planner_notes: tuple[str, ...]
    limitations: tuple[str, ...]
    # The TripSpec the confirmed brief denotes. The intake model's reading must agree on the
    # identity fields, and the brief's interests / pace / dietary replace the model's.
    authority: TripSpec


def _canonical_wallet(snapshot: ConfirmedBriefSnapshot) -> dict[str, object]:
    wallet = snapshot.brief.wallet.model_dump(mode="json")
    wallet["card_ids"] = sorted(wallet["card_ids"])
    wallet["points_balances"] = dict(sorted(wallet["points_balances"].items()))
    return wallet


def brief_currency(brief: TripBrief) -> str:
    """The stated budget's currency. Without an amount, a currency on the answer says nothing."""
    budget = brief.budget_and_objective
    if budget is not None and budget.budget_minor is not None:
        return budget.currency
    return brief.home.home_currency


def compile_confirmed_input(snapshot: ConfirmedBriefSnapshot) -> ConfirmedTripInput:
    brief = snapshot.brief
    essentials = brief.trip_essentials
    budget = brief.budget_and_objective
    flight = brief.flight_preferences
    stay = brief.stay_preferences
    rhythm = brief.daily_rhythm
    objective = OBJECTIVE_MAP.get(budget.objective if budget else "balanced", "max_savings")
    cabin = flight.cabin if flight and flight.cabin != "no_preference" else "economy"
    cabin_label = {"premium_economy": "premium", "economy": "economy"}.get(cabin, cabin)
    travelers = essentials.travelers
    limitations = [
        "Provider child/infant age pricing is unverified until its response schema is reviewed.",
        "Baggage, seat, schedule, accessibility, and property-kind preferences "
        "are not guaranteed by the sample gateway.",
    ]
    if budget and budget.points_priority != "best_value":
        limitations.append(
            f"Points preference '{budget.points_priority}' is retained as guidance; "
            "the Kernel cannot express it as a hard inventory filter."
        )
    if essentials.date_flexibility_days:
        limitations.append(
            "Confirmed inventory uses the exact confirmed dates; date flexibility "
            "is not fanned out in this milestone."
        )
    expected = {
        "home_country": brief.home.home_country,
        "origin_city": essentials.origin,
        "destination_city": essentials.destination,
        "start_date": essentials.start_date,
        "end_date": essentials.end_date,
        "travelers": travelers,
        "budget_minor": budget.budget_minor if budget else None,
        "budget_currency": brief_currency(brief),
        "style": budget.travel_style if budget else "balanced",
        "wallet": _canonical_wallet(snapshot),
        "optimization": {"objective": objective},
    }
    payload = {
        "trip": {
            "origin": essentials.origin,
            "destination": essentials.destination,
            "start_date": essentials.start_date.isoformat(),
            "end_date": essentials.end_date.isoformat(),
            "travelers": travelers,
        },
        "home": brief.home.model_dump(mode="json"),
        "wallet": _canonical_wallet(snapshot),
        "preferences": {
            "style": expected["style"],
            "objective": objective,
            "cabin": cabin,
            "max_stops": flight.max_stops if flight else None,
            "rooms": stay.room_count if stay else 1,
            "pace": rhythm.pace if rhythm and rhythm.pace != "no_preference" else "moderate",
            "interests": brief.experiences_and_food.interests if brief.experiences_and_food else [],
        },
    }
    raw_request = "Confirmed trip facts (JSON):\n" + json.dumps(
        payload, sort_keys=True, separators=(",", ":")
    )
    dietary = list(brief.hard_constraints.dietary) if brief.hard_constraints else []
    authority = TripSpec(
        home_country=brief.home.home_country,
        origin_city=essentials.origin,
        destination_city=essentials.destination,
        start_date=essentials.start_date,
        end_date=essentials.end_date,
        travelers=travelers,
        budget_minor=budget.budget_minor if budget else None,
        budget_currency=str(expected["budget_currency"]),
        style=budget.travel_style if budget else "balanced",
        interests=list(brief.experiences_and_food.interests) if brief.experiences_and_food else [],
        pace=rhythm.pace if rhythm and rhythm.pace != "no_preference" else "moderate",
        dietary=dietary,
        wallet=brief.wallet.model_copy(deep=True),
        optimization=OptimizationPrefs(objective=objective),
    )
    notes = (
        f"Confirmed cabin preference: {cabin_label}.",
        f"Confirmed objective: {objective}.",
        *limitations,
    )
    return ConfirmedTripInput(
        snapshot=snapshot,
        raw_request=raw_request,
        expected_fields=expected,
        planner_notes=notes,
        limitations=tuple(limitations),
        authority=authority,
    )


def _actual_fields(spec: TripSpec) -> dict[str, Any]:
    actual: dict[str, Any] = spec.model_dump(mode="python")
    wallet = actual["wallet"]
    wallet["card_ids"] = sorted(wallet["card_ids"])
    wallet["points_balances"] = dict(sorted(wallet["points_balances"].items()))
    return actual


def validate_confirmed_intake(spec: TripSpec, inputs: ConfirmedTripInput) -> TripSpec:
    actual = _actual_fields(spec)
    mismatches: list[str] = []
    for name, expected in inputs.expected_fields.items():
        observed = actual.get(name)
        if name == "optimization":
            observed = {"objective": actual["optimization"]["objective"]}
        if observed != expected:
            mismatches.append(name)
    if mismatches:
        raise ConfirmedInputMismatchError(mismatches)
    return spec


# Airlines usually charge the adult fare from this age.
ADULT_FARE_AGE = 12


def build_inventory_requests(
    inputs: ConfirmedTripInput, itinerary: DraftItinerary
) -> tuple[FlightSearchRequest, HotelSearchRequest]:
    brief = inputs.snapshot.brief
    essentials = brief.trip_essentials
    flight = brief.flight_preferences
    stay = brief.stay_preferences
    party = brief.purpose_and_party
    ages = party.children_ages if party else []
    adults = party.adults if party else essentials.travelers
    infants = sum(age < 2 for age in ages)
    fly_as_adults = sum(age >= ADULT_FARE_AGE for age in ages)
    flyers = TravelerMix(
        adults=adults + fly_as_adults,
        children=len(ages) - infants - fly_as_adults,
        infants=infants,
    )
    guests = TravelerMix(adults=adults, children=len(ages) - infants, infants=infants)
    cabin = (
        flight.cabin
        if flight and flight.cabin != "premium_economy"
        else ("premium" if flight else "economy")
    )
    if cabin == "no_preference":
        cabin = "economy"
    currency = brief_currency(brief)
    leaving, _ = flight_airports(essentials.origin)
    landing, farther = flight_airports(essentials.destination)
    flight_request = FlightSearchRequest(
        origin_airports=leaving,
        destination_airports=landing,
        farther_airports=farther,
        origin=essentials.origin,
        destination=essentials.destination,
        depart_date=essentials.start_date,
        return_date=essentials.end_date,
        travelers=flyers,
        cabin=cabin,
        nonstop_only=bool(flight and flight.max_stops == 0),
        nearby_airports=bool(flight and flight.airport_flexible),
        currency=currency,
    )
    hotel_request = HotelSearchRequest(
        city=hotel_search_name(essentials.destination),
        check_in=essentials.start_date,
        check_out=essentials.end_date,
        travelers=guests,
        children_ages=list(ages),
        rooms=stay.room_count if stay else 1,
        area_ids=[itinerary.hotel_area_id],
        style=(
            brief.budget_and_objective.travel_style if brief.budget_and_objective else "balanced"
        ),
        currency=currency,
    )
    return flight_request, hotel_request


def hotel_area_center(kb: KnowledgeBase, area_id: str) -> tuple[float, float] | None:
    """The middle of an area's mapped places, for a hotel search around it."""
    points = [
        (poi.lat, poi.lon)
        for poi in kb.pois_in_area(area_id)
        if poi.lat is not None and poi.lon is not None
    ]
    if not points:
        return None
    lats, lons = zip(*points, strict=True)
    return round(sum(lats) / len(lats), 5), round(sum(lons) / len(lons), 5)


def build_award_request(flight_request: FlightSearchRequest) -> AwardSearchRequest:
    """The outbound leg of the confirmed flight, in the cabin the traveler chose."""
    return AwardSearchRequest(
        origin=flight_request.origin,
        destination=flight_request.destination,
        origin_airports=flight_request.origin_airports,
        destination_airports=flight_request.destination_airports,
        depart_date=flight_request.depart_date,
        return_date=None,
        travelers=flight_request.travelers,
        cabin=flight_request.cabin,
    )


def build_rental_inventory_request(
    inputs: ConfirmedTripInput, hotel_request: HotelSearchRequest
) -> HotelSearchRequest | None:
    """Only ask for rentals when the traveler explicitly chose a rental style.

    OpenBnB cannot filter by neighborhood; its results are labeled accordingly and
    are not admitted to costing merely because this city-wide search was requested.
    """
    stay = inputs.snapshot.brief.stay_preferences
    if stay is None:
        return None
    styles = {
        item.strip().casefold().replace("-", "_").replace(" ", "_") for item in stay.lodging_styles
    }
    if not styles.intersection(
        {"vacation_rental", "vacation_rentals", "rental", "rentals", "entire_home"}
    ):
        return None
    return hotel_request.model_copy(update={"property_kinds": {"vacation_rental"}, "area_ids": []})
