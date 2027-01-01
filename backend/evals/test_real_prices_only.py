"""The running app shows no made-up price (owner, 2026-12-31)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from agents.estimator import estimate_costed_trip
from agents.models import DraftItinerary, TripSpec
from api.plan_options import plan_options
from core.awards.default_values import POINT_VALUES, default_point_value_micro
from core.db import KnowledgeBase, load_seeded_kb
from core.models import UserWallet

pytestmark = pytest.mark.real_prices_only


@pytest.fixture
def kb(tmp_path: Path) -> KnowledgeBase:
    return load_seeded_kb(tmp_path / "tripwise.sqlite")


def _spec(style: str = "balanced") -> TripSpec:
    return TripSpec(
        origin_city="DEL",
        destination_city="SIN",
        start_date=date(2027, 3, 17),
        end_date=date(2027, 3, 21),
        travelers=2,
        style=style,
        home_country="IN",
        wallet=UserWallet(card_ids=["hdfc-infinia"]),
    )


def _itinerary() -> DraftItinerary:
    stop = {"poi_id": "sg-gardens-by-the-bay", "time_block": "morning", "note": ""}
    day = {"day": 1, "date": date(2027, 3, 17), "items": [stop], "theme": "Gardens"}
    return DraftItinerary.model_validate(
        {"hotel_area_id": "marina_bay", "hotel_area_rationale": "Central", "days": [day]}
    )


def test_no_sample_fare_hotel_or_unsourced_offer_is_loaded(kb: KnowledgeBase) -> None:
    assert not kb.has_sample_prices()
    assert not kb.has_sample_flights_from("DEL")
    assert all(offer.provenance.source_url for offer in kb.offers())
    assert all(poi.price_minor == 0 or poi.provenance.source_url for poi in kb.pois("Singapore"))


def test_the_cards_and_real_exchange_rates_are_still_there(kb: KnowledgeBase) -> None:
    assert kb.has_card("hdfc-infinia")
    rate = kb.fx_rate("SGD", "INR")
    assert rate is not None and "frankfurter" in (rate.provenance.source_url or "")


def test_every_point_value_has_a_source(kb: KnowledgeBase) -> None:
    for card in kb.cards():
        value = kb.best_valuation_obj(card.id)
        assert value is None or value.provenance.source_url or value.path == "cashback", card.id
    assert all(value.source_url.startswith("https://") for value in POINT_VALUES.values())


def test_a_point_nobody_has_valued_has_no_value() -> None:
    assert default_point_value_micro("bilt-rewards", "USD") is None
    assert default_point_value_micro("krisflyer", "USD") is None  # no rate given to convert with
    assert default_point_value_micro("krisflyer", "INR") == 1_100_000


@pytest.mark.parametrize("style", ["budget", "balanced", "luxury"])
def test_a_trip_without_live_prices_has_no_invented_cost(kb: KnowledgeBase, style: str) -> None:
    result = estimate_costed_trip(
        _spec(style),
        _itinerary(),
        kb,
        booking_date=date(2027, 1, 2),
    )
    # The garden stays in the plan; its ticket price has no source, so no amount is shown for it.
    assert [(line.id, line.amount_minor) for line in result.costed_trip.lines] == [
        ("poi:sg-gardens-by-the-bay", 0)
    ]
    said = " ".join(result.assumptions)
    for part in ("flight price", "hotel price", "daily costs"):
        assert part in said
    assert "sample" not in said.lower()


def test_the_form_promises_prices_only_while_live_search_is_on(
    kb: KnowledgeBase, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("TRIPWISE_GATEWAY_LIVE_ENABLED", "TRIPWISE_KIWI_LIVE_ENABLED"):
        monkeypatch.delenv(name, raising=False)
    assert not any(place.prices_available for place in plan_options(kb).origins)
    monkeypatch.setenv("TRIPWISE_GATEWAY_LIVE_ENABLED", "1")
    monkeypatch.setenv("TRIPWISE_KIWI_LIVE_ENABLED", "1")
    options = plan_options(kb)
    assert all(place.prices_available for place in [*options.origins, *options.destinations])
