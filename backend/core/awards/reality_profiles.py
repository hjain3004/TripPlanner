"""Nov 2026 award booking reality profiles, family feasibility, & dead-route detector."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from core.models import Provenance

DifficultyRating = Literal["EXTREME", "HIGH", "MODERATE", "ACCESSIBLE"]

_PROFILE_DATE = date(2026, 11, 28)


def _profile_prov(notes: str) -> Provenance:
    return Provenance(
        source_url="file://tripwise-ingestion-data/airline_award_reality_profiles_2026_11.json",
        source_type="manual_curation",
        last_verified=_PROFILE_DATE,
        verified_by="UNVERIFIED",
        needs_verification=True,
        confidence=0.8,
        notes=notes,
    )


class AwardRealityProfile(BaseModel):
    """Operational reality profile capturing release windows, sniping, & 2026 program traps."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    program_id: str = Field(min_length=1)
    difficulty_rating: DifficultyRating
    calendar_open_days: int = Field(gt=0)
    exact_drop_time: str
    partner_lag_notes: str
    typical_saver_seats_business: str
    family_of_4_business_feasible: bool
    child_discount_bp: int = Field(default=0, ge=0, le=10_000)
    sniping_warning: str
    pricing_traps: list[str] = Field(default_factory=list)
    operational_traps: list[str] = Field(default_factory=list)
    workarounds: list[str] = Field(default_factory=list)
    blunt_reality_check: str
    provenance: Provenance


