"""Money, currency and traveler inputs that used to give wrong or misleading answers.

Expected amounts are worked out by hand from the inputs, not with the helpers under test.
"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from agents.confirmed_trip import build_inventory_requests, compile_confirmed_input
from agents.gateway_estimator import estimate_confirmed_inventory
from agents.models import FinalReport, HotelSelectionRecord
from agents.no_model import DeterministicLLMClient
from agents.pipeline import run_pipeline
from agents.post_plan_execution import (
    recompute_confirmed_edit,
    recompute_hotel_selection,
    refresh_provider_inventory,
    spec_for_brief,
)
from agents.request_parser import parse_trip_request
from api.advisor import get_advisor_date
from api.confirmed_planning import build_travel_service
from api.main import app
from api.post_plan import _matches_retained_flight_request
from core.awards.deal_finder import DealFinderRequest
from core.awards.distance_charts import DEFAULT_OPERATIONAL_RULES
from core.awards.reality_profiles import check_deprecated_or_blocked_path
from core.db import SEEDS_DIR, KnowledgeBase, load_kb, seed_database
from core.models import (
    AwardChartEntry,
    AwardTarget,
    Card,
    Channel,
    CostedTrip,
    EarnRate,
    FxRate,
    LoyaltyProgram,
    Offer,
    OfferKind,
    PointValuation,
    Provenance,
    RedemptionPath,
    RewardCap,
    RewardRule,
    SpendCategory,
    SpendLineItem,
    TransferEdge,
    UserWallet,
)
from core.optimizer import optimize
from core.optimizer.milestones import SpendMilestone
from core.optimizer.milp_solver import MilestoneSolution, PointFloor, optimize_trip
from core.optimizer.wording import rupees
from core.transfer.arithmetic import (
    convert_minor,
    opportunity_cost_minor,
    redemption_value_micro,
)
from core.transfer.pooling import PoolingConfig, solve_pooled_transfer
from core.trip_models import RemoveItem
from evals.a4_support import csrf, signed_in_client
from evals.cp4_support import make_brief
from gateway.travel.contracts import (
    EvidenceMeta,
    FlightQuote,
    FlightSearchRequest,
    FlightSegment,
    HotelSearchRequest,
    TravelerMix,
)
from gateway.travel.service import TravelInventoryService
from planning.answers import InterviewAnswer, PurposePartyPayload, QuestionId
from planning.contracts import ConfirmedBriefSnapshot
from planning.post_plan import BriefPatch, PatchEntry, ProviderInvalidatingChange

PROV = Provenance(
    source_type="manual_curation",
    last_verified=date(2026, 7, 24),
    verified_by="UNVERIFIED",
    needs_verification=True,
    confidence=0.8,
)
TODAY = date(2026, 12, 27)


@pytest.fixture
def client() -> Any:
    app.dependency_overrides[get_advisor_date] = lambda: TODAY
    yield TestClient(app)
    app.dependency_overrides.clear()


# --- currencies without two decimals ------------------------------------------------------


def _rate(base: str, quote: str, micro: int) -> FxRate:
    return FxRate(base=base, quote=quote, rate_micro=micro, as_of=TODAY, provenance=PROV)


def test_yen_and_dinar_amounts_use_their_own_decimals() -> None:
    assert convert_minor(10_000, _rate("USD", "JPY", 150_000_000)) == 15_000
    assert convert_minor(15_000, _rate("JPY", "INR", 560_000)) == 840_000
    assert convert_minor(10_000, _rate("KWD", "USD", 3_250_000)) == 3_250
    assert opportunity_cost_minor(50_000, 1_500_000, "JPY") == 75_000
    assert redemption_value_micro(300_000, 15_000, 50_000, "JPY") == 5_700_000
    assert opportunity_cost_minor(50_000, 1_500_000) == 7_500_000  # ₹75,000 in paise


def test_jal_cancellation_fee_is_3100_yen() -> None:
    rules = DEFAULT_OPERATIONAL_RULES["jal-mileage-bank"]
    assert (rules.cancel_fee_minor, rules.cancel_fee_currency) == (3_100, "JPY")


def test_yen_roadmap_recommends_the_cheaper_award(client: Any) -> None:
    answer = client.post(
        "/advisor/award-roadmap",
        json={
            "origin": "HND",
            "destination": "SIN",
            "cabin": "business",
            "travel_date": "2027-03-10",
            "cash_fare_minor": 300_000,
            "currency": "JPY",
            "booking_program_id": "jal-mileage-bank",
            "miles_required": 50_000,
            "taxes_yq_minor": 15_000,
            "wallet_source_balances": {"jal-mileage-bank": 60_000},
            "source_baseline_value_micro": 1_500_000,
        },
    )
    assert answer.status_code == 200, answer.text
    assert '"net_savings_minor":210000' in answer.text


def test_yen_hotel_advice_uses_whole_yen(client: Any) -> None:
    stay = {
        "kind": "luxury_stay",
        "program_id": "world-of-hyatt",
        "nightly_cash_rates_minor": [50_000, 50_000],
        "nightly_points": [25_000, 25_000],
        "currency": "JPY",
        "hotel_point_value_micro_major": 1_500_000,
    }
    lux = client.post("/advisor/hotel-arbitrage", json=stay).json()["luxury_stay"]
    assert lux["best_option_kind"] == "points"
    split = client.post(
        "/advisor/hotel-arbitrage",
        json={
            "kind": "cap_split",
            "nightly_rates_minor": [15_000],
            "currency": "JPY",
            "portal_accelerated_earn": {"points": 1, "per_amount_minor": 100, "currency": "JPY"},
            "portal_base_earn": {"points": 1, "per_amount_minor": 100, "currency": "JPY"},
            "portal_bonus_cap_points": 0,
            "portal_card_point_value_micro_major": 0,
            "hotel_chain_points_per_eur_or_usd_block": 10,
            "hotel_chain_block_fx_currency_minor": 100,
            "fx_pegged_to_home_micro": 150_000_000,
        },
    ).json()["cap_split"]
    assert '"hotel_loyalty_points_earned": 1000' in json.dumps(split)
    wrong = client.post("/advisor/hotel-arbitrage", json={**stay, "minor_per_major": 100})
    assert wrong.status_code == 422


# --- transfers ------------------------------------------------------------------------------


def _edge(source: str, **changes: Any) -> TransferEdge:
    fields: dict[str, Any] = {
        "id": f"e-{source}",
        "from_id": source,
        "to_id": "miles",
        "ratio_from": 1,
        "ratio_to": 1,
        "min_transfer": 1_000,
        "increment": 1_000,
        "transfer_time_hours_typical": 1,
        "transfer_time_hours_max": 2,
        "provenance": PROV,
    }
    return TransferEdge(**{**fields, **changes})


def _pooled(
    edges: list[TransferEdge],
    balances: dict[str, int],
    values: dict[str, int],
    miles: int,
    currency: str = "INR",
    **config: Any,
) -> Any:
    return solve_pooled_transfer(
        award=AwardChartEntry(
            id="award",
            program_id="miles",
            origin="DEL",
            destination="SIN",
            cabin="business",
            trip_type="one_way",
            miles_cost=miles,
            fees_minor=15_000,
            fees_currency=currency,
            provenance=PROV,
        ),
        target=AwardTarget(
            origin="DEL",
            destination="SIN",
            cabin="business",
            trip_type="one_way",
            travelers=1,
            home_currency=currency,
        ),
        program=LoyaltyProgram(id="miles", kind="airline", name="Miles", provenance=PROV),
        wallet=UserWallet(card_ids=[], points_balances=balances),
        edges=edges,
        bonuses=[],
        baseline_valuations=values,
        award_total_fees_minor=15_000,
        cash_price_minor=200_000,
        config=PoolingConfig(**config),
    )


def test_yen_pooling_picks_the_source_that_really_costs_less() -> None:
    found = _pooled(
        [_edge("a"), _edge("b")],
        {"a": 40_000, "b": 40_000},
        {"a": 1_000_000, "b": 1_200_000},
        40_000,
        "JPY",
        edge_fixed_fees_minor={"e-a": 50_000},
    )
    assert found.consumed_by_currency == {"b": 40_000}
    assert found.plan.effective_redemption_cost_minor == 48_000 + 15_000


def test_a_three_to_one_transfer_may_round_down() -> None:
    edge = _edge("a", ratio_from=3)
    found = _pooled([edge], {"a": 2_000}, {"a": 10_000}, 600)
    assert [(s.amount_source, s.amount_dest) for s in found.plan.steps] == [(2_000, 666)]
    assert found.plan.leftover_miles == 66
    assert _pooled([edge], {"a": 2_000}, {"a": 10_000}, 667) is None


def test_rounded_transfers_match_trying_every_amount() -> None:
    a, b = _edge("a", ratio_from=3), _edge("b", ratio_from=5, ratio_to=2, min_transfer=2_000)
    values = {"a": 700_000, "b": 900_000}
    for need in (333, 700, 1_333, 2_100, 3_400):
        costs = [
            i * 70_000 + j * 90_000
            for i in range(8)
            for j in (0, *range(2, 8))
            if i * 1_000 // 3 + j * 1_000 * 2 // 5 >= need
        ]
        found = _pooled([a, b], {"a": 7_000, "b": 7_000}, values, need)
        if not costs:
            assert found is None
        else:
            assert found.plan.effective_redemption_cost_minor - 15_000 == min(costs)


def test_an_absurd_transfer_fee_is_refused_without_solver_details() -> None:
    with pytest.raises(ValidationError):
        PoolingConfig(edge_fixed_fees_minor={"e": 10**19})
    with pytest.raises(ValueError, match="too large to plan with"):
        _pooled([_edge("a")], {"a": 10**12}, {"a": 10**19}, 1_000)


# --- one currency per trip, valid amounts -----------------------------------------------------


def _line(line_id: str, category: SpendCategory, amount: int = 1_000, **more: Any) -> SpendLineItem:
    fields: dict[str, Any] = {
        "id": line_id,
        "label": line_id,
        "category": category,
        "amount_minor": amount,
        "currency": "INR",
        "available_channels": [Channel.OTA_GENERIC],
    }
    return SpendLineItem(**{**fields, **more})


def _trip(*lines: SpendLineItem, **more: Any) -> CostedTrip:
    return CostedTrip(
        booking_date=date(2026, 8, 1), trip_start_date=date(2026, 9, 1), lines=list(lines), **more
    )


def _card(card_id: str) -> Card:
    return Card(
        id=card_id,
        issuer=card_id,
        network="visa",
        country="IN",
        name=card_id,
        annual_fee_minor=0,
        fee_currency="INR",
        forex_markup_bp=0,
        forex_markup_tax_bp=0,
        base_earn=EarnRate(points=1, per_amount_minor=100, currency="INR"),
        provenance=PROV,
    )


def _value(card_id: str) -> PointValuation:
    return PointValuation(
        id=f"v-{card_id}",
        card_id=card_id,
        path=RedemptionPath.CASHBACK,
        value_micro_major_per_point=10_000,
        currency="INR",
        provenance=PROV,
    )


def _capped(rule_id: str, card_id: str, category: SpendCategory, points: int, cap: int, **more: Any) -> RewardRule:  # noqa: E501
    return RewardRule(
        id=rule_id,
        card_id=card_id,
        description=rule_id,
        earn=EarnRate(points=points, per_amount_minor=more.pop("per", 100), currency="INR"),
        categories=[category],
        cap=RewardCap(max_points=cap, period="calendar_month", shared_cap_group="pool"),
        provenance=PROV,
    )


def _flat(offer_id: str, category: SpendCategory, off: int, currency: str = "INR") -> Offer:
    return Offer(
        id=offer_id,
        title=offer_id,
        kind=OfferKind.INSTANT_DISCOUNT,
        merchant="M",
        card_ids=["card-y"],
        channels=[Channel.OTA_GENERIC],
        categories=[category],
        discount_flat_minor=off,
        currency=currency,
        valid_to=date(2027, 12, 31),
        stacking_class="bank_offer",
        uses_per_card=1,
        provenance=PROV,
    )


def _kb(cards: list[str], rules: list[RewardRule], offers: list[Offer]) -> KnowledgeBase:
    return KnowledgeBase.from_models(
        cards=[_card(c) for c in cards],
        reward_rules=rules,
        offers=offers,
        point_valuations=[_value(c) for c in cards],
    )


def test_a_trip_with_two_currencies_is_refused() -> None:
    kb = _kb(["card-y"], [], [])
    trip = _trip(
        _line("a", SpendCategory.FLIGHTS), _line("b", SpendCategory.HOTELS, currency="USD")
    )
    with pytest.raises(ValueError, match="convert it first"):
        optimize(trip, UserWallet(card_ids=["card-y"]), kb)
    with pytest.raises(ValueError, match="convert it first"):
        optimize_trip(trip, UserWallet(card_ids=["card-y"]), kb, gamma=1)
    with pytest.raises(ValueError, match="unknown currency"):
        optimize(
            _trip(_line("a", SpendCategory.FLIGHTS, currency="ZZZ"), home_currency="ZZZ"),
            UserWallet(card_ids=[]),
            kb,
        )


def test_an_offer_in_another_currency_never_applies() -> None:
    line = _line("a", SpendCategory.FLIGHTS, merchant_hint="M")
    for currency, applied in (("INR", ["o"]), ("USD", [])):
        kb = _kb(["card-y"], [], [_flat("o", SpendCategory.FLIGHTS, 50, currency)])
        result = optimize(_trip(line), UserWallet(card_ids=["card-y"]), kb)
        assert [o.offer_id for o in result.assignments[0].offers_applied] == applied


def test_negative_spend_and_balances_are_refused(client: Any) -> None:
    with pytest.raises(ValidationError):
        _line("a", SpendCategory.FLIGHTS, -1)
    with pytest.raises(ValidationError):
        UserWallet(card_ids=[], points_balances={"voyager-prime": -1})
    deals = client.post(
        "/advisor/deals",
        json={
            "origin_or_region": "JFK",
            "destination_or_region": "CDG",
            "travel_date": "2027-03-10",
            "wallet_balances": {"flying-blue": -50_000},
        },
    )
    assert deals.status_code == 422


# --- second-best choices and milestones ---------------------------------------------------------


def test_a_card_listed_twice_is_not_its_own_runner_up() -> None:
    assert UserWallet(card_ids=["b", "a", "b"]).card_ids == ["b", "a"]


def test_runner_up_is_looked_up_again_after_a_swap() -> None:
    flights, hotels = SpendCategory.FLIGHTS, SpendCategory.HOTELS
    kb = _kb(
        ["card-x", "card-y"],
        [
            _capped("r-a", "card-x", flights, 10, 101),
            _capped("r-b", "card-x", hotels, 101, 101, per=1_000),
        ],
        [_flat("off-a", flights, 10), _flat("off-b", hotels, 90)],
    )
    trip = _trip(_line("la", flights, merchant_hint="M"), _line("lb", hotels, merchant_hint="M"))
    result = optimize(trip, UserWallet(card_ids=["card-x", "card-y"]), kb)
    chosen = {a.line.id: (a.card_id, a.benefit_minor) for a in result.assignments}
    assert chosen == {"la": ("card-x", 100), "lb": ("card-y", 99)}
    for row in result.assignments:
        assert row.runner_up is not None
        assert row.runner_up.card_id != row.card_id
        assert 0 < row.runner_up.delta_minor


def test_too_many_lines_on_one_limit_are_not_called_optimal() -> None:
    dining, flights = SpendCategory.DINING, SpendCategory.FLIGHTS
    kb = _kb(
        ["card-x"],
        [_capped("d", "card-x", dining, 5, 100), _capped("f", "card-x", flights, 10, 100)],
        [],
    )
    wallet = UserWallet(card_ids=["card-x"])

    def solve(count: int) -> MilestoneSolution:
        meals = [_line(f"a{n}", dining) for n in range(count)]
        result = optimize_trip(
            _trip(*meals, _line("z", flights)),
            wallet,
            kb,
            gamma=1,
            point_values={"card-x": PointFloor("card-x", 10_000, 10_000, PROV)},
        )
        assert isinstance(result, MilestoneSolution)
        return result

    assert solve(8).status == "heuristic_order"
    assert solve(2).status == "optimal"


@pytest.mark.parametrize("prior", [10_000, 12_000])
def test_a_milestone_already_reached_adds_nothing(prior: int) -> None:
    result = optimize_trip(
        _trip(_line("a", SpendCategory.DINING), _line("b", SpendCategory.FLIGHTS)),
        UserWallet(card_ids=["card-x"]),
        _kb(["card-x"], [], []),
        (
            SpendMilestone(
                card_id="card-x",
                threshold_minor=10_000,
                prior_spend_minor=prior,
                fee_waiver_minor=500_000,
                eligible_categories=(SpendCategory.FLIGHTS,),
                period_type="annual",
                provenance=PROV,
            ),
        ),
    )
    assert isinstance(result, MilestoneSolution)
    assert result.achieved_milestones == ()
    assert result.objective_scaled == (10 + 10) * 100_000


# --- award deals ----------------------------------------------------------------------------------


def _deals(client: Any, **more: Any) -> Any:
    return client.post(
        "/advisor/deals",
        json={
            "origin_or_region": "JFK",
            "destination_or_region": "CDG",
            "cabin": "business",
            "travel_date": "2027-03-10",
            "wallet_balances": {"flying-blue": 300_000},
            **more,
        },
    )


def test_points_without_a_given_value_are_not_treated_as_worthless(client: Any) -> None:
    for values in ({"axis-atlas": 800_000}, None):
        body = _deals(client, home_currency="INR", baseline_valuations_micro=values).json()
        deal = next(
            d for d in body["deal_result"]["deals"] if d["funding_mode"] == "EXISTING_BALANCE"
        )
        # ₹1.00 a mile (travelwith.cc), in paise
        assert deal["points_opportunity_cost_minor"] == deal["miles_required"] * 100


def test_groups_without_an_adult_or_with_two_stories_are_refused(client: Any) -> None:
    for party in (
        {"travelers": 2, "passenger_ages": [5, 7]},
        {"travelers": 2, "child_travelers_2_to_11": 2},
        {"travelers": 2, "child_travelers_2_to_11": 1, "passenger_ages": [30, 35]},
    ):
        assert _deals(client, **party).status_code == 422, party
        with pytest.raises(ValidationError):
            DealFinderRequest(
                origin_or_region="JFK",
                destination_or_region="CDG",
                cabin="business",
                travel_date=date(2027, 3, 10),
                **party,
            )
    parsed = parse_trip_request(
        "DEL to SIN 2027-03-10 to 2027-03-15 for 0 adults and 2 children", load_kb(), today=TODAY
    )
    assert parsed.unresolved == ["at least one adult must be traveling"]


def test_a_baby_priced_as_an_adult_is_explained(client: Any) -> None:
    deals = _deals(client, travelers=2, passenger_ages=[30, 0]).json()["deal_result"]["deals"]
    assert deals
    assert all(any("under 2" in note for note in deal["gotchas"]) for deal in deals)


@pytest.mark.parametrize("program", ["miles-and-more", "aeroplan"])
def test_first_class_on_an_unknown_airline_is_not_called_eligible(program: str) -> None:
    check = check_deprecated_or_blocked_path(
        booking_program_id=program, cabin="first", booking_date=TODAY, passenger_ages=[35]
    )
    assert check.eligibility_status == "eligibility_unknown"
    assert check.clarifications_needed


# --- interview answers ---


@pytest.mark.parametrize("age", [-5, 18])
def test_a_childs_age_is_0_to_17(age: int) -> None:
    with pytest.raises(ValidationError):
        PurposePartyPayload(purpose="leisure", adults=1, children_ages=[age])


def test_a_trip_in_the_past_is_refused_but_yesterday_somewhere_is_not() -> None:
    def answer(start: date) -> InterviewAnswer:
        return InterviewAnswer(
            question_id=QuestionId.TRIP_ESSENTIALS,
            payload={  # type: ignore[arg-type]
                "origin": "DEL",
                "destination": "SIN",
                "start_date": start,
                "end_date": start + timedelta(days=4),
                "travelers": 1,
            },
            client_event_id="e",
            answered_at=datetime(2026, 12, 27, 5, tzinfo=UTC),
        )

    with pytest.raises(ValidationError, match="already passed"):
        answer(date(2020, 1, 1))
    assert answer(date(2026, 12, 26)).payload is not None


def test_the_planner_says_plainly_that_a_start_date_has_passed(tmp_path: Path) -> None:
    client, _store = signed_in_client(tmp_path, email="past-date@example.com")
    session = client.post("/planning/sessions", headers=csrf(client)).json()
    answer = client.post(
        f"/planning/sessions/{session['id']}/answers",
        headers=csrf(client),
        json={
            "question_id": "trip_essentials",
            "expected_version": session["version"],
            "client_event_id": "past",
            "payload": {
                "origin": "DEL",
                "destination": "SIN",
                "start_date": "2020-01-01",
                "end_date": "2020-01-05",
                "travelers": 1,
            },
        },
    )
    assert answer.status_code == 422
    assert answer.json()["detail"] == {
        "code": "INVALID_ANSWER",
        "message": "The start date 2020-01-01 has already passed.",
    }


# --- connecting flights ---

REQUEST = FlightSearchRequest(
    origin="DEL",
    destination="SIN",
    depart_date=date(2027, 2, 10),
    return_date=date(2027, 2, 14),
    travelers=TravelerMix(adults=1),
    cabin="economy",
    currency="INR",
)


def _leg(origin: str, destination: str, day: int, hour: int) -> FlightSegment:
    start = datetime(2027, 2, day, hour, tzinfo=UTC)
    return FlightSegment(
        origin=origin,
        destination=destination,
        departure_at=start,
        arrival_at=start + timedelta(hours=3),
        marketing_airline="Test",
        flight_number=f"T{origin}{destination}",
        cabin="economy",
        duration_min=180,
    )


def _quote(*legs: FlightSegment) -> FlightQuote:
    now = datetime(2026, 12, 27, tzinfo=UTC)
    return FlightQuote(
        id="-".join(leg.flight_number for leg in legs),
        segments=list(legs),
        trip_type="round_trip",
        travelers=REQUEST.travelers,
        total_minor=1,
        currency="INR",
        evidence=EvidenceMeta(
            provider_id="fixture",
            retrieved_at=now,
            status="cached",
            terms_version="v1",
            completeness="complete",
            needs_verification=True,
        ),
    )


OVERNIGHT = _quote(
    _leg("DEL", "BKK", 10, 3),
    _leg("BKK", "SIN", 10, 9),
    _leg("SIN", "BKK", 14, 20),
    _leg("BKK", "DEL", 15, 2),
)


def test_a_connection_that_lands_the_next_day_matches_the_return_date() -> None:
    assert _matches_retained_flight_request(OVERNIGHT, REQUEST)


def test_search_keeps_connecting_flights_and_drops_wrong_routes() -> None:
    wrong = _quote(_leg("DEL", "BKK", 10, 3), _leg("HKT", "SIN", 10, 9), _leg("SIN", "DEL", 14, 9))

    class Adapter:
        capabilities = SimpleNamespace(source_currency_alternatives=False)

        async def search_flights(self, _request: Any) -> list[FlightQuote]:
            return [OVERNIGHT, wrong]

    class Service(TravelInventoryService):
        def _eligible(self, domain: str) -> Any:
            return [("fixture", Adapter())] if domain == "flight" else []

    hotel = HotelSearchRequest(
        city="SIN",
        check_in=REQUEST.depart_date,
        check_out=date(2027, 2, 14),
        travelers=REQUEST.travelers,
        rooms=1,
        style="balanced",
        currency="INR",
    )
    service = Service.__new__(Service)
    service.now = lambda: datetime(2026, 12, 27, tzinfo=UTC)
    found = asyncio.run(service.search(REQUEST, hotel, domains={"flight"}))
    assert [quote.id for quote in found.flights] == [OVERNIGHT.id]


def test_rupees_never_round_a_loss_up() -> None:
    assert [rupees(n) for n in (-1, -150, 150, -10_000_000)] == ["-₹0", "-₹1", "₹1", "-₹1,00,000"]


# --- changing a finished plan ---


@pytest.fixture
def finished(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[KnowledgeBase, FinalReport]:
    monkeypatch.setattr("agents.retrieval.default_catalog_root", lambda: tmp_path)
    seed_database(SEEDS_DIR, tmp_path / "kb.sqlite")
    kb = load_kb(tmp_path / "kb.sqlite")
    report = run_pipeline(
        raw_request="DEL to SIN, 2026-11-01 to 2026-11-05, 2 travelers, food",
        kb=kb,
        llm=DeterministicLLMClient(),
        booking_date=date(2026, 10, 24),
        trace_dir=tmp_path / "traces",
    ).report
    assert report is not None
    return kb, report


FOUND = datetime(2026, 10, 24, 12, tzinfo=UTC)


def test_a_chosen_hotel_survives_a_new_flight_search(
    finished: tuple[KnowledgeBase, FinalReport],
) -> None:
    kb, report = finished
    chosen = HotelSelectionRecord(
        source="user_provided_total",
        amount_minor=123_400,
        currency="INR",
        covers="4 nights",
        recorded_at=FOUND,
        recorded_by="traveler",
        session_id="s",
    )
    line = next(x for x in report.costed_trip.lines if x.category is SpendCategory.HOTELS)
    report = recompute_hotel_selection(
        report,
        hotel_line=line.model_copy(update={"amount_minor": 123_400}),
        record=chosen,
        kb=kb,
        now=FOUND,
    )
    entry = PatchEntry(
        question_id=QuestionId.TRIP_ESSENTIALS, payload=make_brief().trip_essentials
    )
    after = refresh_provider_inventory(
        report,
        ProviderInvalidatingChange(patch=BriefPatch(entries=[entry])),
        brief=make_brief(),
        retained_snapshot=None,
        kb=kb,
        now=FOUND,
        inventory_service=build_travel_service(kb, plan_id="t:hotel", now=lambda: FOUND),
        requested_domains={"flight"},
    ).report
    hotels = [x for x in after.costed_trip.lines if x.category is SpendCategory.HOTELS]
    assert [x.amount_minor for x in hotels] == [123_400]
    assert after.hotel_selection == chosen


def test_an_expired_price_stops_being_called_live_after_an_edit(
    finished: tuple[KnowledgeBase, FinalReport],
) -> None:
    kb, report = finished
    spec = spec_for_brief(report.trip_spec, make_brief())
    flight, hotel = build_inventory_requests(
        compile_confirmed_input(
            ConfirmedBriefSnapshot(revision=1, brief=make_brief(), confirmed_at=FOUND)
        ),
        report.itinerary,
    )
    snapshot = asyncio.run(
        build_travel_service(kb, plan_id="t:live", now=lambda: FOUND).search(flight, hotel)
    )
    summary = estimate_confirmed_inventory(
        spec, report.itinerary, kb, snapshot, booking_date=FOUND.date()
    ).summary
    assert summary.hotel is not None
    live = summary.hotel.model_copy(
        update={
            "status": "live",
            "retrieved_at": FOUND,
            "expires_at": FOUND + timedelta(minutes=15),
        }
    )
    report = report.model_copy(
        update={"travel_inventory": summary.model_copy(update={"hotel": live})}
    )
    stop = report.itinerary.days[0].items[0].poi_id
    assert stop is not None
    edit = RemoveItem(poi_id=stop, day_index=0)

    def status(minutes: int) -> str:
        changed = recompute_confirmed_edit(
            report, edit, kb=kb, now=FOUND + timedelta(minutes=minutes)
        )
        assert changed.travel_inventory is not None and changed.travel_inventory.hotel is not None
        return changed.travel_inventory.hotel.status

    assert status(5) == "live"
    assert status(16) == "stale"
