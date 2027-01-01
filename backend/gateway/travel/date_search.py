"""The day in a travel window with the lowest live flight price.

A traveler who says "a week in March" gave a window, not days. A few departure days spread
across the window are priced with the live flight source, one search each, and the
cheapest is used. Every search counts toward the daily limit on live searches, so the
number of days tried is small and set by ``TRIPWISE_WINDOW_DEPARTURES`` (3 unless set).
No price is ever made up: with live prices off, or no fare found, the trip leaves on the
first day of the window and says so.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from gateway.travel.contracts import FlightQuote, FlightSearchRequest
from gateway.travel.errors import TravelGatewayError
from gateway.travel.live_orchestrator import (
    GatewayProviderFactories,
    _build_default_kiwi,
    run_coro_sync,
)
from gateway.travel.registry import TravelProviderRegistry, get_default_travel_registry

DEPARTURES_ENV = "TRIPWISE_WINDOW_DEPARTURES"
DEFAULT_DEPARTURES = 3
MOST_DEPARTURES = 7


def departures_to_try(env: Mapping[str, str] | None = None) -> int:
    raw = (os.environ if env is None else env).get(DEPARTURES_ENV, "").strip()
    try:
        value = int(raw)
    except ValueError:
        return DEFAULT_DEPARTURES
    return min(max(value, 1), MOST_DEPARTURES)


def candidate_departures(earliest: date, latest: date, count: int) -> list[date]:
    """Up to ``count`` days from ``earliest`` to ``latest``, evenly spread, both ends included."""
    span = (latest - earliest).days
    if span <= 0 or count <= 1:
        return [earliest]
    steps = min(count, span + 1) - 1
    return sorted({earliest + timedelta(days=round(span * i / steps)) for i in range(steps + 1)})


@dataclass(frozen=True)
class WindowChoice:
    depart: date
    fare: FlightQuote | None
    looked: int
    note: str


def _cheapest(quotes: list[FlightQuote], currency: str) -> FlightQuote | None:
    usable = [quote for quote in quotes if quote.currency == currency]
    return min(usable, key=lambda quote: (quote.total_minor, quote.id), default=None)


def cheapest_departure(
    request: FlightSearchRequest,
    *,
    latest_end: date,
    nights: int,
    country: str,
    plan_id: str,
    now: Callable[[], datetime],
    registry: TravelProviderRegistry | None = None,
    factories: GatewayProviderFactories | None = None,
    budget_db_path: Path | str | None = None,
    env: Mapping[str, str] | None = None,
) -> WindowChoice:
    """Price a few departure days in the window and pick the cheapest one."""
    earliest = request.depart_date
    latest_start = latest_end - timedelta(days=nights)
    days = candidate_departures(earliest, latest_start, departures_to_try(env))
    if len(days) == 1:
        return WindowChoice(earliest, None, 0, "")
    resolved = registry or get_default_travel_registry()
    flight_sources = resolved.select_providers(
        active_profile="student_noncommercial", domain="flight", country=country
    )
    if not any(entry.provider_id == "kiwi" for entry in flight_sources):
        return WindowChoice(
            earliest,
            None,
            0,
            "Live flight prices are off, so the trip leaves on the first day of your window.",
        )
    builder = (factories or GatewayProviderFactories()).kiwi or _build_default_kiwi
    adapter = builder(plan_id, now, True, budget_db_path)
    best: tuple[date, FlightQuote] | None = None
    looked = 0
    for day in days:
        asked = request.model_copy(
            update={
                "depart_date": day,
                "return_date": day + timedelta(days=nights) if request.return_date else None,
            }
        )
        try:
            quotes = run_coro_sync(adapter.search_flights(asked))
        except TravelGatewayError as exc:
            if exc.code == "budget_exhausted":
                break
            continue
        looked += 1
        fare = _cheapest(list(quotes), request.currency)
        if fare is not None and (best is None or fare.total_minor < best[1].total_minor):
            best = (day, fare)
    if best is None:
        return WindowChoice(
            earliest,
            None,
            looked,
            "No live flight price was found in your window, so the trip leaves on its first day.",
        )
    return WindowChoice(
        best[0],
        best[1],
        looked,
        f"Of {looked} days we priced in your window, {best[0]:%-d %B} had the lowest flight "
        "price, so the trip leaves that day.",
    )
