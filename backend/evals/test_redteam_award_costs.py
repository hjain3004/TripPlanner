"""Award funding comparisons account for consumed points and legal transfers."""
from datetime import date

from core.awards.contracts import BuyPointsOffer
from core.awards.roadmap import build_award_booking_roadmap
from core.models import Provenance


def _offer() -> BuyPointsOffer:
    return BuyPointsOffer(
        program_id="qatar-avios", base_price_per_1000_minor=2000, currency="USD",
        bonus_bp=0, min_purchase_points=1000, increment_points=1000,
        annual_purchase_cap_points=250000,
        provenance=Provenance(source_url="https://example.invalid", source_type="manual_curation",
                              last_verified=date(2026, 12, 1), verified_by="UNVERIFIED",
                              needs_verification=True, confidence=0.8),
    )


def _plan(**kwargs: object):
    common = dict(origin="JFK", destination="DOH", cabin="economy",
                  travel_date=date(2027, 6, 15), booking_date=date(2027, 1, 15),
                  currency="USD", booking_program_id="qatar-avios",
                  source_program_id="chase-ur", buy_points_offers=[_offer()])
    return build_award_booking_roadmap(**(common | kwargs))


def test_held_target_miles_have_opportunity_cost() -> None:
    result = _plan(cash_fare_minor=20000, miles_required=50000, taxes_yq_minor=10000,
                   wallet_source_balances={"qatar-avios": 49000, "chase-ur": 1000},
                   source_baseline_value_micro=10000)
    assert result.recommended_funding_mode == "CASH"
    assert result.effective_cash_outlay_minor == 20000


def test_hybrid_includes_consumed_source_value() -> None:
    result = _plan(cash_fare_minor=100000, miles_required=50000, taxes_yq_minor=10000,
                   wallet_source_balances={"chase-ur": 40000},
                   source_baseline_value_micro=15000)
    assert result.recommended_funding_mode == "HYBRID_TOP_UP"
    assert result.effective_cash_outlay_minor == 90000
    assert result.net_savings_minor == 10000


def test_hybrid_transfers_only_whole_increments() -> None:
    result = _plan(cash_fare_minor=100000, miles_required=20500, taxes_yq_minor=5000,
                   wallet_source_balances={"chase-ur": 15500}, transfer_increment=1000,
                   source_baseline_value_micro=10000)
    assert result.recommended_funding_mode == "HYBRID_TOP_UP"
    assert result.source_points_needed == 15000
    assert any("6,000" in str(step) for step in result.steps)


def test_transfer_never_goes_below_the_program_minimum() -> None:
    result = _plan(cash_fare_minor=200000, miles_required=50000, taxes_yq_minor=5000,
                   wallet_source_balances={"qatar-avios": 49000, "chase-ur": 10000},
                   transfer_increment=1000, min_transfer=5000,
                   source_baseline_value_micro=100)
    assert result.recommended_funding_mode == "TRANSFER_EXISTING"
    assert result.source_points_needed == 5000


def test_hybrid_is_not_offered_below_the_program_minimum() -> None:
    result = _plan(cash_fare_minor=200000, miles_required=50000, taxes_yq_minor=5000,
                   wallet_source_balances={"chase-ur": 4000},
                   transfer_increment=1000, min_transfer=5000,
                   source_baseline_value_micro=100)
    assert result.recommended_funding_mode == "BUY_POINTS"
    assert result.source_points_needed == 0
