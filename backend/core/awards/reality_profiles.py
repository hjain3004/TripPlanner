"""Operational award reality profiles, eligibility checks, and reviewed catalog overlay.

Captures calendar release windows, typical saver seat counts, family-of-4 feasibility,
scoped child-discount policies, date/region/status/age-aware eligibility checks, and
operational caveats across 16 global loyalty programs.

Every built-in profile carries ``verified_by="UNVERIFIED"`` and ``needs_verification=True``
and serves only as an offline default. When ``TRIPWISE_AWARD_PROFILES_PATH`` points to a
published catalog written by the controlled ingestion publisher, approved reviewed profiles
automatically overlay the built-in defaults without restarting the API.

Zero float money math, zero network calls, zero ``ingestion``/``gateway`` imports.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from core.models import Provenance

DifficultyRating = Literal["EXTREME", "HIGH", "MODERATE", "ACCESSIBLE"]
EligibilityStatus = Literal[
    "eligible",
    "ineligible",
    "eligibility_unknown",
    "no_supported_transfer_edge",
]
ChildDiscountStatus = Literal[
    "not_applicable",
    "applied",
    "ineligible",
    "eligibility_unknown",
]

_REF_DATE = date(2026, 11, 28)
AWARD_PROFILES_PATH_ENV = "TRIPWISE_AWARD_PROFILES_PATH"
AWARD_PROFILES_FILENAME = "award_reality_profiles.yaml"
AWARD_PROFILES_MANIFEST_FILENAME = "award_reality_profiles.manifest.json"
AWARD_PROFILES_MANIFEST_SCHEMA = "tripwise.award-profile-manifest/v1"
_SYNTHETIC_VERIFIER_PREFIX = "SYNTHETIC_"

_LOGGER = logging.getLogger(__name__)


def _prov(source_url: str, notes: str) -> Provenance:
    return Provenance(
        source_url=source_url,
        source_type="manual_curation",
        last_verified=_REF_DATE,
        verified_by="UNVERIFIED",
        needs_verification=True,
        confidence=0.8,
        notes=notes,
    )


class ChildDiscountPolicy(BaseModel):
    """Scoped child award-pricing discount rules (integer basis points, zero floats)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    discount_bp: int = Field(default=0, ge=0, le=10_000)
    min_age: int = Field(default=2, ge=0, le=17)
    max_age: int = Field(default=11, ge=0, le=17)
    requires_accompanying_adult: bool = True
    eligible_operating_carriers: tuple[str, ...] = ()
    effective_from: date | None = None
    notes: str = ""

    @model_validator(mode="after")
    def _validate_ages(self) -> ChildDiscountPolicy:
        if self.min_age > self.max_age:
            raise ValueError("min_age cannot exceed max_age")
        return self


class AwardRealityProfile(BaseModel):
    """Operational seat-release & booking-trap profile for a loyalty program."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    program_id: str = Field(min_length=1)
    program_name: str = Field(min_length=1)
    difficulty_rating: DifficultyRating
    calendar_open_days: int = Field(ge=30, le=400)
    exact_drop_time: str = Field(min_length=1)
    partner_lag_warning: str | None = None
    typical_business_saver_seats: str = Field(min_length=1)
    family_of_4_business_feasible: bool
    child_discount_bp: int = Field(default=0, ge=0, le=10_000)
    child_discount_policy: ChildDiscountPolicy | None = None
    sniping_warning: str | None = None
    pricing_traps: tuple[str, ...] = ()
    operational_traps: tuple[str, ...] = ()
    best_workarounds: tuple[str, ...] = ()
    blunt_reality_check: str = Field(min_length=1)
    provenance: Provenance


class PathTrapCheckResult(BaseModel):
    """Result of checking a transfer/booking path against date-, region-, and status-scoped rules.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    blocked: bool
    block_reason: str | None = None
    warnings: list[str] = Field(default_factory=list)
    eligibility_status: EligibilityStatus = "eligible"
    availability_checked: bool = False
    clarifications_needed: list[str] = Field(default_factory=list)