class PathTrapCheckResult(BaseModel):
    """Result of deterministic dead-route, status-lock, and 2026 hype-trap evaluation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    blocked: bool = False
    block_reason: str | None = None
    warnings: list[str] = Field(default_factory=list)


AWARD_REALITY_PROFILES: dict[str, AwardRealityProfile] = {
    "qatar-avios": AwardRealityProfile(
        program_id="qatar-avios",
        difficulty_rating="HIGH",
        calendar_open_days=361,
        exact_drop_time="~03:00 Doha time reported on Reddit (00:00 UTC via BA at 355d)",
        partner_lag_notes=(
            "BA/Avios opens at 355d (00:00 UTC); AA 331d; Alaska Atmos 330d; "
            "partner awards booked via Privilege Club require >=96h advance request."
        ),
        typical_saver_seats_business=(
            "0-2 saver Qsuites (no guarantee; Flexi-only on peak/married segments)"
        ),
        family_of_4_business_feasible=False,
        child_discount_bp=0,
        sniping_warning=(
            "High competition on JFK/LHR/CDG; live alert tools accelerate sellouts."
        ),
        pricing_traps=[
            "Unpublished peak calendar (US-DOH 70k off-peak vs ~94.5k peak Saver).",
            "Flexi 2x pricing cliff (140k-190k+) and married-segment Flexi-only locks.",
        ],
        operational_traps=[
            "June 16, 2026 'My List' restricts Burgundy/Silver to max 4 adult (18+) nominees "
            "locked for 6 months.",
            "Aircraft swaps out of Qsuites; Feb 28, 2026 Doha airspace disruption; 36m expiry.",
        ],
        workarounds=[
            "Bridge Avios 1:1 from BA/Finnair/Iberia/Aer Lingus.",
            "Book beyond Doha (e.g., 85k MLE with Doha stopover) or watch 5th-of-month deals.",
            "Use AA 5-day free holds at T-331 if partner space survives.",
        ],
        blunt_reality_check=(
            "Off-peak 70k Qsuites still appear via secondary US hubs and bulk drops, but "
            "peak/married-segment Flexi cliffs and 'My List' nominee locks punish groups."
        ),
        provenance=_profile_prov("Nov 2026 award reality profile: qatar-avios; UNVERIFIED."),
    ),
    "ana-mileage-club": AwardRealityProfile(
        program_id="ana-mileage-club",
        difficulty_rating="EXTREME",
        calendar_open_days=355,
        exact_drop_time="09:00 JST (00:00 UTC)",
        partner_lag_notes=(
            "Aeroplan matches 355d (357d 7:00 PM ET reported Jan 2026); United 337d (-18d); "
            "Virgin Atlantic 330-331d (-24 to -25d)."
        ),
        typical_saver_seats_business="1-2 seats (0 seats possible at release)",
        family_of_4_business_feasible=False,
        child_discount_bp=0,
        sniping_warning=(
            "Seconds to a few hours at 09:00 JST; 99% of schedule-open J/F vanishes before "
            "Virgin Atlantic's 330d window."
        ),
        pricing_traps=[
            "Seasonal fixed charts (The Room 50k OW low / 165k RT high; The Suite up to 300k RT).",
            "~JPY 55,000 (~$370) fuel surcharge; one-way awards live June 24, 2025.",
        ],
        operational_traps=[
            "Awards restricted to member and relatives within 2 degrees of kinship.",
            "Amex-only US bank partner with 1-3 day lag and zero holds; 36m expiry; 96h cutoff.",
        ],
        workarounds=[
            "Book via Aeroplan at 355-357d for instant transfers.",
            "Hunt T-14 to T-21 close-in drops (verify UA phantom space directly on ANA).",
            "Call Virgin Atlantic (800-365-9500) with 24h phone hold for surviving F.",
        ],
        blunt_reality_check=(
            "One-way rules retired dummy returns in June 2025, yet 1-3 day Amex lags, two-degree "
            "kinship limits, and instant T-355 sellouts defeat most casual travelers."
        ),
        provenance=_profile_prov("Nov 2026 award reality profile: ana-mileage-club; UNVERIFIED."),
    ),
    "jal-mileage-bank": AwardRealityProfile(
        program_id="jal-mileage-bank",
        difficulty_rating="EXTREME",
        calendar_open_days=360,
        exact_drop_time="00:00 JST (15:00 UTC)",
        partner_lag_notes=(
            "Cathay Asia Miles 360d; BA/Finnair 355-361d; AA 331d (-29d); Alaska Atmos 330d (-30d)."
        ),
        typical_saver_seats_business="1 seat on A350/777 at T-360 (0-4 sporadic on select routes)",
        family_of_4_business_feasible=False,
        child_discount_bp=0,
        sniping_warning=(
            "Under 20 seconds for A350-1000 Business at 00:00 JST; refundable-ticket broker "
            "cancellation exploits dismantled."
        ),
        pricing_traps=[
            "A350-1000 Business prices at ~100k JMB vs 55k on 777-300.",
            "Bimonthly kerosene-indexed YQ surcharges (Reddit DPs up to ~$900); 3,100 JPY cancel.",
        ],
        operational_traps=[
            "60-day new account lockout (<=7 days via Bilt/Capital One transfer seeding).",
            "36-month hard expiry; 48h online / 24h phone cutoffs; domestic married segments.",
        ],
        workarounds=[
            "Age JMB account 60+ days (or seed 1k Bilt/C1 points) and snipe 00:00 JST.",
            "Use BA/Finnair/Cathay at 355-361d before AA opens, or hunt T-7 via AS/AA.",
        ],
        blunt_reality_check=(
            "Sub-20-second midnight-JST sellouts on A350s and 60-day new-account locks leave "
            "330-day AA/AS planners battling close-in scraps and 2026 AA phantom glitches."
        ),
        provenance=_profile_prov("Nov 2026 award reality profile: jal-mileage-bank; UNVERIFIED."),
    ),
    "krisflyer": AwardRealityProfile(
        program_id="krisflyer",
        difficulty_rating="HIGH",
        calendar_open_days=355,
        exact_drop_time="08:00 SGT / 00:00 UTC (00:00 ET observed for JFK-SIN)",
        partner_lag_notes=(
            "Long-haul Business/Suites blocked to most Star Alliance partners except "
            "Air Canada Aeroplan and Virgin Australia Velocity."
        ),
        typical_saver_seats_business="Very limited at open; rapid waitlist on popular routes",
        family_of_4_business_feasible=False,
        child_discount_bp=0,
        sniping_warning=(
            "Saver Business on peak routes (e.g., SIN-TYO Nov) sells out in <5m at T-355 08:00 SGT."
        ),
        pricing_traps=[
            "Nov 1, 2025 devaluation hiked charts up to 18-20% (Zone 10 J +18%, F +15%).",
            "Dynamic 'Access' tier prices dramatically higher once Saver clears out.",
        ],
        operational_traps=[
            "Waitlists ranked Solitaire > PPS > Gold > Silver > Blue rarely clear for non-elites "
            "and auto-cancel at T-14.",
            "2026 search-activity account locks; 36-month hard expiry; connecting leg T-355 locks.",
        ],
        workarounds=[
            "Book JFK-SIN nonstop separately at T-355; target Mon-Thu off-peak flights.",
            "Target secondary Japan cities (KIX/NGO/FUK) and monitor Aeroplan for SQ J.",
        ],
        blunt_reality_check=(
            "Following Nov 2025 rate hikes and dynamic Access pricing, KrisFlyer Saver demands "
            "T-355 minute-zero execution; non-elite waitlists rarely clear."
        ),
        provenance=_profile_prov("Nov 2026 award reality profile: krisflyer; UNVERIFIED."),
    ),
    "flying-blue": AwardRealityProfile(
        program_id="flying-blue",
        difficulty_rating="MODERATE",
        calendar_open_days=359,
        exact_drop_time="00:00 CET",
        partner_lag_notes=(
            "Virgin Atlantic books AF metal up to 300-331d out; mixed AF/KL + partner itineraries "
            "force higher Standard fare."
        ),
        typical_saver_seats_business="Dynamic (4-8+ floor seats confirmed on single flights)",
        family_of_4_business_feasible=True,
        child_discount_bp=2_500,
        sniping_warning=(
            "Lower bot vulnerability due to dynamic multi-seat drops, though summer Promo Rewards "
            "sell down quickly."
        ),
        pricing_traps=[
            "Sept 8, 2026 Light/Standard/Flex rollout: 60k 'Light' (45k Promo) excludes lounge "
            "access and changes/refunds; 'Standard' adds +25-30% miles (~75k+).",
            "Dynamic peaks spike to 483,500+ miles; ~$263-$335 OW taxes/fees.",
        ],
        operational_traps=[
            "La Premiere strictly locked to Platinum/Ultimate elites (max 1 seat).",
            "24-month earning expiry rule (May 4, 2026); Sept 2026 IT/phantom Delta glitches.",
        ],
        workarounds=[
            "Use the 25% child discount for kids aged 2-11 on families of 4.",
            "Stack 25% Promo Rewards (45k) with 20% bank bonuses for 37.5k net US-Europe J.",
            "Add free onward Europe connections from CDG/AMS.",
        ],
        blunt_reality_check=(
            "Still the premier multi-seat transatlantic program for families (4-8+ J seats + 25% "
            "child discount), though Sept 2026 Business Light strips lounge/refunds."
        ),
        provenance=_profile_prov("Nov 2026 award reality profile: flying-blue; UNVERIFIED."),
    ),
    "virgin-atlantic": AwardRealityProfile(
        program_id="virgin-atlantic",
        difficulty_rating="MODERATE",
        calendar_open_days=331,
        exact_drop_time="Unverified in available 2024-2026 records",
        partner_lag_notes=(
            "ANA access opens at 330-331d (lagging AMC/Aeroplan by 24-25d); AF books up to 300d."
        ),
        typical_saver_seats_business="Dynamic (guaranteed 2 UC / 2 PE / 8 Y scrapped Oct 2024)",
        family_of_4_business_feasible=True,
        child_discount_bp=0,
        sniping_warning=(
            "Dynamic pricing absorbs VS-metal rushes; 99% of schedule-open ANA space sells out "
            "before Virgin's 330d window."
        ),
        pricing_traps=[
            "June 2025 & April 2026 fee hikes pushed US-UK Upper Class to $497-$701 OW and "
            "UK-US to ~$970 OW; Delta One Europe carries $1,000+ OW fees.",
            "Change/cancel doubled to $100; non-Saver dynamic Upper Class spikes sharply.",
        ],
        operational_traps=[
            "ANA awards require calling 800-365-9500 (24h hold) and are blocked inside T-14 J.",
        ],
        workarounds=[
            "Pair 6k Y / 29k UC Savers with 30-40% Chase/Amex transfer bonuses.",
            "Target low-surcharge partners (Air New Zealand, LATAM); use 24h ANA phone holds.",
        ],
        blunt_reality_check=(
            "Easy dynamically and cheap in points during 30-40% transfer bonuses, but "
            "~$1,500-$1,670 RT Upper Class cash fees turn Saver awards into cash-heavy tickets."
        ),
        provenance=_profile_prov("Nov 2026 award reality profile: virgin-atlantic; UNVERIFIED."),
    ),
    "ba-avios": AwardRealityProfile(
        program_id="ba-avios",
        difficulty_rating="MODERATE",
        calendar_open_days=355,
        exact_drop_time="00:00 UTC",
        partner_lag_notes=(
            "Trails Qatar/Finnair (361d) and Cathay/JAL (360d) by 5-6d; leads AA (331d) by 24d."
        ),
        typical_saver_seats_business="4 Club World seats guaranteed per LHR/LGW flight (2 at LCY)",
        family_of_4_business_feasible=True,
        child_discount_bp=0,
        sniping_warning=(
            "T-355 00:00 UTC sniping needed mainly for Sydney, Cape Town, Maldives, and Tokyo."
        ),
        pricing_traps=[
            "Non-Avios partners (CX, AA, JL) always charge Peak pricing.",
            "Steep BA surcharges (LHR-TYO 220k + £575 RT) and rising April 2027 UK APD (£261 J).",
        ],
        operational_traps=[
            "90-day account age required for Iberia transfers; 2026 BA->Finnair verification "
            "glitches; swaps to older A380 Club World; £35/$55 cancel fee.",
        ],
        workarounds=[
            "Book 4 guaranteed Club World seats at 00:00 UTC T-355 via avios.com.",
            "Bridge Avios 1:1 to Qatar/Finnair when cheaper; apply UK BAPP 2-4-1 vouchers.",
        ],
        blunt_reality_check=(
            "Unmatched 4-seat Business guarantee at T-355 makes BA a dependable family workhorse "
            "despite heavy UK surcharges and partner peak pricing."
        ),
        provenance=_profile_prov("Nov 2026 award reality profile: ba-avios; UNVERIFIED."),
    ),
    "finnair-avios": AwardRealityProfile(
        program_id="finnair-avios",
        difficulty_rating="MODERATE",
        calendar_open_days=361,
        exact_drop_time="Irregular hourly releases around 360d (no fixed daily timestamp)",
        partner_lag_notes="Shares Avios pool with ba.com; AA/AS lag by 30-31 days.",
        typical_saver_seats_business=(
            "2 Business seats guaranteed per long-haul (shared w/ upgrades)"
        ),
        family_of_4_business_feasible=False,
        child_discount_bp=0,
        sniping_warning=(
            "Tokyo Haneda sells rapidly; erratic hourly drops deter second-level bot sniping."
        ),
        pricing_traps=[
            "Fixed zone chart (125k RT HEL-TYO/SIN/LAX J) shares 2-seat cap with upgrades.",
            "Large cash fee divergence between ba.com and finnair.com on identical Finnair metal.",
        ],
        operational_traps=[
            "Late-2026 account locks freezing Avios and inability to confirm some space with 0 "
            "Avios on balance; EUR 50 cancel fee; no-recline AirLounge shell seats.",
        ],
        workarounds=[
            "Split families 2 Business + 2 Premium Economy; add free Nordic/Baltic feeders.",
            "Compare ba.com vs finnair.com fees before ticketing; leverage 1:1 Avios bridge.",
        ],
        blunt_reality_check=(
            "Strong 125k RT Asia pricing for couples, but strict 2-seat Business caps block "
            "all-Business families of 4 and late-2026 account locks warrant caution."
        ),
        provenance=_profile_prov("Nov 2026 award reality profile: finnair-avios; UNVERIFIED."),
    ),
    "cathay-asia-miles": AwardRealityProfile(
        program_id="cathay-asia-miles",
        difficulty_rating="HIGH",
        calendar_open_days=360,
        exact_drop_time="00:00 UTC (08:00 HKT)",
        partner_lag_notes=(
            "29-30d ahead of AA (331d) and Alaska (330d); throttles long-haul J/F to partners."
        ),
        typical_saver_seats_business="Irregular route batches (former 2 J guarantee debunked 2026)",
        family_of_4_business_feasible=False,
        child_discount_bp=0,
        sniping_warning="High demand for 360d JAL/CX space clears dropped batches rapidly.",
        pricing_traps=[
            "Three devaluations (Apr 2025, May 2026, Jan 5 2027: partner awards +7.5% to +20%, "
            "Companion Ticket scrapped).",
            "US Amex 5:4 transfer ratio; rising 2026 fuel surcharges; $120/17k cancel fee.",
        ],
        operational_traps=[
            "Jan 1, 2027 Diamond Class J perk ended; severe partner throttling; peak month skips.",
        ],
        workarounds=[
            "Search YVR/SEA/SFO/LAX individually one-way.",
            "Use oneworld Multi-Carrier Award chart for multi-stop itineraries.",
        ],
        blunt_reality_check=(
            "Unpredictable batch dumps and three devaluations inside two years make multi-seat "
            "Business across families nearly impossible."
        ),
        provenance=_profile_prov("Nov 2026 award reality profile: cathay-asia-miles; UNVERIFIED."),
    ),
    "aeroplan": AwardRealityProfile(
        program_id="aeroplan",
        difficulty_rating="HIGH",
        calendar_open_days=355,
        exact_drop_time="00:00 UTC (ANA J/F reported at 357d 7:00 PM ET)",
        partner_lag_notes=(
            "Beats United (337d) by 18d; LH First = 0 (dead June 1, 2026); LX First = 0; "
            "Etihad J/F = 0; EK First locked behind 35K+."
        ),
        typical_saver_seats_business="Partner-dependent (ANA ~2 J; SQ sporadic J; EY = 0)",
        family_of_4_business_feasible=False,
        child_discount_bp=0,
        sniping_warning=(
            "Broker squatting fleets and scraping competition strip prime ANA/SQ space fast."
        ),
        pricing_traps=[
            "Dynamic AC metal and Emirates/flydubai (July 2026 dynamic partner pricing).",
            "April 25, 2026 partner rate increases + flat $39 CAD fee (zero carrier YQ).",
        ],
        operational_traps=[
            "July 21, 2026 EK First restricted to Aeroplan 35K+ elites; China/HKG/MFM "
            "fraud blocks.",
            "Intermittent LH Group blocks; rampant TK phantom space; Family Sharing cooldowns.",
        ],
        workarounds=[
            "Target ANA's 357d 7:00 PM ET drop or exploit unique SQ long-haul Business access.",
            "Call agents for fee waivers when fraud filters block valid LH/China partner space.",
        ],
        blunt_reality_check=(
            "Zero carrier YQ remains gold, yet dead Etihad/LH First pipelines, 35K locks on EK "
            "First, and broker squatting leave prime partner routes barren."
        ),
        provenance=_profile_prov("Nov 2026 award reality profile: aeroplan; UNVERIFIED."),
    ),
    "miles-and-more": AwardRealityProfile(
        program_id="miles-and-more",
        difficulty_rating="EXTREME",
        calendar_open_days=360,
        exact_drop_time="Unverified in 2024-2026 records (SWISS ~300d)",
        partner_lag_notes=(
            "Lufthansa First completely blocked to ALL Star Alliance partners since June 1, 2026; "
            "SWISS First M&M Senator/HON only."
        ),
        typical_saver_seats_business="Dynamic on LH/LX/OS (fixed saver chart killed June 3, 2025)",
        family_of_4_business_feasible=False,
        child_discount_bp=0,
        sniping_warning=(
            "Partner bot sniping eliminated by June 2026 F partner cutoff and zero US bank feeds."
        ),
        pricing_traps=[
            "June 3, 2025 dynamic overhaul killed fixed LH/LX charts and Mileage Bargains.",
            "Partner EU-NA Business 125k-170k RT + $800+ OW carrier surcharges.",
        ],
        operational_traps=[
            "Zero major US bank or Marriott Bonvoy transfer partners (Nov 2026).",
            "Strict married-segment & POS pricing; 36m expiry unless FTL+ or co-brand card.",
        ],
        workarounds=[
            "Earn M&M Senator for SWISS First access + 50%-off Senator Companion Award.",
            "Price alternative European origins (e.g., BUD) to lower POS carrier surcharges.",
        ],
        blunt_reality_check=(
            "Partner Lufthansa First died June 1, 2026, leaving a surcharge-heavy dynamic "
            "program inaccessible to major US transferable card currencies."
        ),
        provenance=_profile_prov("Nov 2026 award reality profile: miles-and-more; UNVERIFIED."),
    ),
    "emirates-skywards": AwardRealityProfile(
        program_id="emirates-skywards",
        difficulty_rating="EXTREME",
        calendar_open_days=360,
        exact_drop_time="Unverified in available 2024-2026 records",
        partner_lag_notes=(
            "Qantas (353d) and Aeroplan (355d) enforce parallel 2026 First Class status/age gates."
        ),
        typical_saver_seats_business="Limited Classic Saver (round-trip required on most routes)",
        family_of_4_business_feasible=False,
        child_discount_bp=0,
        sniping_warning=(
            "Non-elite First Class blocked across Skywards Silver+, Qantas Silver+, Aeroplan 35K+."
        ),
        pricing_traps=[
            "US bank collapse: Citi Jul 2025, Amex 5:4 Sep 2025, Chase EXITED Oct 16 2025, "
            "Cap1 2:1.5 Jan 2026.",
            "RT-only Business Saver (~192k + ~$1,719 RT JFK-DXB); Qantas 299.3k+A$1,847 F hike.",
        ],
        operational_traps=[
            "First Class locked to Skywards Silver+ (May 2025), Qantas Silver+ & age >=9, and "
            "Aeroplan 35K+ (Jul 2026).",
        ],
        workarounds=[
            "Get Year 1 Silver via Emirates Barclays Mastercard ($99 AF) or book Business & "
            "upgrade.",
            "Earn Aeroplan 35K for surcharge-free EK F or book Premium Economy Classic.",
        ],
        blunt_reality_check=(
            "Triple-locked behind status walls across Skywards, Qantas, and Aeroplan while "
            "Chase exited Oct 2025, US bank ratios collapsed, and RT fees topped $1,700."
        ),
        provenance=_profile_prov("Nov 2026 award reality profile: emirates-skywards; UNVERIFIED."),
    ),
    "turkish-miles-and-smiles": AwardRealityProfile(
        program_id="turkish-miles-and-smiles",
        difficulty_rating="HIGH",
        calendar_open_days=354,
        exact_drop_time="Unverified in available records (partner search horizon 331d)",
        partner_lag_notes=(
            "Partner access plagued by rampant phantom space on Aeroplan & Star Alliance portals."
        ),
        typical_saver_seats_business="Scarce Promotional ('I') seats only",
        family_of_4_business_feasible=False,
        child_discount_bp=0,
        sniping_warning="Broken checkout flows and IT glitches routinely disrupt online ticketing.",
        pricing_traps=[
            "65k Promo -> 135k-140k Standard Business cliff (>2x jump); Feb 2024 per-segment "
            "pricing.",
            "Dec 3, 2025 domestic partner hike (+50% to +167%).",
        ],
        operational_traps=[
            "Rampant phantom space and checkout payment failures unresolved by call centers.",
            "Hard 3-calendar-year expiry (Dec 31 yr 3; $20/1k to extend); scheduled IT blackouts.",
        ],
        workarounds=[
            "Book nonstop US/Asia -> IST (65k Promo) without onward connections.",
            "Transfer Citi/Cap1/Bilt 1:1 ONLY after verifying ticketable space via call center.",
        ],
        blunt_reality_check=(
            "Back-to-back 2024 and Dec 2025 devaluations gutted classic sweet spots, leaving "
            "broken payment tech and unforgiving 3-calendar-year mileage expiry."
        ),
        provenance=_profile_prov(
            "Nov 2026 award reality profile: turkish-miles-and-smiles; UNVERIFIED."
        ),
    ),
    "etihad-guest": AwardRealityProfile(
        program_id="etihad-guest",
        difficulty_rating="HIGH",
        calendar_open_days=330,
        exact_drop_time="Unverified in available records (330-360d tracker range)",
        partner_lag_notes=(
            "Zero Business/First on Aeroplan; AA blocked from Etihad J/F outside T-30."
        ),
        typical_saver_seats_business="Limited fixed Promo/Saver seats + dynamic commercial tiers",
        family_of_4_business_feasible=False,
        child_discount_bp=0,
        sniping_warning="Partner lockdowns (AC=0, AA >T-30=0) and harsh cancel fees deter casuals.",
        pricing_traps=[
            "Nov 13, 2025 rules: Value = 100% non-refundable (600 AED change); Comfort = 25% "
            "miles cancel penalty; ZERO changes/cancels inside 72h on ANY fare.",
        ],
        operational_traps=[
            "US Amex MR transfers ENDED June 30, 2026; 18m inactivity expiry; abrupt locks.",
            "UAE Chauffeur excluded on Value awards; phone-only per-segment partner awards.",
        ],
        workarounds=[
            "Use American AAdvantage inside T-30 for free cancellation and zero carrier fees.",
            "Weigh Deluxe (free cancel >72h) vs Comfort's 25% forfeiture before booking direct.",
        ],
        blunt_reality_check=(
            "Industry-worst cancellation penalties (zero changes inside 72h on all tiers) and the "
            "June 30, 2026 US Amex exit make direct Etihad bookings high-stakes traps."
        ),
        provenance=_profile_prov("Nov 2026 award reality profile: etihad-guest; UNVERIFIED."),
    ),
    "aa-aadvantage": AwardRealityProfile(
        program_id="aa-aadvantage",
        difficulty_rating="HIGH",
        calendar_open_days=331,
        exact_drop_time="00:00 CT/EST cited (dynamic pricing often settles later)",
        partner_lag_notes=(
            "Trails JAL/Cathay (360d) by 29d and Qatar/Finnair (361d) by 30d; blocks partners "
            "on AA metal inside 144h (2026)."
        ),
        typical_saver_seats_business="0 TPAC JL at T-331; dynamic AA Europe hits ~400k OW at open",
        family_of_4_business_feasible=False,
        child_discount_bp=0,
        sniping_warning=(
            "T-7 JAL drops sell instantly leaving 30-60m ghost/phantom residues across AA & AS."
        ),
        pricing_traps=[
            "Own-metal dynamic Europe Business ~400k OW at T-331; partner charts fixed w/ $0 YQ.",
        ],
        operational_traps=[
            "Severe 2026 JAL phantom space crisis (March 2026+: checkout failures up to 30/30).",
            "144h close-in AA partner block; Etihad T-30 block; AA-Hyatt partnership ending.",
        ],
        workarounds=[
            "Cross-verify JAL space on Alaska Atmos first before trying AA checkout.",
            "Use 5-day free Qatar holds and free award cancellation on backup speculative trips.",
        ],
        blunt_reality_check=(
            "Unbeatable on value, free cancellations, and 5-day QR holds—if you survive 2026's "
            "relentless JAL phantom bugs and accept T-7 last-minute hunting."
        ),
        provenance=_profile_prov("Nov 2026 award reality profile: aa-aadvantage; UNVERIFIED."),
    ),
    "alaska-mileage-plan": AwardRealityProfile(
        program_id="alaska-mileage-plan",
        difficulty_rating="HIGH",
        calendar_open_days=330,
        exact_drop_time="Unverified in available 2024-2026 records",
        partner_lag_notes="Trails JAL/Cathay (360d) by 30d and Qatar/Finnair (361d) by 31d.",
        typical_saver_seats_business="Leftover/close-in partner seats only (CX JFK-HKG blocked)",
        family_of_4_business_feasible=False,
        child_discount_bp=0,
        sniping_warning="Surviving T-14/T-7 JAL/QR seats clear rapidly among alert hunters.",
        pricing_traps=[
            "Aug 2025 distance-based partner charts; July 1/2 2026 $20 partner OW & $30 phone fee.",
            "Mixed-cabin awards price entirely at the highest cabin.",
        ],
        operational_traps=[
            "No holds before Bilt (1:1) / Marriott (3:1) transfers; non-US >=72h cutoff.",
            "No direct transfers from Chase, Amex, Citi, or Capital One.",
        ],
        workarounds=[
            "Build free 14-day international stopovers; split domestic feeders to avoid full "
            "J rate.",
            "Use Atmos Summit card to waive the $20 partner award fee.",
        ],
        blunt_reality_check=(
            "Free 14-day stopovers and $0 partner YQ remain elite, yet July 2026 booking fees, "
            "sparse CX Business, and 330-day lag hamper advance trips."
        ),
        provenance=_profile_prov(
            "Nov 2026 award reality profile: alaska-mileage-plan; UNVERIFIED."
        ),
    ),
}

_TRAP_BY_PROGRAM: dict[str, str] = {
    "flying-blue": (
        "2026_TRAP (Sept 8, 2026): Flying Blue 'Business Light' excludes lounge access and "
        "changes/refunds; 'Standard' adds +25-30% miles (~75k+)."
    ),
    "virgin-atlantic": (
        "2026_TRAP (Apr 2026 fees): Upper Class carrier fees hit $497-$701 OW (US->UK) and "
        "~$970 OW (UK->US); Delta One Europe carries $1,000+ OW fees."
    ),
    "etihad-guest": (
        "2026_TRAP (Nov 2025 rules): Zero changes/cancels inside 72h on ALL tiers; Value awards "
        "are 100% non-refundable and Comfort forfeits 25% of miles."
    ),
    "qatar-avios": (
        "2026_TRAP (June 16, 2026): Qatar 'My List' restricts Burgundy/Silver accounts to 4 adult "
        "(18+) nominees locked for 6 months; Flexi spikes 2x (140k-190k+)."
    ),
    "jal-mileage-bank": (
        "2026_TRAP (Bot sniping & lock): A350-1000 midnight-JST drops sell out in <20 seconds; "
        "new accounts face a 60-day partner lock (<=7d if seeded via Bilt/Cap1)."
    ),
    "aa-aadvantage": (
        "2026_TRAP (Phantom crisis): Severe 2026 JAL phantom space glitches on AA.com — "
        "cross-check live space on Alaska Atmos or BA/Finnair before booking."
    ),
    "alaska-mileage-plan": (
        "2026_TRAP (July 2026 fees): $20 OW partner fee ($30 phone) applies; 330d window lags "
        "JAL/Qatar by 30-31 days."
    ),
    "krisflyer": (
        "2026_TRAP (Nov 2025 hikes): Saver charts hiked up to 18-20%, dynamic 'Access' spikes "
        "higher, and non-elite waitlists rarely clear."
    ),
    "aeroplan": (
        "2026_TRAP (Partner blocks): Zero LH/LX/EY First access, EK First requires 35K+ status, "
        "and China/HKG/LH routes face intermittent blocks/phantom space."
    ),
    "cathay-asia-miles": (
        "2026_TRAP (Devaluations): Three 2025-Jan 2027 hikes (+7.5-20%) and Companion Ticket "
        "removal; irregular batch dumps limit multi-seat Business."
    ),
    "ba-avios": (
        "2026_TRAP (Surcharges/APD): Guaranteed 4 Club World seats at 00:00 UTC T-355, but heavy "
        "BA surcharges + rising UK APD increase cash co-pays."
    ),
    "finnair-avios": (
        "2026_TRAP (2-seat cap): Strict 2 Business award seat cap (shared with upgrades) plus "
        "late-2026 Avios account-audit lock risks."
    ),
    "turkish-miles-and-smiles": (
        "2026_TRAP (3yr hard expiry & IT): Miles expire strictly in 3 calendar years; watch "
        "checkout errors and 65k->135k+ Promo cliff."
    ),
    "ana-mileage-club": (
        "2026_TRAP (2-degree kinship): Redemptions limited to 2-degree kinship; T-355 09:00 JST "
        "sells out in seconds while Amex transfers take 1-3 days."
    ),
}

_STAR_ALLIANCE_BOOKERS: frozenset[str] = frozenset(
    {
        "aeroplan",
        "united-mileageplus",
        "krisflyer",
        "turkish-miles-and-smiles",
        "ana-mileage-club",
    }
)


def _norm_id(raw: str | None) -> str:
    return (raw or "").strip().lower()


def check_deprecated_or_blocked_path(
    *,
    source_program_id: str | None = None,
    booking_program_id: str | None = None,
    operating_carrier: str | None = None,
    cabin: str | None = None,
    funding_path: Sequence[str] = (),
    travelers: int = 1,
    program_account_age_days: int | None = None,
) -> PathTrapCheckResult:
    """Detect dead 2025-2026 bank transfers, status-locked First, and operational hype traps."""
    src = _norm_id(source_program_id)
    tgt = _norm_id(booking_program_id)
    carrier = (operating_carrier or "").strip().upper()
    cab = _norm_id(cabin)
    path_nodes = [_norm_id(p) for p in funding_path if _norm_id(p)]
    edges: list[tuple[str, str]] = list(zip(path_nodes, path_nodes[1:], strict=False))
    if src and tgt:
        edges.append((src, tgt))

    # 1. Terminated 2025-2026 US bank transfer paths.
    for u, v in edges:
        if u == "chase-ur" and v == "emirates-skywards":
            return PathTrapCheckResult(
                blocked=True,
                block_reason=(
                    "DEAD_ROUTE (Oct 16, 2025): Chase Ultimate Rewards -> Emirates Skywards "
                    "transfers permanently ended Oct 16, 2025."
                ),
            )
        if u in {"amex-mr-us", "amex-mr"} and v == "etihad-guest":
            return PathTrapCheckResult(
                blocked=True,
                block_reason=(
                    "DEAD_ROUTE (June 30, 2026): US Amex Membership Rewards -> Etihad Guest "
                    "transfers permanently ended June 30, 2026."
                ),
            )
        if v == "miles-and-more" and u in {
            "chase-ur",
            "amex-mr-us",
            "citi-typ",
            "capital-one-miles",
            "bilt-rewards",
        }:
            return PathTrapCheckResult(
                blocked=True,
                block_reason=(
                    f"DEAD_ROUTE: {u} has no direct transfer partnership to Lufthansa Miles & More."
                ),
            )

    # 2. Star Alliance Lufthansa/SWISS First Class cutoff (June 1, 2026).
    if cab == "first" and carrier in {"LH", "LX"} and tgt in _STAR_ALLIANCE_BOOKERS:
        return PathTrapCheckResult(
            blocked=True,
            block_reason=(
                "DEAD_ROUTE (June 1, 2026): Star Alliance partner awards on Lufthansa First "
                "(and SWISS First) ended June 1, 2026; book via Miles & More Senator/HON only."
            ),
        )

    # 3. Non-elite Emirates First Class status gate (2025-2026).
    if cab == "first" and (tgt == "emirates-skywards" or carrier == "EK"):
        return PathTrapCheckResult(
            blocked=True,
            block_reason=(
                "STATUS_LOCKED (2025-2026): Emirates First Class awards are status-locked across "
                "Skywards Silver+ (May 2025), Qantas Silver+ age >=9, and Aeroplan 35K+."
            ),
        )

    warnings: list[str] = []
    if tgt in _TRAP_BY_PROGRAM:
        warnings.append(_TRAP_BY_PROGRAM[tgt])

    if (
        tgt == "jal-mileage-bank"
        and program_account_age_days is not None
        and program_account_age_days < 60
    ):
        warnings.append(
            f"JAL_ACCOUNT_LOCK: Account age {program_account_age_days}d < 60-day JMB threshold "
            "(reduced to <=7d when seeded via Bilt/Capital One)."
        )

    profile = AWARD_REALITY_PROFILES.get(tgt)
    if (
        profile is not None
        and travelers >= 3
        and cab == "business"
        and not profile.family_of_4_business_feasible
    ):
        warnings.append(
            f"FAMILY_SEAT_SCARCITY: {tgt} typically releases "
            f"{profile.typical_saver_seats_business} and is not feasible for a family of 4 in "
            "Business (prefer flying-blue [4-8+ seats + 25% child discount] or ba-avios "
            "[4 guaranteed Club World seats at T-355])."
        )

    return PathTrapCheckResult(blocked=False, warnings=warnings)


__all__ = [
    "AWARD_REALITY_PROFILES",
    "AwardRealityProfile",
    "DifficultyRating",
    "PathTrapCheckResult",
    "check_deprecated_or_blocked_path",
]
