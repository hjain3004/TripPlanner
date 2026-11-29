"""Pure deterministic partner award intelligence, buy-points math, and booking roadmaps."""

from __future__ import annotations

from core.awards.buy_points import BuyPointsEvaluation, evaluate_buy_points_path
from core.awards.contracts import (
    AirportCoord,
    AwardBookingRoadmap,
    AwardClaimExplanation,
    AwardRoadmapStep,
    BuyPointsOffer,
    DistanceAwardBand,
    MatchedAwardMechanism,
    PartnerAwardChart,
    ProgramOperationalRules,
)
from core.awards.deal_finder import (
    DealFinderRequest,
    DealFinderResult,
    RankedPointDeal,
    find_best_point_deals,
)
from core.awards.distance_charts import (
    DEFAULT_BUY_POINTS_OFFERS,
    DEFAULT_OPERATIONAL_RULES,
    REFERENCE_AIRPORTS,
    REFERENCE_PARTNER_CHARTS,
    great_circle_distance_miles,
    lookup_partner_award_band,
)
from core.awards.global_charts import (
    GLOBAL_AIRPORTS,
    GLOBAL_BUY_POINTS_OFFERS,
    GLOBAL_OPERATIONAL_RULES,
    GLOBAL_PARTNER_CHARTS,
    HOTEL_AWARD_REFERENCE_CHARTS,
    REGION_GATEWAYS,
    HotelAwardReferenceProfile,
    build_award_verification_url,
    expand_location_gateways,
    global_great_circle_distance_miles,
)
from core.awards.reality_profiles import (
    AWARD_REALITY_PROFILES,
    AwardRealityProfile,
    DifficultyRating,
    PathTrapCheckResult,
    check_deprecated_or_blocked_path,
)
from core.awards.roadmap import build_award_booking_roadmap, reverse_engineer_award_claim

__all__ = [
    "AWARD_REALITY_PROFILES",
    "AirportCoord",
    "AwardBookingRoadmap",
    "AwardClaimExplanation",
    "AwardRealityProfile",
    "AwardRoadmapStep",
    "BuyPointsEvaluation",
    "BuyPointsOffer",
    "DealFinderRequest",
    "DealFinderResult",
    "DifficultyRating",
    "DEFAULT_BUY_POINTS_OFFERS",
    "DEFAULT_OPERATIONAL_RULES",
    "DistanceAwardBand",
    "GLOBAL_AIRPORTS",
    "GLOBAL_BUY_POINTS_OFFERS",
    "GLOBAL_OPERATIONAL_RULES",
    "GLOBAL_PARTNER_CHARTS",
    "HOTEL_AWARD_REFERENCE_CHARTS",
    "HotelAwardReferenceProfile",
    "MatchedAwardMechanism",
    "PartnerAwardChart",
    "PathTrapCheckResult",
    "ProgramOperationalRules",
    "RankedPointDeal",
    "REFERENCE_AIRPORTS",
    "REFERENCE_PARTNER_CHARTS",
    "REGION_GATEWAYS",
    "build_award_booking_roadmap",
    "build_award_verification_url",
    "check_deprecated_or_blocked_path",
    "evaluate_buy_points_path",
    "expand_location_gateways",
    "find_best_point_deals",
    "global_great_circle_distance_miles",
    "great_circle_distance_miles",
    "lookup_partner_award_band",
    "reverse_engineer_award_claim",
]