class ChildDiscountEvaluation(BaseModel):
    """Deterministic integer evaluation of scoped child award-pricing rules."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    total_miles: int = Field(ge=0)
    applied: bool = False
    eligible_children_applied: int = Field(default=0, ge=0)
    discount_bp_applied: int = Field(default=0, ge=0, le=10_000)
    status: ChildDiscountStatus = "not_applicable"
    note: str | None = None
    clarifications_needed: tuple[str, ...] = ()


AWARD_REALITY_PROFILES: dict[str, AwardRealityProfile] = {
    "qatar-avios": AwardRealityProfile(
        program_id="qatar-avios",
        program_name="Qatar Airways Privilege Club (Qsuites / Avios)",
        difficulty_rating="HIGH",
        calendar_open_days=361,
        exact_drop_time="Reported ~03:00 Doha / 00:00 UTC (unverified; BA opens T-355)",
        partner_lag_warning=(
            "BA Avios opens at T-355 (6d lag); AA AAdvantage at T-331 (30d lag); "
            "Alaska Atmos at T-330 (31d lag)."
        ),
        typical_business_saver_seats=(
            "0-2 Saver Qsuites typical on open off-peak flights (no published guarantee)"
        ),
        family_of_4_business_feasible=False,
        child_discount_bp=0,
        sniping_warning=(
            "Major hubs (JFK/LHR/CDG) see heavy schedule-open competition and live-alert demand; "
            "live availability is not checked here."
        ),
        pricing_traps=(
            (
                "Unpublished peak/off-peak variable pricing plus higher-priced Flexi awards "
                "(often ~2x Saver on peak dates or married segments; verify live checkout "
                "totals)."
            ),
            (
                "Married-segment withholding can price through-itineraries at Flexi rates even "
                "when individual legs carry Saver space."
            ),
        ),
        operational_traps=(
            (
                "June 16, 2026 My List rule: Burgundy/Silver members can redeem for themselves, "
                "Family & Friends (including children), or up to 4 adult (18+) Privilege Club "
                "nominees on My List (requires account >=30 days old, nominee account/acceptance, "
                "and 6-month removal lock)."
            ),
            (
                "Equipment swaps can replace Qsuites with non-Qsuite Business cabins; verify "
                "operating aircraft."
            ),
            (
                "Cancel fees: $25 (>24h) or $100 (3-24h) for Burgundy/Silver; forfeited <3h; "
                "Avios expire after 36 months inactivity."
            ),
        ),
        best_workarounds=(
            "Consolidate Avios 1:1 across BA, Finnair, Iberia, and Aer Lingus.",
            (
                "Check secondary US gateways (DFW, IAD, ORD, ATL) and beyond-Doha routings when "
                "direct Saver space is scarce."
            ),
            "Monitor monthly Privilege Deals and check AA at T-331 if partner seats remain.",
        ),
        blunt_reality_check=(
            "HIGH difficulty: off-peak 70k Qsuites exist on select dates/gateways, but Saver "
            "releases are typically limited to 0-2 seats per flight and peak dates often show "
            "higher-priced Flexi rates."
        ),
        provenance=_prov(
            "https://www.qatarairways.com/en/Privilege-Club.html",
            (
                "Built-in unverified operational profile; confirm live Privilege Club rules and "
                "availability."
            ),
        ),
    ),
    "ana-mileage-club": AwardRealityProfile(
        program_id="ana-mileage-club",
        program_name="ANA Mileage Club (The Room / The Suite)",
        difficulty_rating="EXTREME",
        calendar_open_days=355,
        exact_drop_time="09:00 JST (00:00 UTC)",
        partner_lag_warning=(
            "Aeroplan accesses ANA around T-355; United lags by 18d (T-337); "
            "Virgin Atlantic lags by 24-25d (T-330/331) and has reported close-in Business "
            "partner restrictions."
        ),
        typical_business_saver_seats=(
            "1-2 Business / 0-1 First typical (0 at schedule open is common)"
        ),
        family_of_4_business_feasible=False,
        child_discount_bp=0,
        sniping_warning=(
            "Schedule-open The Room / The Suite inventory is heavily contested at 09:00 JST; "
            "unprotected 1-3 day Amex transfer lags create material sellout risk."
        ),
        pricing_traps=(
            (
                "Seasonal chart cliffs (Low vs Regular vs High Season) plus notable carrier fuel "
                "surcharges (verify live JPY surcharge schedule)."
            ),
            (
                "One-way awards replaced mandatory roundtrips on June 24, 2025 (confirm current "
                "partner-booking rules)."
            ),
        ),
        operational_traps=(
            (
                "Two-degree kinship rule: awards can only be redeemed for the member and "
                "relatives within two degrees of kinship."
            ),
            "Amex MR (US) transfer lag of 1-3 days with no award holds.",
            "36-month hard mileage expiry and 96-hour close-in booking cutoff.",
            (
                "The Room/The Suite hardware is fitted on select 777-300ERs (verify seat map; "
                "aircraft swaps occur)."
            ),
        ),
        best_workarounds=(
            "Check Aeroplan around T-355 using instant bank transfers when partner access is open.",
            (
                "Check T-14 to T-21 close-in drops on Aeroplan or United (cross-check directly on "
                "ANA before transferring)."
            ),
        ),
        blunt_reality_check=(
            "EXTREME difficulty: scarce 1-2 seat drops at 09:00 JST, unprotected Amex transfer "
            "lag, and kinship restrictions make schedule-open booking challenging."
        ),
        provenance=_prov(
            "https://www.ana.co.jp/en/us/amc/international-flight-awards/",
            "Built-in unverified operational profile; confirm live ANA AMC terms and availability.",
        ),
    ),
    "jal-mileage-bank": AwardRealityProfile(
        program_id="jal-mileage-bank",
        program_name="Japan Airlines Mileage Bank (A350-1000 / Apex Suites)",
        difficulty_rating="EXTREME",
        calendar_open_days=360,
        exact_drop_time="00:00 JST (15:00 UTC)",
        partner_lag_warning=(
            "Cathay sees JAL around T-360; BA/Finnair around T-355-361; "
            "AA (T-331) and Alaska (T-330) open ~29-30 days later."
        ),
        typical_business_saver_seats=(
            "Typically 1 Business / 1 First on flagship A350-1000 at schedule open (varies; "
            "0-seat days occur)"
        ),
        family_of_4_business_feasible=False,
        child_discount_bp=0,
        sniping_warning=(
            "Flagship A350-1000 schedule-open Business/First seats face intense midnight-JST "
            "demand and frequently disappear quickly after release; live availability is not "
            "checked."
        ),
        pricing_traps=(
            (
                "Flagship A350-1000 Business/First often prices at higher JMB tiers than legacy "
                "777/787 saver rates."
            ),
            (
                "Fuel surcharges recalculate every two months off the kerosene benchmark; check "
                "live checkout taxes."
            ),
            (
                "JMB awards generally require cancel (3,100 JPY fee) and rebook rather than free "
                "date changes."
            ),
        ),
        operational_traps=(
            (
                "60-day new-account redemption lock applies to all JMB award bookings (not "
                "partner-only); verify any partner-transfer unlock exception directly with JAL "
                "before transferring."
            ),
            (
                "Transfer ratios differ by bank (e.g., Bilt 1:1; Capital One 2:1.5 — verify "
                "current partner terms)."
            ),
            "36-month hard mileage expiry from credit date.",
        ),
        best_workarounds=(
            "Open a JMB account well ahead of the 60-day lock window before planning a redemption.",
            (
                "Compare BA, Finnair, or Cathay around T-355-360 before North American partners "
                "open, and check married-segment regional Japan routings."
            ),
        ),
        blunt_reality_check=(
            "EXTREME difficulty on A350-1000: high midnight-JST competition, 60-day new-account "
            "lock on all JMB awards, and ~30-day North American partner lag."
        ),
        provenance=_prov(
            "https://www.jal.co.jp/jp/en/inter/award/",
            "Built-in unverified operational profile; confirm live JMB rules and availability.",
        ),
    ),
    "krisflyer": AwardRealityProfile(
        program_id="krisflyer",
        program_name="Singapore Airlines KrisFlyer (Business / Suites)",
        difficulty_rating="HIGH",
        calendar_open_days=355,
        exact_drop_time="08:00 SGT (00:00 UTC) for SIN origins; 00:00 ET reported for JFK-SIN",
        partner_lag_warning=(
            "SQ restricts most long-haul Business/Suites awards to KrisFlyer (limited exceptions "
            "via Aeroplan/Velocity)."
        ),
        typical_business_saver_seats=(
            "Limited Saver releases on peak/US routes; often flips to Waitlist quickly"
        ),
        family_of_4_business_feasible=False,
        child_discount_bp=0,
        sniping_warning=(
            "Peak SIN-Tokyo/Europe/US Saver Business seats face heavy T-355 demand; "
            "waitlists rarely clear for non-elites before auto-cancellation."
        ),
        pricing_traps=(
            (
                "Nov 1, 2025 devaluation raised Saver/Advantage rates and introduced "
                "higher-priced dynamic Access awards."
            ),
            "Advantage awards cost substantially more miles than Saver.",
        ),
        operational_traps=(
            (
                "Waitlist trap: uncleared waitlists auto-cancel at T-14; waitlists are "
                "prioritized by PPS/KrisFlyer tier."
            ),
            "36-month hard mileage expiry with no free activity extension.",
            "Connecting itineraries cannot be booked until T-355 of the final connecting segment.",
        ),
        best_workarounds=(
            (
                "Book at T-355 on mid-week off-peak dates where Saver seats are confirmed rather "
                "than waitlisted."
            ),
            "Never transfer bank points speculatively solely for a KrisFlyer waitlist.",
        ),
        blunt_reality_check=(
            "HIGH difficulty (EXTREME for Suites): tight T-355 Saver availability, low non-elite "
            "waitlist clearance, and 36-month hard expiry."
        ),
        provenance=_prov(
            "https://www.singaporeair.com/en_UK/ppsclub-krisflyer/use-miles/",
            (
                "Built-in unverified operational profile; confirm live KrisFlyer terms and "
                "availability."
            ),
        ),
    ),
    "flying-blue": AwardRealityProfile(
        program_id="flying-blue",
        program_name="Air France-KLM Flying Blue",
        difficulty_rating="MODERATE",
        calendar_open_days=359,
        exact_drop_time="Reported ~00:00 CET (unverified)",
        partner_lag_warning=(
            "Partner flights use dynamic partner space; own AF/KL metal carries the broadest "
            "inventory."
        ),
        typical_business_saver_seats=(
            "Dynamic multi-seat releases (often shows multiple Business seats; live availability "
            "not checked)"
        ),
        family_of_4_business_feasible=True,
        child_discount_bp=2_500,
        child_discount_policy=ChildDiscountPolicy(
            discount_bp=2_500,
            min_age=2,
            max_age=11,
            requires_accompanying_adult=True,
            eligible_operating_carriers=("AF", "KL"),
            effective_from=date(2022, 4, 12),
            notes=(
                "25% off standard award miles for children aged 2-11 accompanied by an adult "
                "on Air France (AF) and KLM (KL)-operated flights only; partner-operated flights "
                "excluded."
            ),
        ),
        sniping_warning=(
            "Floor-priced Promo Rewards sell quickly on peak summer dates, though multi-seat "
            "Business inventory is generally broader than fixed-saver Asian carriers."
        ),
        pricing_traps=(
            (
                "Effective Sept 8, 2026 on AF/KL-operated flights: Business Light fares exclude "
                "lounge access, free advance seat selection, and refunds; Business Standard adds "
                "~20-30% miles (Platinum/Ultimate members retain exemptions; SkyTeam "
                "partner-operated flights are not subject to AF/KL Light unbundling)."
            ),
            "Dynamic pricing can spike steeply above floor Saver rates on peak dates.",
        ),
        operational_traps=(
            (
                "25% child award discount applies only to AF/KL-operated flights for ages 2-11 "
                "accompanied by an adult."
            ),
            (
                "Miles expire after 24 months without qualifying earn activity (verify current "
                "extension rules)."
            ),
        ),
        best_workarounds=(
            (
                "On AF/KL-operated family trips with children aged 2-11 and an adult, verify the "
                "25% child discount and check whether Business Light vs Standard fits "
                "lounge/refund needs."
            ),
            (
                "Watch monthly Promo Rewards and bank transfer bonuses from Chase/Amex/Capital "
                "One/Citi/Bilt/HDFC."
            ),
        ),
        blunt_reality_check=(
            "MODERATE difficulty: generally more accessible for couples/families than fixed-saver "
            "Asian carriers, with a 25% child discount on AF/KL metal; watch AF/KL Business Light "
            "unbundling (effective Sept 8, 2026)."
        ),
        provenance=_prov(
            "https://www.flyingblue.com/",
            (
                "Built-in unverified operational profile; confirm live Flying Blue rules and "
                "availability."
            ),
        ),
    ),
    "virgin-atlantic": AwardRealityProfile(
        program_id="virgin-atlantic",
        program_name="Virgin Atlantic Flying Club",
        difficulty_rating="MODERATE",
        calendar_open_days=331,
        exact_drop_time="Dynamic VS calendar ~T-331 (AF/KL ~300d; ANA ~330-331d)",
        partner_lag_warning="Opens at T-331 — ~24-30 days after ANA/BA/JAL/Qatar schedule open.",
        typical_business_saver_seats=(
            "Dynamic pricing across VS Upper Class (fixed 2-seat Saver guarantee ended Oct 2024)"
        ),
        family_of_4_business_feasible=True,
        child_discount_bp=0,
        sniping_warning=(
            "Lowest Saver-tier points dates on VS metal fluctuate dynamically; ANA partner awards "
            "via VS require checking after T-355 programs have already had access."
        ),
        pricing_traps=(
            (
                "High Upper Class carrier surcharges: field-observed ~$700 one-way US->UK and "
                "~$970 one-way UK->US as of April 2026 (unverified; check live checkout totals "
                "before transferring)."
            ),
            "Departing UK airports adds UK Air Passenger Duty (APD) on top of carrier surcharges.",
        ),
        operational_traps=(
            (
                "ANA close-in Business partner space inside ~14 days has been reported as "
                "restricted via VS."
            ),
            (
                "Always verify live taxes/YQ on virginatlantic.com before initiating irreversible "
                "transfers."
            ),
        ),
        best_workarounds=(
            (
                "Target low-points Saver dates on VS metal (especially East Coast -> LHR "
                "Economy/Upper Class) paired with bank transfer bonuses."
            ),
            (
                "Compare total cash outlay (points value + surcharges + UK APD) against low-YQ "
                "programs."
            ),
        ),
        blunt_reality_check=(
            "MODERATE difficulty on VS metal (HIGH on ANA): dynamic Saver dates can offer low "
            "point totals, but verify heavy Upper Class cash surcharges (~$700-$970 OW "
            "field-observed)."
        ),
        provenance=_prov(
            "https://www.virginatlantic.com/flying-club",
            (
                "Built-in unverified operational profile; confirm live Virgin Atlantic fees and "
                "availability."
            ),
        ),
    ),
    "ba-avios": AwardRealityProfile(
        program_id="ba-avios",
        program_name="British Airways Club (Avios)",
        difficulty_rating="MODERATE",
        calendar_open_days=355,
        exact_drop_time=(
            "Schedule opens around T-355 (exact UTC drop hour unverified in official T&Cs)"
        ),
        partner_lag_warning=(
            "Opens 6 days after Qatar/Finnair (T-361) and 5 days after JAL/Cathay (T-360), but "
            "ahead of AA/Alaska."
        ),
        typical_business_saver_seats=(
            "Field-reported ~4 Club World seats on mainline routes around T-355 (not guaranteed "
            "in published BA T&Cs; 0 First guaranteed)"
        ),
        family_of_4_business_feasible=True,
        child_discount_bp=0,
        sniping_warning=(
            "Popular leisure routes (Maldives, Tokyo, Sydney) see heavy T-355 competition; live "
            "availability is not checked."
        ),
        pricing_traps=(
            (
                "High Reward Flight Saver cash co-pays and UK APD departing LHR (verify exact "
                "live GBP/USD checkout fees)."
            ),
            "Many non-Avios partner awards price on distance bands without off-peak reductions.",
        ),
        operational_traps=(
            (
                "Transferring Avios 1:1 to Qatar or Finnair often yields lower YQ or better "
                "partner pricing on identical flights."
            ),
        ),
        best_workarounds=(
            (
                "Check BA mainline routes around T-355 for multi-seat Club World space, or bridge "
                "Avios 1:1 to Iberia/Finnair/Qatar to reduce surcharges."
            ),
        ),
        blunt_reality_check=(
            "MODERATE difficulty: field-reported ~4 Club World seats on mainline routes around "
            "T-355 (not an official T&C guarantee), offset by high cash fees."
        ),
        provenance=_prov(
            "https://www.britishairways.com/content/executive-club/avios/spending-avios",
            "Built-in unverified operational profile; confirm live BA Club terms and availability.",
        ),
    ),
    "finnair-avios": AwardRealityProfile(
        program_id="finnair-avios",
        program_name="Finnair Plus (Avios)",
        difficulty_rating="MODERATE",
        calendar_open_days=361,
        exact_drop_time="Opens ~T-361 (reported hourly release variance; exact time unverified)",
        partner_lag_warning=(
            "Opens at T-361 alongside Qatar — ahead of BA (T-355) and AA/Alaska (T-330/331)."
        ),
        typical_business_saver_seats=(
            "Typically 2 Business + 2 Premium Economy per long-haul AY flight (verify live "
            "availability)"
        ),
        family_of_4_business_feasible=False,
        child_discount_bp=0,
        sniping_warning=(
            "2-seat Business allocations mean families of 4 typically split cabins (2 Business + "
            "2 Premium Economy) or flights."
        ),
        pricing_traps=(
            (
                "Finnair Business awards and upgrade requests can draw from shared award "
                "inventory buckets."
            ),
        ),
        operational_traps=(
            (
                "New accounts making sudden large Avios transfers or purchases can trigger "
                "security reviews; keep account profiles consistent."
            ),
            "Finnair Plus Avios move 1:1 to BA, and from BA on to Qatar/Iberia/Aer Lingus.",
        ),
        best_workarounds=(
            (
                "Use Finnair Plus 1:1 Avios transfers to BA (then Qatar) when bank ratios are "
                "better via Finnair (e.g., HDFC Infinia 1:1 to Finnair vs 2:1 direct to BA/Qatar)."
            ),
        ),
        blunt_reality_check=(
            "MODERATE difficulty: early T-361 window, competitive long-haul HEL rates, and a "
            "valuable 1:1 Avios bridge; single-flight Business seats are typically limited to ~2."
        ),
        provenance=_prov(
            "https://www.finnair.com/en/finnair-plus/use-avios/finnair-award-flights",
            (
                "Built-in unverified operational profile; confirm live Finnair Plus rules and "
                "availability."
            ),
        ),
    ),
    "cathay-asia-miles": AwardRealityProfile(
        program_id="cathay-asia-miles",
        program_name="Cathay Pacific Asia Miles",
        difficulty_rating="HIGH",
        calendar_open_days=360,
        exact_drop_time="00:00 UTC (irregular batch releases reported)",
        partner_lag_warning=(
            "Matches JAL at T-360 — well ahead of AA/Alaska — but partner inventory is "
            "unguaranteed."
        ),
        typical_business_saver_seats="Irregular releases; no fixed per-flight Business minimum",
        family_of_4_business_feasible=False,
        child_discount_bp=0,
        sniping_warning=(
            "Long-haul CX Business awards often release in irregular batches rather than "
            "predictable daily T-360 drops."
        ),
        pricing_traps=(
            (
                "Partner airline award devaluation scheduled effective Jan 5, 2027 (verify "
                "current CX own-metal vs partner chart)."
            ),
            (
                "Some bank transfer ratios are sub-1:1 (verify issuer-specific ratios before "
                "transferring)."
            ),
        ),
        operational_traps=(
            "Frequent peak-season Saver dry spells around Lunar New Year, summer, and Christmas.",
        ),
        best_workarounds=(
            (
                "Search JAL partner awards via Cathay around T-360 before North American programs "
                "open."
            ),
            (
                "Confirm confirmed CX/partner availability before transferring irreversible bank "
                "points."
            ),
        ),
        blunt_reality_check=(
            "HIGH difficulty: irregular CX award releases and Jan 2027 partner chart increases "
            "require confirming live space before transferring."
        ),
        provenance=_prov(
            "https://www.cathaypacific.com/cx/en_US/membership/redeem-miles.html",
            (
                "Built-in unverified operational profile; confirm live Asia Miles rules and "
                "availability."
            ),
        ),
    ),
    "aeroplan": AwardRealityProfile(
        program_id="aeroplan",
        program_name="Air Canada Aeroplan",
        difficulty_rating="HIGH",
        calendar_open_days=355,
        exact_drop_time="00:00 UTC (partner-dependent release timing)",
        partner_lag_warning=(
            "Accesses ANA/SQ/Star Alliance partners around T-355, subject to partner-specific "
            "availability and blocks."
        ),
        typical_business_saver_seats=(
            "Partner-dependent (typically 1-2 seats on Star Alliance long-haul partners; live "
            "availability not checked)"
        ),
        family_of_4_business_feasible=False,
        child_discount_bp=0,
        sniping_warning=(
            "Zero-YQ partner sweet spots (SQ, NH, LH, TK) face strong competition; periodic "
            "partner search outages occur."
        ),
        pricing_traps=(
            (
                "Air Canada own-metal flights price dynamically; fixed distance chart applies to "
                "eligible partner-operated flights."
            ),
            "Partner booking fee (~CAD 39) plus cancellation fees apply (verify live fee table).",
        ),
        operational_traps=(
            (
                "Community reports (unverified) note Emirates First via Aeroplan may require 35K+ "
                "status and age 9+ (from July 2026); verify live eligibility."
            ),
            (
                "Field reports since June 2026 note Lufthansa (LH) First partner space has "
                "largely been absent from Star Alliance partner searches (field observation, not "
                "an official published cutoff)."
            ),
        ),
        best_workarounds=(
            (
                "Leverage Aeroplan's zero carrier YQ and 5,000-point one-way stopover add-on on "
                "eligible partner awards."
            ),
            (
                "Always confirm partner space is genuinely bookable on aircanada.com before "
                "transferring bank points."
            ),
        ),
        blunt_reality_check=(
            "HIGH difficulty: strong partner network and zero carrier YQ, but partner-specific "
            "inventory restrictions and periodic blocks require live verification."
        ),
        provenance=_prov(
            "https://www.aircanada.com/ca/en/aco/home/aeroplan/partners.html",
            (
                "Built-in unverified operational profile; confirm live Aeroplan rules and "
                "availability."
            ),
        ),
    ),
    "miles-and-more": AwardRealityProfile(
        program_id="miles-and-more",
        program_name="Lufthansa / SWISS Miles & More",
        difficulty_rating="HIGH",
        calendar_open_days=360,
        exact_drop_time="Own metal ~T-360 (exact release hour unverified)",
        partner_lag_warning=(
            "Lufthansa (LH) and SWISS (LX) First Class have distinct access rules: "
            "LX First via M&M historically requires Senator/HON status; LH First partner "
            "availability has been widely reported absent since June 2026 (field observation)."
        ),
        typical_business_saver_seats=(
            "Dynamic own-metal pricing since June 2025; partner access varies"
        ),
        family_of_4_business_feasible=False,
        child_discount_bp=2_500,
        child_discount_policy=ChildDiscountPolicy(
            discount_bp=2_500,
            min_age=2,
            max_age=11,
            requires_accompanying_adult=True,
            eligible_operating_carriers=("LH", "LX", "OS", "SN", "EN"),
            notes=(
                "Miles & More Child's Award Flights: 25% mileage discount for children aged 2-11 "
                "accompanied by an adult on eligible Lufthansa Group flights; verify operating "
                "carrier and live tariff."
            ),
        ),
        sniping_warning=(
            "High carrier surcharges and dynamic June 2025 own-metal pricing reduce "
            "predictability."
        ),
        pricing_traps=(
            (
                "June 2025 shift to dynamic award pricing on Lufthansa Group own-metal flights "
                "plus high carrier surcharges (verify live checkout fees)."
            ),
        ),
        operational_traps=(
            (
                "Bank transfer partnerships are market- and date-dependent (e.g., Bilt launched "
                "1:1 transfers in Dec 2026 — rely on verified transfer edges rather than static "
                "assumptions)."
            ),
            (
                "SWISS (LX) First Class awards via Miles & More historically require Senator or "
                "HON Circle status (evaluated separately from LH)."
            ),
            (
                "Child's Award Flights (25% off for ages 2-11 accompanied by an adult) apply only "
                "on eligible Lufthansa Group flights; verify operating carrier."
            ),
        ),
        best_workarounds=(
            (
                "Verify active bank transfer edges (such as Bilt Rewards where approved) and "
                "check live taxes/surcharges before moving points."
            ),
            (
                "For families with children aged 2-11 on Lufthansa Group metal, check Miles & "
                "More Child's Award Flight eligibility."
            ),
        ),
        blunt_reality_check=(
            "HIGH difficulty: June 2025 dynamic pricing and high surcharges apply, while Bilt's "
            "Dec 2026 partnership and 25% Child's Award Flights expand use cases when verified."
        ),
        provenance=_prov(
            "https://www.miles-and-more.com/",
            (
                "Built-in unverified operational profile; confirm live Miles & More terms and "
                "availability."
            ),
        ),
    ),
    "emirates-skywards": AwardRealityProfile(
        program_id="emirates-skywards",
        program_name="Emirates Skywards",
        difficulty_rating="HIGH",
        calendar_open_days=360,
        exact_drop_time="Schedule opens ~T-360 (exact release hour unverified)",
        partner_lag_warning=(
            "Chase UR (US) ended transfers Oct 16, 2025; other bank partners and ratios vary by "
            "issuing market."
        ),
        typical_business_saver_seats=(
            "Classic Saver/Flex Plus (First Class gated by status & age rules on Skywards)"
        ),
        family_of_4_business_feasible=False,
        child_discount_bp=0,
        sniping_warning=(
            "First Class Classic Rewards on Skywards require qualifying elite status and "
            "passenger age >=9."
        ),
        pricing_traps=(
            (
                "Very high carrier-imposed fuel surcharges on EK-operated awards (verify live "
                "round-trip vs one-way checkout surcharges)."
            ),
            (
                "Chase UR (US) discontinued Emirates transfers on Oct 16, 2025; several other "
                "bank transfer ratios changed in 2025-2026."
            ),
        ),
        operational_traps=(
            (
                "Skywards Program Rules cl. 6.13 (effective May 12, 2025): First Class Classic "
                "Rewards via Skywards require Silver, Gold, or Platinum status AND all passengers "
                "aged 9 or older."
            ),
            "36-month hard mileage expiry (end of birth month).",
        ),
        best_workarounds=(
            (
                "For Emirates First via Skywards, confirm Silver/Gold/Platinum status and that "
                "every passenger is aged 9+ before transferring."
            ),
            (
                "Compare fifth-freedom routes (JFK-MXP, EWR-ATH) and partner booking programs "
                "(each with its own independent rules)."
            ),
        ),
        blunt_reality_check=(
            "HIGH difficulty: Skywards First awards require Silver+ status and age >=9 (cl. "
            "6.13); Business awards carry heavy carrier surcharges."
        ),
        provenance=_prov(
            "https://www.emirates.com/english/skywards/",
            (
                "Built-in unverified operational profile; confirm live Skywards cl. 6.13 terms "
                "and availability."
            ),
        ),
    ),
    "turkish-miles-and-smiles": AwardRealityProfile(
        program_id="turkish-miles-and-smiles",
        program_name="Turkish Airlines Miles&Smiles",
        difficulty_rating="HIGH",
        calendar_open_days=354,
        exact_drop_time="Own metal ~T-354; partner search ~T-331",
        partner_lag_warning=(
            "Partner search window (~T-331) trails T-355/360 Star Alliance programs."
        ),
        typical_business_saver_seats=(
            "Limited Promotional Business seats; standard tier prices significantly higher"
        ),
        family_of_4_business_feasible=False,
        child_discount_bp=0,
        sniping_warning=(
            "Promotional 65k Business space sells quickly; online partner checkout can require "
            "phone or ticket-office handling."
        ),
        pricing_traps=(
            (
                "Per-segment award pricing on connecting itineraries can raise mileage costs "
                "above nonstop promotional rates."
            ),
            "Standard Business awards cost roughly double Promotional rates.",
        ),
        operational_traps=(
            "36-month hard mileage expiry.",
            (
                "Partner awards can exhibit website checkout errors requiring phone/ticket-office "
                "booking."
            ),
        ),
        best_workarounds=(
            (
                "Target nonstop TK Promotional Business awards and confirm live "
                "pricing/bookability before transferring."
            ),
        ),
        blunt_reality_check=(
            "HIGH difficulty: 65k Promotional Business awards are limited, connecting segments "
            "price separately, and miles carry a 36-month hard expiry."
        ),
        provenance=_prov(
            "https://www.turkishairlines.com/en-int/miles-and-smiles/awards/",
            (
                "Built-in unverified operational profile; confirm live Miles&Smiles rules and "
                "availability."
            ),
        ),
    ),
    "etihad-guest": AwardRealityProfile(
        program_id="etihad-guest",
        program_name="Etihad Guest",
        difficulty_rating="HIGH",
        calendar_open_days=360,
        exact_drop_time="Own metal ~T-330-360 (exact drop hour unverified)",
        partner_lag_warning=(
            "Amex MR -> Etihad discontinuation dates vary by issuing country (e.g., US June 30, "
            "2026; CA June 20, 2026; Middle East franchises differ). Partner access varies by "
            "carrier."
        ),
        typical_business_saver_seats=(
            "GuestSeat Saver plus dynamic commercial seats (verify live availability)"
        ),
        family_of_4_business_feasible=False,
        child_discount_bp=0,
        sniping_warning=(
            "GuestSeat Saver availability is limited; always check fare-brand refund terms before "
            "ticketing."
        ),
        pricing_traps=(
            (
                "Refund/cancellation penalties apply across all GuestSeat fare brands (Value / "
                "Comfort / Deluxe) per Nov 13, 2025 rules; Value fares are non-refundable and "
                "Comfort refunds may return taxes as miles (verify exact live fare brand rules)."
            ),
            (
                "Field reports (72h cutoff) and published FAQs (24h cutoff) conflict on close-in "
                "cancellation windows — verify exact checkout terms before transferring."
            ),
        ),
        operational_traps=(
            (
                "Amex MR -> Etihad transfers ended in several Western markets in mid-2026 (US "
                "June 30, 2026; CA June 20, 2026), while Middle East franchises require local "
                "verification."
            ),
            "Strict mileage expiry rules without qualifying activity.",
        ),
        best_workarounds=(
            (
                "Verify your exact bank issuing market's active transfer eligibility and read the "
                "live Value/Comfort/Deluxe refund terms before moving miles."
            ),
        ),
        blunt_reality_check=(
            "HIGH difficulty: strict Value/Comfort/Deluxe cancellation rules (with 72h vs 24h "
            "cutoff ambiguity) and market-specific Amex transfer cutoffs."
        ),
        provenance=_prov(
            "https://www.etihadguest.com/",
            (
                "Built-in unverified operational profile; confirm live Etihad Guest terms and "
                "availability."
            ),
        ),
    ),
    "aa-aadvantage": AwardRealityProfile(
        program_id="aa-aadvantage",
        program_name="American Airlines AAdvantage",
        difficulty_rating="HIGH",
        calendar_open_days=331,
        exact_drop_time="Opens at T-331 (approx midnight CT; exact drop minute unverified)",
        partner_lag_warning=(
            "Opens 24-30 days after JAL/Cathay/Qatar/BA/Finnair, so schedule-open partner seats "
            "are often claimed first."
        ),
        typical_business_saver_seats=(
            "Leftover/close-in partner Saver space; dynamic pricing on AA metal"
        ),
        family_of_4_business_feasible=False,
        child_discount_bp=0,
        sniping_warning=(
            "24-30 day calendar lag behind oneworld peers leaves limited advance long-haul "
            "partner inventory."
        ),
        pricing_traps=(
            (
                "AA own-metal long-haul Business awards price dynamically and can spike well "
                "above partner chart levels."
            ),
        ),
        operational_traps=(
            (
                "Cross-check partner award space (especially JAL/oneworld) on Alaska/BA or via AA "
                "phone agent before transferring points or relying on search results."
            ),
            "Limited flexible bank transfer partners (verify active Bilt/bank partner status).",
        ),
        best_workarounds=(
            (
                "Use AA's complimentary award holds when available and cross-check partner seats "
                "on Alaska/BA before committing."
            ),
        ),
        blunt_reality_check=(
            "HIGH difficulty: low fees and strong partner rates, but T-331 calendar lag limits "
            "advance long-haul partner space; cross-check partner inventory before booking."
        ),
        provenance=_prov(
            "https://www.aa.com/aadvantage",
            (
                "Built-in unverified operational profile; confirm live AAdvantage rules and "
                "availability."
            ),
        ),
    ),
    "alaska-mileage-plan": AwardRealityProfile(
        program_id="alaska-mileage-plan",
        program_name="Alaska Airlines Atmos Rewards (Mileage Plan)",
        difficulty_rating="HIGH",
        calendar_open_days=330,
        exact_drop_time="Opens at T-330 (exact drop minute unverified)",
        partner_lag_warning="Opens 25-31 days after JAL/Cathay/Qatar/BA/Finnair.",
        typical_business_saver_seats=(
            "Leftover or close-in partner space on flagship Asian carriers"
        ),
        family_of_4_business_feasible=False,
        child_discount_bp=0,
        sniping_warning=(
            "T-330 window opens ~30 days behind oneworld partners; flagship transpacific Business "
            "seats are mainly close-in."
        ),
        pricing_traps=(
            (
                "Mixed-cabin partner itineraries can price at the highest cabin rate even when "
                "the long-haul leg is Economy — inspect every segment cabin."
            ),
            (
                "Non-refundable partner award booking fees apply (verify current fee schedule "
                "before ticketing)."
            ),
        ),
        operational_traps=(
            (
                "Always verify every segment's cabin class on partner awards before confirming "
                "checkout."
            ),
        ),
        best_workarounds=(
            (
                "Target close-in partner drops (T-14 to T-7) and leverage complimentary one-way "
                "stopovers on eligible partner itineraries."
            ),
        ),
        blunt_reality_check=(
            "HIGH difficulty: attractive distance bands and stopovers, offset by T-330 partner "
            "lag and mixed-cabin pricing traps."
        ),
        provenance=_prov(
            "https://www.alaskaair.com/content/mileage-plan/use-miles/award-charts",
            (
                "Built-in unverified operational profile; confirm live Alaska Atmos rules and "
                "availability."
            ),
        ),
    ),
}


# --------------------------------------------------------------------------- #
# Reviewed Published Operational Profile Overlay (mirrors welcome/catalog.py) #
# --------------------------------------------------------------------------- #


def canonical_award_profile_sha256(profile: AwardRealityProfile) -> str:
    """Deterministic SHA-256 over a serialized ``AwardRealityProfile``."""
    payload = json.dumps(
        profile.model_dump(mode="json"), sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def is_approved_award_profile(profile: AwardRealityProfile) -> bool:
    """True only when the profile carries official published provenance and lineage."""
    prov = profile.provenance
    verified_by = prov.verified_by.strip()
    notes = prov.notes or ""
    return (
        bool((prov.source_url or "").strip())
        and prov.source_type in {"official_page", "tnc_pdf"}
        and bool(verified_by)
        and verified_by.upper() != "UNVERIFIED"
        and not verified_by.upper().startswith(_SYNTHETIC_VERIFIER_PREFIX)
        and "published from proposal:" in notes
        and " after approval " in notes
    )


def active_award_profiles_path(catalog_path: Path | None = None) -> Path | None:
    """Resolve the optional published operational-profiles YAML file, or None if unset."""
    if catalog_path is not None:
        return (
            catalog_path / AWARD_PROFILES_FILENAME
            if catalog_path.is_dir()
            else catalog_path
        )
    configured = os.environ.get(AWARD_PROFILES_PATH_ENV, "").strip()
    if not configured:
        return None
    candidate = Path(configured).expanduser()
    return candidate / AWARD_PROFILES_FILENAME if candidate.is_dir() else candidate


@dataclass
class _LoadedProfiles:
    key: tuple[str, int, int, int, int, int, int]
    profiles: dict[str, AwardRealityProfile]


_loaded_profiles: _LoadedProfiles | None = None
_last_reload_error: str | None = None
_failed_since: datetime | None = None


def reload_award_reality_profiles(
    catalog_path: Path | None = None,
) -> dict[str, AwardRealityProfile]:
    """Drop the cached overlay and reload from disk."""
    global _loaded_profiles
    _loaded_profiles = None
    return get_award_reality_profiles(catalog_path=catalog_path)


def award_profiles_catalog_status(catalog_path: Path | None = None) -> dict[str, object]:
    """Report whether reviewed operational profiles are loaded or falling back to last good copy."""
    path = active_award_profiles_path(catalog_path)
    return {
        "path": str(path) if path is not None else None,
        "loaded": _loaded_profiles is not None,
        "serving_last_good_copy": _last_reload_error is not None and _loaded_profiles is not None,
        "last_reload_error": _last_reload_error,
        "failing_since": None if _failed_since is None else _failed_since.isoformat(),
    }


def _load_overlay_file(path: Path) -> dict[str, AwardRealityProfile]:
    raw_bytes = path.read_bytes()
    actual_catalog_sha = hashlib.sha256(raw_bytes).hexdigest()
    manifest_path = path.parent / AWARD_PROFILES_MANIFEST_FILENAME
    if not manifest_path.is_file():
        raise ValueError(
            f"missing publication manifest {AWARD_PROFILES_MANIFEST_FILENAME}; "
            "operational profiles must be written by the controlled publisher"
        )
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"malformed {AWARD_PROFILES_MANIFEST_FILENAME}: {exc}") from exc
    if not isinstance(manifest, dict) or manifest.get("schema") != AWARD_PROFILES_MANIFEST_SCHEMA:
        raise ValueError(f"invalid schema in {AWARD_PROFILES_MANIFEST_FILENAME}")
    if manifest.get("catalog_sha256") != actual_catalog_sha:
        raise ValueError(
            f"{path.name} hash mismatch against {AWARD_PROFILES_MANIFEST_FILENAME}; "
            "refusing unverified or hand-edited overlay"
        )
    manifest_profiles = manifest.get("profiles")
    if not isinstance(manifest_profiles, dict):
        raise ValueError(f"invalid profiles map in {AWARD_PROFILES_MANIFEST_FILENAME}")

    raw = yaml.safe_load(raw_bytes)
    if raw is None:
        raw = []
    if not isinstance(raw, list):
        raise ValueError(f"{path.name} must be a YAML list of award reality profiles")
    merged = dict(AWARD_REALITY_PROFILES)
    seen_ids: set[str] = set()
    for item in raw:
        profile = AwardRealityProfile.model_validate(item)
        if profile.program_id in seen_ids:
            raise ValueError(f"duplicate program_id in {path.name}: {profile.program_id}")
        seen_ids.add(profile.program_id)
        if not is_approved_award_profile(profile):
            raise ValueError(
                f"unapproved or non-published profile row in {path.name}: {profile.program_id}"
            )
        entry = manifest_profiles.get(profile.program_id)
        if not isinstance(entry, dict):
            raise ValueError(
                f"profile {profile.program_id} missing from {AWARD_PROFILES_MANIFEST_FILENAME}"
            )
        expected_sha = entry.get("row_sha256")
        curator_id = entry.get("curator_id")
        proposal_id = entry.get("proposal_id")
        decision_id = entry.get("decision_id")
        if (
            not isinstance(expected_sha, str)
            or expected_sha != canonical_award_profile_sha256(profile)
            or not isinstance(curator_id, str)
            or curator_id != profile.provenance.verified_by
            or not isinstance(proposal_id, str)
            or not isinstance(decision_id, str)
            or f"published from {proposal_id} after approval {decision_id};"
            not in (profile.provenance.notes or "")
        ):
            raise ValueError(
                f"publication manifest lineage mismatch for {profile.program_id}"
            )
        merged[profile.program_id] = profile
    if set(manifest_profiles) != seen_ids:
        raise ValueError(
            f"{AWARD_PROFILES_MANIFEST_FILENAME} profile keys do not match {path.name}"
        )
    return merged


def get_award_reality_profiles(
    catalog_path: Path | None = None,
) -> dict[str, AwardRealityProfile]:
    """Return active operational award profiles, overlaying reviewed published updates on disk.

    Re-checks catalog and manifest stat metadata on every call. Hand-edited files, missing or
    mismatched manifests, or unapproved rows fail visibly and preserve the last good copy
    (or built-in unverified defaults when no good copy exists).
    """
    global _loaded_profiles, _last_reload_error, _failed_since
    path = active_award_profiles_path(catalog_path)
    if path is None:
        _loaded_profiles = None
        _last_reload_error = None
        _failed_since = None
        return dict(AWARD_REALITY_PROFILES)
    try:
        st = path.stat()
        mst = (path.parent / AWARD_PROFILES_MANIFEST_FILENAME).stat()
        key = (
            str(path),
            st.st_ino,
            st.st_mtime_ns,
            st.st_size,
            mst.st_ino,
            mst.st_mtime_ns,
            mst.st_size,
        )
        if _loaded_profiles is not None and _loaded_profiles.key == key:
            _last_reload_error = None
            _failed_since = None
            return dict(_loaded_profiles.profiles)
        merged = _load_overlay_file(path)
    except (ValueError, OSError, yaml.YAMLError) as error:
        _last_reload_error = f"{type(error).__name__}: {error}"[:300]
        if _failed_since is None:
            _failed_since = datetime.now(UTC)
        if _loaded_profiles is not None and _loaded_profiles.key[0] == str(path):
            _LOGGER.warning(
                "award reality profiles reload failed; serving last good copy: %s",
                _last_reload_error,
            )
            return dict(_loaded_profiles.profiles)
        _LOGGER.warning(
            "award reality profiles file unavailable; using built-in unverified defaults: %s",
            _last_reload_error,
        )
        return dict(AWARD_REALITY_PROFILES)
    _last_reload_error = None
    _failed_since = None
    _loaded_profiles = _LoadedProfiles(key=key, profiles=merged)
    return dict(merged)


def reality_profile_for_program(
    program_id: str,
    *,
    catalog_path: Path | None = None,
) -> AwardRealityProfile | None:
    """Return the active (published-overlay or built-in) operational profile for ``program_id``."""
    return get_award_reality_profiles(catalog_path=catalog_path).get(program_id.strip().lower())


# --------------------------------------------------------------------------- #
# Scoped Child-Discount Evaluator                                             #
# --------------------------------------------------------------------------- #


def evaluate_child_discount(
    *,
    program_id: str,
    miles_per_adult: int,
    travelers: int,
    child_travelers_2_to_11: int = 0,
    passenger_ages: Sequence[int] | None = None,
    operating_carrier: str | None = None,
    booking_date: date | None = None,
    profiles: Mapping[str, AwardRealityProfile] | None = None,
) -> ChildDiscountEvaluation:
    """Apply a program's child award discount ONLY when all required conditions are established.

    Integer-only math (basis points). Never silently applies a discount when operating carrier,
    ages, accompanying adult, or effective-date requirements are unestablished or unmet.
    """
    prog = program_id.strip().lower()
    active_profiles = profiles if profiles is not None else get_award_reality_profiles()
    profile = active_profiles.get(prog)
    base_total = miles_per_adult * travelers

    policy: ChildDiscountPolicy | None = None
    if profile is not None:
        if profile.child_discount_policy is not None:
            policy = profile.child_discount_policy
        elif profile.child_discount_bp > 0:
            policy = ChildDiscountPolicy(discount_bp=profile.child_discount_bp)

    if passenger_ages:
        ages_list = list(passenger_ages)
        adults_count = sum(1 for a in ages_list if a >= 18)
        min_age = policy.min_age if policy is not None else 2
        max_age = policy.max_age if policy is not None else 11
        children_in_window = sum(1 for a in ages_list if min_age <= a <= max_age)
        any_minor = any(a < 18 for a in ages_list)
    else:
        adults_count = max(0, travelers - child_travelers_2_to_11)
        children_in_window = child_travelers_2_to_11
        any_minor = child_travelers_2_to_11 > 0

    if not any_minor or children_in_window == 0:
        return ChildDiscountEvaluation(
            total_miles=base_total, applied=False, status="not_applicable"
        )

    if policy is None or policy.discount_bp <= 0:
        return ChildDiscountEvaluation(
            total_miles=base_total, applied=False, status="not_applicable"
        )

    if (
        policy.effective_from is not None
        and booking_date is not None
        and booking_date < policy.effective_from
    ):
        return ChildDiscountEvaluation(
            total_miles=base_total,
            applied=False,
            status="ineligible",
            note=(
                f"Child discount not applied: {prog} child award discount takes effect "
                f"{policy.effective_from.isoformat()} (booking date {booking_date.isoformat()})."
            ),
        )

    if policy.requires_accompanying_adult and adults_count < 1:
        return ChildDiscountEvaluation(
            total_miles=base_total,
            applied=False,
            status="ineligible",
            note=(
                f"Child discount not applied: {prog} {policy.discount_bp // 100}% child discount "
                "requires at least one accompanying adult (18+)."
            ),
        )

    carrier = operating_carrier.strip().upper() if operating_carrier else None
    if policy.eligible_operating_carriers:
        carriers_str = "/".join(policy.eligible_operating_carriers)
        if carrier is None:
            discounted_child = (miles_per_adult * (10_000 - policy.discount_bp)) // 10_000
            conditional_total = (
                (travelers - children_in_window) * miles_per_adult
                + children_in_window * discounted_child
            )
            clarification = (
                f"Confirm operating carrier ({carriers_str}) to establish {prog} "
                f"{policy.discount_bp // 100}% child award discount eligibility "
                f"(ages {policy.min_age}-{policy.max_age}, accompanied by an adult; "
                f"conditional total would be {conditional_total:,} miles "
                f"vs {base_total:,} adult rate)."
            )
            return ChildDiscountEvaluation(
                total_miles=base_total,
                applied=False,
                status="eligibility_unknown",
                note=(
                    f"CHILD_DISCOUNT_ELIGIBILITY_UNKNOWN: Operating carrier unspecified; "
                    f"{prog} {policy.discount_bp // 100}% child discount applies only to "
                    f"{carriers_str}-operated flights (priced conservatively at full adult miles)."
                ),
                clarifications_needed=(clarification,),
            )
        if carrier not in policy.eligible_operating_carriers:
            return ChildDiscountEvaluation(
                total_miles=base_total,
                applied=False,
                status="ineligible",
                note=(
                    f"Child discount not applied: {prog} {policy.discount_bp // 100}% child "
                    f"discount applies only to {carriers_str}-operated flights, not {carrier}."
                ),
            )

    discounted_child_miles = (miles_per_adult * (10_000 - policy.discount_bp)) // 10_000
    total_miles = (
        (travelers - children_in_window) * miles_per_adult
        + children_in_window * discounted_child_miles
    )
    carrier_label = f" on {carrier}-operated flight" if carrier else ""
    return ChildDiscountEvaluation(
        total_miles=total_miles,
        applied=True,
        eligible_children_applied=children_in_window,
        discount_bp_applied=policy.discount_bp,
        status="applied",
        note=(
            f"Applied {policy.discount_bp // 100}% child award discount for "
            f"{children_in_window} child(ren) aged {policy.min_age}-{policy.max_age} "
            f"accompanied by {adults_count} adult(s){carrier_label} ({prog})."
        ),
    )


# --------------------------------------------------------------------------- #
# Date-, Region-, Status-, and Age-Aware Path Restriction Checker             #
# --------------------------------------------------------------------------- #

_CHASE_EMIRATES_END = date(2025, 10, 16)
_EMIRATES_FIRST_RULE_START = date(2025, 5, 12)
_FLYING_BLUE_LIGHT_START = date(2026, 9, 8)
_LH_FIRST_PARTNER_OBSERVED = date(2026, 6, 1)
_AEROPLAN_EK_FIRST_OBSERVED = date(2026, 7, 21)
_QANTAS_EK_FIRST_AGE_OBSERVED = date(2026, 1, 21)
_QANTAS_EK_FIRST_STATUS_OBSERVED = date(2026, 2, 18)

_AMEX_ETIHAD_CUTOFFS: dict[str, tuple[date, str]] = {
    "US": (date(2026, 6, 30), "official issuer notice"),
    "CA": (date(2026, 6, 20), "official issuer notice"),
    "UK": (date(2026, 6, 22), "field-reported, unverified"),
    "GB": (date(2026, 6, 22), "field-reported, unverified"),
    "ICC": (date(2026, 6, 22), "field-reported, unverified"),
    "DE": (date(2026, 6, 15), "field-reported, unverified"),
    "IN": (date(2026, 7, 1), "field-reported, unverified"),
}

_AMEX_REGION_BY_SLUG: dict[str, str] = {
    "amex-mr-us": "US",
    "amex-mr-ca": "CA",
    "amex-mr-uk": "UK",
    "amex-mr-gb": "UK",
    "amex-mr-icc": "ICC",
    "amex-mr-de": "DE",
    "amex-mr-in": "IN",
    "amex-mr-ae": "AE",
}

_SKYWARDS_ELIGIBLE_TIERS = frozenset({"silver", "gold", "platinum"})
_SKYWARDS_INELIGIBLE_TIERS = frozenset({"blue", "none", "member", "basic", "no_status"})
_MM_LX_FIRST_ELIGIBLE_TIERS = frozenset({"senator", "hon", "hon-circle", "hon_circle"})
_MM_LX_FIRST_INELIGIBLE_TIERS = frozenset(
    {"none", "member", "basic", "ftl", "frequent-traveller", "frequent_traveller"}
)
_AEROPLAN_EK_ELIGIBLE_TIERS = frozenset({"35k", "50k", "75k", "super-elite", "super_elite", "se"})
_QANTAS_EK_ELIGIBLE_TIERS = frozenset(
    {"silver", "gold", "platinum", "platinum-one", "platinum_one"}
)

_STATIC_TRAP_WARNINGS: dict[str, str] = {
    "virgin-atlantic": (
        "PRICING_TRAP: Virgin Atlantic Upper Class carries high cash surcharges "
        "(field-observed ~$700 OW US->UK and ~$970 OW UK->US as of April 2026, unverified; "
        "verify live checkout taxes/YQ before transferring)."
    ),
    "etihad-guest": (
        "OPERATIONAL_TRAP: Etihad Guest enforces cancellation rules across all fare brands "
        "(Value/Comfort/Deluxe; Value non-refundable; Comfort may refund taxes as miles; "
        "field 72h vs FAQ 24h cutoff discrepancy — verify live terms before transferring)."
    ),
    "qatar-avios": (
        "OPERATIONAL_TRAP: Qatar Privilege Club My List restricts Burgundy/Silver nominees "
        "to self, Family & Friends (including children), and up to 4 adult (18+) nominees "
        "(6-month lock, >=30d account age); peak dates frequently price at higher Flexi tiers."
    ),
    "jal-mileage-bank": (
        "OPERATIONAL_TRAP: JAL Mileage Bank enforces a 60-day new-account redemption lock "
        "across all JMB awards and sees heavy midnight-JST competition on flagship A350-1000 "
        "cabins."
    ),
    "aa-aadvantage": (
        "OPERATIONAL_TRAP: AA opens at T-331 (~24-30 days after JAL/Cathay/Qatar); "
        "cross-check partner award space on Alaska/BA or by phone before transferring points."
    ),
}


def _format_human_date(d: date) -> str:
    return d.strftime("%B %d, %Y").replace(" 0", " ")


def check_deprecated_or_blocked_path(
    *,
    source_program_id: str | None = None,
    booking_program_id: str | None = None,
    operating_carrier: str | None = None,
    cabin: str = "business",
    booking_date: date | None = None,
    issuer_region: str | None = None,
    program_statuses: Mapping[str, str] | None = None,
    passenger_ages: Sequence[int] | None = None,
    known_edges: Sequence[tuple[str, str]] | None = None,
    funding_path: Sequence[str] | None = None,
    travelers: int = 1,
    program_account_age_days: int | None = None,
    profiles: Mapping[str, AwardRealityProfile] | None = None,
) -> PathTrapCheckResult:
    """Evaluate transfer/booking restrictions with date, region, status, age, and carrier scope.

    Distinguishes:
    - ``ineligible`` (hard block backed by evidenced scope & effective date)
    - ``no_supported_transfer_edge`` (no active edge in the supplied transfer graph)
    - ``eligibility_unknown`` (missing status/age/region or unverified field observation)
    - ``eligible`` (passes known restrictions; ``availability_checked`` remains ``False``)
    """
    src = (source_program_id or "").strip().lower()
    dst = (booking_program_id or "").strip().lower()
    carrier = (operating_carrier or "").strip().upper()
    cab = cabin.strip().lower()
    region = issuer_region.strip().upper() if issuer_region else None
    statuses = {
        k.strip().lower(): v.strip().lower()
        for k, v in (program_statuses or {}).items()
        if isinstance(v, str) and v.strip()
    }
    ages_seq: list[int] | None = list(passenger_ages) if passenger_ages else None
    warnings: list[str] = []
    clarifications: list[str] = []
    eligibility_status: EligibilityStatus = "eligible"

    # 1. Chase UR (US-only currency) -> Emirates Skywards (discontinued Oct 16, 2025)
    if src == "chase-ur" and dst == "emirates-skywards":
        if booking_date is None or booking_date >= _CHASE_EMIRATES_END:
            return PathTrapCheckResult(
                blocked=True,
                block_reason=(
                    "DEAD_ROUTE: Chase Ultimate Rewards (US) discontinued Emirates Skywards "
                    "transfers on Oct 16, 2025. Use another active partner or pay cash."
                ),
                warnings=[],
                eligibility_status="ineligible",
                availability_checked=False,
            )

    # 2. Amex MR -> Etihad Guest (region- and date-scoped)
    if dst == "etihad-guest" and (src == "amex-mr" or src in _AMEX_REGION_BY_SLUG):
        effective_region = _AMEX_REGION_BY_SLUG.get(src) or region
        if effective_region is None:
            eligibility_status = "eligibility_unknown"
            clarifications.append(
                "Specify your American Express issuing market (e.g., US, CA, UK, DE, IN, AE): "
                "Amex->Etihad transfer discontinuation dates vary by region and do not uniformly "
                "apply to Middle East franchises."
            )
            warnings.append(
                "ELIGIBILITY_UNKNOWN: Amex MR -> Etihad Guest transfer availability depends on "
                "card issuing country/region; specify issuer_region before planning a transfer."
            )
        elif effective_region == "AE":
            eligibility_status = "eligibility_unknown"
            warnings.append(
                "AMEX_REGION_VERIFY: Middle East / UAE Amex franchises were outside the mid-2026 "
                "US/CA/EU Etihad transfer removals; verify current local transfer terms before "
                "transferring."
            )
        elif effective_region in _AMEX_ETIHAD_CUTOFFS:
            cutoff, basis = _AMEX_ETIHAD_CUTOFFS[effective_region]
            if booking_date is None or booking_date >= cutoff:
                return PathTrapCheckResult(
                    blocked=True,
                    block_reason=(
                        f"DEAD_ROUTE: American Express Membership Rewards ({effective_region}) "
                        f"discontinued Etihad Guest transfers on {_format_human_date(cutoff)} "
                        f"({basis})."
                    ),
                    warnings=[],
                    eligibility_status="ineligible",
                    availability_checked=False,
                )
        else:
            eligibility_status = "eligibility_unknown"
            clarifications.append(
                f"Verify whether American Express Membership Rewards ({effective_region}) "
                "currently supports Etihad Guest transfers before transferring."
            )
            warnings.append(
                f"AMEX_REGION_VERIFY: Amex MR ({effective_region}) -> Etihad Guest transfer "
                "status is unverified for this issuing market; confirm live local transfer terms."
            )

    # 3. Transfer-graph check (replaces obsolete hard-coded Bilt/US -> Miles & More veto)
    if known_edges is not None and src and dst and src != dst:
        edge_set = {(a.strip().lower(), b.strip().lower()) for a, b in known_edges}
        if (src, dst) not in edge_set:
            return PathTrapCheckResult(
                blocked=True,
                block_reason=(
                    f"NO_SUPPORTED_TRANSFER_EDGE: No approved, date-valid transfer edge from "
                    f"{src} to {dst} in the active knowledge base."
                ),
                warnings=[],
                eligibility_status="no_supported_transfer_edge",
                availability_checked=False,
            )

    # 4. Emirates (EK) First Class (program-scoped; never generalize Skywards cl. 6.13 blindly)
    if cab == "first" and (dst == "emirates-skywards" or carrier == "EK"):
        if dst == "emirates-skywards":
            if booking_date is None or booking_date >= _EMIRATES_FIRST_RULE_START:
                if ages_seq is not None and any(age < 9 for age in ages_seq):
                    return PathTrapCheckResult(
                        blocked=True,
                        block_reason=(
                            "AGE_RESTRICTED: Emirates Skywards First Class Classic Rewards require "
                            "all passengers to be aged 9 or older (Skywards Program Rules cl. "
                            "6.13, effective May 12, 2025)."
                        ),
                        warnings=[],
                        eligibility_status="ineligible",
                        availability_checked=False,
                    )
                skywards_tier = (
                    statuses.get("emirates-skywards")
                    or statuses.get("skywards")
                    or statuses.get("ek")
                )
                if skywards_tier in _SKYWARDS_INELIGIBLE_TIERS:
                    return PathTrapCheckResult(
                        blocked=True,
                        block_reason=(
                            "STATUS_LOCKED: Emirates Skywards First Class Classic Rewards require "
                            "Silver, Gold, or Platinum tier status (Skywards Program Rules cl. "
                            "6.13, effective May 12, 2025); Blue/non-elite members are "
                            "ineligible."
                        ),
                        warnings=[],
                        eligibility_status="ineligible",
                        availability_checked=False,
                    )
                if skywards_tier in _SKYWARDS_ELIGIBLE_TIERS:
                    if ages_seq is None:
                        eligibility_status = "eligibility_unknown"
                        clarifications.append(
                            "Confirm all passengers are aged 9 or older (Emirates Skywards "
                            "cl. 6.13 requires minimum age 9 for First Class Classic Rewards)."
                        )
                        warnings.append(
                            "ELIGIBILITY_CONDITIONAL: Emirates Skywards Silver+ tier satisfies the "
                            "status requirement, but passenger ages (>=9) and live award seat "
                            "availability are not yet confirmed."
                        )
                    else:
                        warnings.append(
                            "AVAILABILITY_NOT_CHECKED: Emirates Skywards First Class status and "
                            "age (>=9) criteria are met; verify live Classic Reward availability "
                            "and carrier surcharges before transferring."
                        )
                else:
                    eligibility_status = "eligibility_unknown"
                    clarifications.append(
                        "Provide your Emirates Skywards tier (Blue, Silver, Gold, Platinum) and "
                        "confirm all passengers are aged 9 or older (Skywards cl. 6.13 restricts "
                        "First Class Classic Rewards to Silver+ members and passengers aged 9+)."
                    )
                    warnings.append(
                        "ELIGIBILITY_UNKNOWN: Emirates Skywards First Class Classic Rewards "
                        "require Silver/Gold/Platinum status and all passengers aged 9+ "
                        "(effective May 12, 2025). Live availability is not checked."
                    )
        elif dst == "aeroplan":
            if booking_date is None or booking_date >= _AEROPLAN_EK_FIRST_OBSERVED:
                ap_tier = statuses.get("aeroplan") or statuses.get("ac")
                ages_ok = ages_seq is not None and all(age >= 9 for age in ages_seq)
                if ages_seq is not None and any(age < 9 for age in ages_seq):
                    eligibility_status = "eligibility_unknown"
                    warnings.append(
                        "PARTNER_RULE_UNVERIFIED: Community reports (unverified, July 2026) note "
                        "Aeroplan may restrict Emirates First awards to passengers aged 9+ and "
                        "35K+ elite members; confirm directly with Aeroplan before transferring."
                    )
                elif ap_tier in _AEROPLAN_EK_ELIGIBLE_TIERS and ages_ok:
                    warnings.append(
                        "PARTNER_RULE_UNVERIFIED: Aeroplan 35K+ and age >=9 meet "
                        "community-reported Emirates First criteria (unverified); verify live "
                        "Aeroplan rules and availability."
                    )
                else:
                    eligibility_status = "eligibility_unknown"
                    clarifications.append(
                        "Confirm Aeroplan tier (community reports cite 35K+ from July 2026, "
                        "unverified) and passenger ages (>=9) before transferring for Emirates "
                        "First."
                    )
                    warnings.append(
                        "PARTNER_RULE_UNVERIFIED: Community reports (unverified) indicate Aeroplan "
                        "may require 35K+ status and age 9+ for Emirates First awards; verify "
                        "live rules."
                    )
        elif dst in {"qantas-frequent-flyer", "qantas-ff"}:
            if booking_date is None or booking_date >= _QANTAS_EK_FIRST_AGE_OBSERVED:
                qf_tier = (
                    statuses.get("qantas-frequent-flyer")
                    or statuses.get("qantas-ff")
                    or statuses.get("qf")
                )
                status_date_applies = (
                    booking_date is None or booking_date >= _QANTAS_EK_FIRST_STATUS_OBSERVED
                )
                ages_ok = ages_seq is not None and all(age >= 9 for age in ages_seq)
                tier_ok = (not status_date_applies) or (qf_tier in _QANTAS_EK_ELIGIBLE_TIERS)
                if tier_ok and ages_ok:
                    warnings.append(
                        "PARTNER_RULE_UNVERIFIED: Qantas Frequent Flyer status and age >=9 meet "
                        "field-reported Emirates First criteria (unverified); verify live rules."
                    )
                else:
                    eligibility_status = "eligibility_unknown"
                    clarifications.append(
                        "Confirm Qantas Frequent Flyer status (Silver+ field-reported from Feb "
                        "2026, unverified) and passenger ages (>=9) before transferring for "
                        "Emirates First."
                    )
                    warnings.append(
                        "PARTNER_RULE_UNVERIFIED: Field reports (unverified) note Qantas Frequent "
                        "Flyer may require Silver+ status and age 9+ for Emirates First awards; "
                        "verify live rules and availability."
                    )
        else:
            eligibility_status = "eligibility_unknown"
            warnings.append(
                f"PARTNER_ELIGIBILITY_VERIFY: Emirates First Class booking rules through "
                f"{dst or 'partner program'} are independent of Emirates Skywards cl. 6.13; "
                "verify partner eligibility and live availability before transferring."
            )

    # 5. Lufthansa (LH) vs SWISS (LX) First Class — evaluated separately
    if cab == "first" and carrier == "LH" and dst != "miles-and-more":
        if booking_date is None or booking_date >= _LH_FIRST_PARTNER_OBSERVED:
            eligibility_status = "eligibility_unknown"
            warnings.append(
                "PARTNER_ACCESS_WARNING: Field observations since June 1, 2026 report Lufthansa "
                "(LH) First Class award space has largely been absent from Star Alliance partner "
                "search tools (field observation, not an official published cutoff; availability "
                "not checked). Verify live partner space or Miles & More access before "
                "transferring."
            )

    if cab == "first" and carrier == "LX":
        if dst == "miles-and-more":
            mm_tier = statuses.get("miles-and-more") or statuses.get("lh") or statuses.get("lx")
            if mm_tier in _MM_LX_FIRST_INELIGIBLE_TIERS:
                return PathTrapCheckResult(
                    blocked=True,
                    block_reason=(
                        "STATUS_LOCKED: SWISS (LX) First Class awards via Miles & More "
                        "historically require Senator or HON Circle status (verify current "
                        "Miles & More terms)."
                    ),
                    warnings=[],
                    eligibility_status="ineligible",
                    availability_checked=False,
                )
            if mm_tier in _MM_LX_FIRST_ELIGIBLE_TIERS:
                warnings.append(
                    "AVAILABILITY_NOT_CHECKED: Miles & More Senator/HON status satisfies "
                    "historical SWISS (LX) First access criteria; verify live availability."
                )
            else:
                eligibility_status = "eligibility_unknown"
                clarifications.append(
                    "Provide your Miles & More tier (SWISS First Class awards via Miles & More "
                    "historically require Senator or HON Circle status)."
                )
                warnings.append(
                    "ELIGIBILITY_UNKNOWN: SWISS (LX) First Class awards via Miles & More "
                    "historically require Senator or HON Circle status; availability not checked."
                )
        else:
            eligibility_status = "eligibility_unknown"
            warnings.append(
                "PARTNER_ACCESS_WARNING: SWISS (LX) First Class is historically restricted "
                "primarily to Miles & More Senator/HON Circle members and rarely released to "
                "Star Alliance partners; live availability is not checked."
            )

    if cab == "first" and not carrier and dst in {"miles-and-more", "aeroplan"}:
        eligibility_status = "eligibility_unknown"
        clarifications.append(
            "Say which airline operates the flight: some airlines keep first class awards for "
            "members with status, or do not offer them to partner programs."
        )
        warnings.append(
            "ELIGIBILITY_UNKNOWN: Whether you can book this first class award depends on the "
            "airline that operates the flight, and that airline is not known yet."
        )

    # 6. Scoped Flying Blue Business Light warning (AF/KL metal only, effective Sept 8, 2026)
    if dst == "flying-blue" and cab == "business":
        fb_tier = statuses.get("flying-blue") or statuses.get("af") or statuses.get("kl")
        if (booking_date is None or booking_date >= _FLYING_BLUE_LIGHT_START) and (
            not carrier or carrier in {"AF", "KL"}
        ):
            if fb_tier not in {"platinum", "ultimate"}:
                carrier_scope = (
                    f"{carrier}-operated flight"
                    if carrier in {"AF", "KL"}
                    else "AF/KL-operated flights (partner-operated flights excluded)"
                )
                warnings.append(
                    f"PRICING_TRAP: Flying Blue Business Light on {carrier_scope} (effective "
                    "Sept 8, 2026) excludes lounge access, free advance seat selection, and "
                    "refunds; Business Standard adds ~20-30% miles (Platinum/Ultimate exempt)."
                )

    # Check consecutive hops in multi-source / multi-hop funding_path legs
    if funding_path and len(funding_path) >= 2:
        for hop_from, hop_to in zip(funding_path[:-1], funding_path[1:], strict=False):
            if hop_from.startswith("buy:") or hop_to.startswith("buy:"):
                continue
            hop_dst = hop_to.strip().lower()
            if not hop_dst:
                continue
            for part in hop_from.split("+"):
                part_clean = part.strip().lower()
                if not part_clean or part_clean == hop_dst:
                    continue
                if part_clean == src and hop_dst == dst:
                    continue
                sub = check_deprecated_or_blocked_path(
                    source_program_id=part_clean,
                    booking_program_id=hop_dst,
                    operating_carrier=carrier or None,
                    cabin=cab,
                    booking_date=booking_date,
                    issuer_region=region,
                    program_statuses=statuses,
                    passenger_ages=ages_seq,
                    known_edges=known_edges,
                    travelers=travelers,
                    profiles=profiles,
                )
                if sub.blocked:
                    return sub
                if sub.eligibility_status == "eligibility_unknown":
                    eligibility_status = "eligibility_unknown"
                for c in sub.clarifications_needed:
                    if c not in clarifications:
                        clarifications.append(c)
                for w in sub.warnings:
                    if w not in warnings:
                        warnings.append(w)

    # 7. Remaining cleaned static operational/pricing warnings
    if (
        dst == "jal-mileage-bank"
        and program_account_age_days is not None
        and program_account_age_days < 60
    ):
        return PathTrapCheckResult(
            blocked=True,
            block_reason=(
                f"ACCOUNT_AGE_LOCKED: JAL Mileage Bank enforces a 60-day new-account lock "
                f"across all JMB awards (current account age: {program_account_age_days} days)."
            ),
            warnings=[],
            eligibility_status="ineligible",
            availability_checked=False,
        )
    if dst in _STATIC_TRAP_WARNINGS:
        warnings.append(_STATIC_TRAP_WARNINGS[dst])

    # 8. Softened party-size seat scarcity warning (party size alone never proves impossibility)
    active_profiles = profiles if profiles is not None else get_award_reality_profiles()
    active_profile = active_profiles.get(dst)
    if (
        travelers >= 3
        and cab in {"business", "first"}
        and active_profile is not None
        and not active_profile.family_of_4_business_feasible
    ):
        warnings.append(
            f"FAMILY_SEAT_SCARCITY (availability not checked): {active_profile.program_name} "
            f"typically releases limited saver seats per flight "
            f"({active_profile.typical_business_saver_seats}); booking {travelers} {cab} seats "
            "on a single flight may require splitting flights, dates, or cabins — verify live "
            "availability before transferring."
        )

    # 9. Surface reviewed/published operational-profile trap updates dynamically
    if active_profile is not None and is_approved_award_profile(active_profile):
        for trap in (*active_profile.pricing_traps, *active_profile.operational_traps):
            tagged = f"REVIEWED_PROFILE_NOTE: {trap}"
            if tagged not in warnings:
                warnings.append(tagged)

    return PathTrapCheckResult(
        blocked=False,
        block_reason=None,
        warnings=list(dict.fromkeys(warnings)),
        eligibility_status=eligibility_status,
        availability_checked=False,
        clarifications_needed=list(dict.fromkeys(clarifications)),
    )
