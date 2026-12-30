"""Only verified dated party totals can enter rental costing."""

from agents.gateway_estimator import _select_rental_candidate
from evals.g3b_support import NOW, payload, request
from evals.test_gateway_pipeline_wiring import _seeded_kb, _spec
from gateway.travel.adapters.openbnb.normalize import parse_search_payload
from gateway.travel.price_scope import hotel_price_scope


def quote():
    return parse_search_payload(payload(), request(), now=NOW, origin="synthetic_fixture").quotes[0]


def test_verified_one_room_total_is_eligible():
    assert hotel_price_scope(quote()).cost_eligible


def test_two_rooms_partial_missing_link_and_before_tax_are_not_eligible():
    q = quote()
    assert not hotel_price_scope(q.model_copy(update={"rooms": 2})).cost_eligible
    for evidence in (
        q.evidence.model_copy(update={"completeness": "partial"}),
        q.evidence.model_copy(update={"deep_link_url": None}),
        q.evidence.model_copy(update={"notes": ["Provider states the total is before taxes."]}),
    ):
        assert not hotel_price_scope(q.model_copy(update={"evidence": evidence})).cost_eligible


def test_cheapest_eligible_rental_and_rating_floor(tmp_path):
    kb = _seeded_kb(tmp_path)
    q = quote()
    cheap = q.model_copy(update={"id": "cheap", "total_minor": q.total_minor - 1000})
    low = q.model_copy(update={"id": "low", "total_minor": 1, "review_score_scaled": 7000})
    winner, diagnostics = _select_rental_candidate([q, low, cheap], _spec(travelers=2), kb, "INR")
    assert winner is not None and winner.id == "cheap"
    assert diagnostics
    unrated = q.model_copy(update={"review_count": 2})
    assert _select_rental_candidate([unrated], _spec(travelers=2), kb, "INR")[0] is None


def test_multiple_rooms_refused_before_search():
    import asyncio

    import pytest

    from gateway.travel.adapters.openbnb.adapter import OpenBnBAdapter
    from gateway.travel.adapters.openbnb.budget import OpenBnBCallBudget
    from gateway.travel.adapters.openbnb.fixture_transport import FixtureOpenBnBTransport
    from gateway.travel.errors import TravelGatewayError

    transport = FixtureOpenBnBTransport(now=lambda: NOW)
    budget = OpenBnBCallBudget()
    adapter = OpenBnBAdapter(
        transport=transport, budget=budget, plan_id="two-rooms", now=lambda: NOW, enabled=True
    )
    with pytest.raises(TravelGatewayError, match="rooms must be 1"):
        asyncio.run(adapter.search_rental_stays(request(rooms=2)))
    assert transport.calls == []
    assert budget.calls_used("two-rooms") == 0


def test_multiple_rooms_fall_back_to_hotel_with_explanation(tmp_path):
    from evals.test_g3b_adapter import _adapter, _Counting, _flight, _run, _service

    transport = _Counting()
    hotel = request(rooms=2, currency="INR", property_kinds={"hotel"})
    rental = hotel.model_copy(update={"property_kinds": {"vacation_rental"}})
    snapshot = _run(_service(tmp_path, _adapter(transport)).search(_flight(), hotel, rental=rental))
    assert transport.calls == 0
    assert any(q.evidence.provider_id.startswith("sample_") for q in snapshot.hotels)
    assert any("two rooms" in d.message.lower() for d in snapshot.diagnostics)
