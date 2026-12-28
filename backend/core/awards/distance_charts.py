"""Built-in great-circle distance table and UNVERIFIED reference partner award charts."""

from __future__ import annotations

import math
from datetime import date

from core.awards.contracts import (
    AirportCoord,
    BuyPointsOffer,
    CabinClass,
    DistanceAwardBand,
    PartnerAwardChart,
    ProgramOperationalRules,
)
from core.models import Provenance

_REF_DATE = date(2026, 11, 28)
_EARTH_MEAN_RADIUS_MILES = 3958.7613


def _unverified_prov(source_url: str, notes: str) -> Provenance:
    return Provenance(
        source_url=source_url,
        source_type="manual_curation",
        last_verified=_REF_DATE,
        verified_by="UNVERIFIED",
        needs_verification=True,
        confidence=0.5,
        notes=notes,
    )


REFERENCE_AIRPORTS: dict[str, AirportCoord] = {
    "LAX": AirportCoord(
        iata="LAX",
        name="Los Angeles International",
        country="US",
        region="US_WEST",
        lat_micro_deg=33_941_600,
        lon_micro_deg=-118_408_500,
    ),
    "JFK": AirportCoord(
        iata="JFK",
        name="John F. Kennedy International",
        country="US",
        region="US_EAST",
        lat_micro_deg=40_641_300,
        lon_micro_deg=-73_778_100,
    ),
    "BOS": AirportCoord(
        iata="BOS",
        name="Boston Logan International",
        country="US",
        region="US_EAST",
        lat_micro_deg=42_365_600,
        lon_micro_deg=-71_009_600,
    ),
    "IAD": AirportCoord(
        iata="IAD",
        name="Washington Dulles International",
        country="US",
        region="US_EAST",
        lat_micro_deg=38_953_100,
        lon_micro_deg=-77_456_500,
    ),
    "EWR": AirportCoord(
        iata="EWR",
        name="Newark Liberty International",
        country="US",
        region="US_EAST",
        lat_micro_deg=40_689_500,
        lon_micro_deg=-74_174_500,
    ),
    "SFO": AirportCoord(
        iata="SFO",
        name="San Francisco International",
        country="US",
        region="US_WEST",
        lat_micro_deg=37_621_300,
        lon_micro_deg=-122_379_000,
    ),
    "ORD": AirportCoord(
        iata="ORD",
        name="Chicago O'Hare International",
        country="US",
        region="US_CENTRAL",
        lat_micro_deg=41_974_200,
        lon_micro_deg=-87_907_300,
    ),
    "ATL": AirportCoord(
        iata="ATL",
        name="Hartsfield-Jackson Atlanta",
        country="US",
        region="US_EAST",
        lat_micro_deg=33_640_700,
        lon_micro_deg=-84_427_700,
    ),
    "MIA": AirportCoord(
        iata="MIA",
        name="Miami International",
        country="US",
        region="US_EAST",
        lat_micro_deg=25_795_900,
        lon_micro_deg=-80_287_000,
    ),
    "MCO": AirportCoord(
        iata="MCO",
        name="Orlando International",
        country="US",
        region="US_EAST",
        lat_micro_deg=28_431_200,
        lon_micro_deg=-81_308_100,
    ),
    "DFW": AirportCoord(
        iata="DFW",
        name="Dallas/Fort Worth International",
        country="US",
        region="US_CENTRAL",
        lat_micro_deg=32_899_800,
        lon_micro_deg=-97_040_300,
    ),
    "LHR": AirportCoord(
        iata="LHR",
        name="London Heathrow",
        country="GB",
        region="EUROPE",
        lat_micro_deg=51_470_000,
        lon_micro_deg=-454_300,
    ),
    "MAN": AirportCoord(
        iata="MAN",
        name="Manchester Airport",
        country="GB",
        region="EUROPE",
        lat_micro_deg=53_353_700,
        lon_micro_deg=-2_274_900,
    ),
    "CDG": AirportCoord(
        iata="CDG",
        name="Paris Charles de Gaulle",
        country="FR",
        region="EUROPE",
        lat_micro_deg=49_009_700,
        lon_micro_deg=2_547_900,
    ),
    "AMS": AirportCoord(
        iata="AMS",
        name="Amsterdam Schiphol",
        country="NL",
        region="EUROPE",
        lat_micro_deg=52_310_500,
        lon_micro_deg=4_768_300,
    ),
    "FRA": AirportCoord(
        iata="FRA",
        name="Frankfurt Airport",
        country="DE",
        region="EUROPE",
        lat_micro_deg=50_037_900,
        lon_micro_deg=8_562_200,
    ),
    "HEL": AirportCoord(
        iata="HEL",
        name="Helsinki-Vantaa",
        country="FI",
        region="EUROPE",
        lat_micro_deg=60_317_200,
        lon_micro_deg=24_963_300,
    ),
    "DEL": AirportCoord(
        iata="DEL",
        name="Indira Gandhi International",
        country="IN",
        region="INDIA",
        lat_micro_deg=28_556_200,
        lon_micro_deg=77_100_000,
    ),
    "BOM": AirportCoord(
        iata="BOM",
        name="Chhatrapati Shivaji Maharaj International",
        country="IN",
        region="INDIA",
        lat_micro_deg=19_089_600,
        lon_micro_deg=72_865_600,
    ),
    "BLR": AirportCoord(
        iata="BLR",
        name="Kempegowda International",
        country="IN",
        region="INDIA",
        lat_micro_deg=13_198_600,
        lon_micro_deg=77_706_600,
    ),
    "HAN": AirportCoord(
        iata="HAN",
        name="Noi Bai International",
        country="VN",
        region="SE_ASIA",
        lat_micro_deg=21_221_200,
        lon_micro_deg=105_807_200,
    ),
    "SGN": AirportCoord(
        iata="SGN",
        name="Tan Son Nhat International",
        country="VN",
        region="SE_ASIA",
        lat_micro_deg=10_818_800,
        lon_micro_deg=106_651_900,
    ),
    "SIN": AirportCoord(
        iata="SIN",
        name="Singapore Changi",
        country="SG",
        region="SE_ASIA",
        lat_micro_deg=1_364_400,
        lon_micro_deg=103_991_500,
    ),
    "DOH": AirportCoord(
        iata="DOH",
        name="Hamad International",
        country="QA",
        region="MIDDLE_EAST",
        lat_micro_deg=25_273_100,
        lon_micro_deg=51_608_100,
    ),
    "DXB": AirportCoord(
        iata="DXB",
        name="Dubai International",
        country="AE",
        region="MIDDLE_EAST",
        lat_micro_deg=25_253_200,
        lon_micro_deg=55_365_700,
    ),
    "AUH": AirportCoord(
        iata="AUH",
        name="Zayed International",
        country="AE",
        region="MIDDLE_EAST",
        lat_micro_deg=24_433_000,
        lon_micro_deg=54_651_100,
    ),
    "NRT": AirportCoord(
        iata="NRT",
        name="Narita International",
        country="JP",
        region="EAST_ASIA",
        lat_micro_deg=35_772_000,
        lon_micro_deg=140_392_900,
    ),
    "HND": AirportCoord(
        iata="HND",
        name="Tokyo Haneda",
        country="JP",
        region="EAST_ASIA",
        lat_micro_deg=35_549_400,
        lon_micro_deg=139_779_800,
    ),
    "ICN": AirportCoord(
        iata="ICN",
        name="Incheon International",
        country="KR",
        region="EAST_ASIA",
        lat_micro_deg=37_460_200,
        lon_micro_deg=126_440_700,
    ),
    "HKG": AirportCoord(
        iata="HKG",
        name="Hong Kong International",
        country="HK",
        region="EAST_ASIA",
        lat_micro_deg=22_308_000,
        lon_micro_deg=113_918_500,
    ),
    "SYD": AirportCoord(
        iata="SYD",
        name="Sydney Kingsford Smith",
        country="AU",
        region="OCEANIA",
        lat_micro_deg=-33_939_900,
        lon_micro_deg=151_175_300,
    ),
}


def great_circle_distance_miles(origin_iata: str, dest_iata: str) -> int:
    """Compute great-circle distance in integer statute miles using Haversine formula."""
    orig_code = origin_iata.strip().upper()
    dest_code = dest_iata.strip().upper()
    if orig_code not in REFERENCE_AIRPORTS:
        raise ValueError(f"Unknown airport IATA code: {origin_iata!r}")
    if dest_code not in REFERENCE_AIRPORTS:
        raise ValueError(f"Unknown airport IATA code: {dest_iata!r}")
    if orig_code == dest_code:
        return 0

    orig = REFERENCE_AIRPORTS[orig_code]
    dest = REFERENCE_AIRPORTS[dest_code]

    lat1 = math.radians(orig.lat_micro_deg / 1_000_000)
    lon1 = math.radians(orig.lon_micro_deg / 1_000_000)
    lat2 = math.radians(dest.lat_micro_deg / 1_000_000)
    lon2 = math.radians(dest.lon_micro_deg / 1_000_000)

    dlat = lat2 - lat1
    dlon = lon2 - lon1
    hav = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    miles = 2.0 * _EARTH_MEAN_RADIUS_MILES * math.asin(math.sqrt(min(1.0, hav)))
    return int(round(miles))


REFERENCE_PARTNER_CHARTS: dict[str, PartnerAwardChart] = {
    "jal-mileage-bank": PartnerAwardChart(
        program_id="jal-mileage-bank",
        program_name="JAL Mileage Bank (Partner Distance Chart)",
        pricing_model="distance_band",
        operating_carriers=["AF", "KL", "JL", "QR", "BA", "AA"],
        bands=[
            DistanceAwardBand(min_miles=0, max_miles=1_000, cabin="economy", miles_one_way=12_000),
            DistanceAwardBand(min_miles=0, max_miles=1_000, cabin="business", miles_one_way=24_000),
            DistanceAwardBand(
                min_miles=1_001, max_miles=2_000, cabin="economy", miles_one_way=16_000
            ),
            DistanceAwardBand(
                min_miles=1_001, max_miles=2_000, cabin="business", miles_one_way=36_000
            ),
            DistanceAwardBand(
                min_miles=2_001, max_miles=4_000, cabin="economy", miles_one_way=23_000
            ),
            DistanceAwardBand(
                min_miles=2_001, max_miles=4_000, cabin="business", miles_one_way=50_000
            ),
            DistanceAwardBand(
                min_miles=4_001, max_miles=6_000, cabin="economy", miles_one_way=27_000
            ),
            DistanceAwardBand(
                min_miles=4_001, max_miles=6_000, cabin="premium", miles_one_way=42_000
            ),
            DistanceAwardBand(
                min_miles=4_001, max_miles=6_000, cabin="business", miles_one_way=60_000
            ),
            DistanceAwardBand(
                min_miles=4_001, max_miles=6_000, cabin="first", miles_one_way=110_000
            ),
            DistanceAwardBand(
                min_miles=6_001, max_miles=8_000, cabin="business", miles_one_way=80_000
            ),
            DistanceAwardBand(
                min_miles=8_001, max_miles=12_000, cabin="business", miles_one_way=100_000
            ),
        ],
        typical_yq_minor=5_000,  # ~$50 low YQ on Air France AF bilateral awards
        yq_currency="USD",
        notes=(
            "Bilateral distance-band partner chart covers Air France (AF); low ~$50 YQ vs "
            "Flying Blue ~$300 YQ. Subject to JAL 60-day new account lock."
        ),
        provenance=_unverified_prov(
            "https://www.jal.co.jp/jp/en/jalmile/use/partner_air/p_jmb/jmb_partner.html",
            "Reference JAL partner distance-band chart (4,001-6,000 mi Business=60k); UNVERIFIED.",
        ),
    ),
    "etihad-guest": PartnerAwardChart(
        program_id="etihad-guest",
        program_name="Etihad Guest (Bilateral AF Partner Chart)",
        pricing_model="distance_band",
        operating_carriers=["EY", "AF", "KL"],
        bands=[
            DistanceAwardBand(
                min_miles=2_501, max_miles=4_000, cabin="business", miles_one_way=60_000
            ),
            DistanceAwardBand(
                min_miles=4_001, max_miles=5_000, cabin="business", miles_one_way=80_000
            ),
            DistanceAwardBand(
                min_miles=5_001, max_miles=7_000, cabin="business", miles_one_way=100_000
            ),
        ],
        typical_yq_minor=20_000,
        yq_currency="USD",
        notes=(
            "Non-alliance bilateral Air France (AF) partner; costs 80k-100k+ over 4,000-5,000+ mi "
            "and serves primarily as a non-alliance cross-check before transferring."
        ),
        provenance=_unverified_prov(
            "https://www.etihadguest.com/en/spend-miles/airlines/air-france.html",
            "Reference Etihad Guest AF bilateral pricing; UNVERIFIED.",
        ),
    ),
    "flying-blue": PartnerAwardChart(
        program_id="flying-blue",
        program_name="Air France-KLM Flying Blue",
        pricing_model="dynamic_saver_floor",
        operating_carriers=["AF", "KL", "VN", "DL", "VS"],
        bands=[
            DistanceAwardBand(
                min_miles=1_001, max_miles=2_500, cabin="economy", miles_one_way=12_000
            ),
            DistanceAwardBand(
                min_miles=1_001, max_miles=2_500, cabin="business", miles_one_way=24_000
            ),
            DistanceAwardBand(
                min_miles=2_501, max_miles=4_500, cabin="economy", miles_one_way=20_000
            ),
            DistanceAwardBand(
                min_miles=2_501, max_miles=4_500, cabin="business", miles_one_way=50_000
            ),
            DistanceAwardBand(
                min_miles=4_501, max_miles=7_500, cabin="economy", miles_one_way=25_000
            ),
            DistanceAwardBand(
                min_miles=4_501, max_miles=7_500, cabin="business", miles_one_way=60_000
            ),
        ],
        typical_yq_minor=30_000,  # ~$300 trans-Atlantic Business YQ
        yq_currency="USD",
        notes=(
            "SkyTeam dynamic saver floor (e.g., 24k DEL->HAN VN Business Saver; 60k LAX->CDG AF "
            "Business Saver with ~$300 carrier YQ). Non-saver levels spike dynamically."
        ),
        provenance=_unverified_prov(
            "https://www.flyingblue.com/en/spend/flights",
            "Reference Flying Blue saver floor estimates; UNVERIFIED.",
        ),
    ),
    "virgin-atlantic": PartnerAwardChart(
        program_id="virgin-atlantic",
        program_name="Virgin Atlantic Flying Club",
        pricing_model="dynamic_saver_floor",
        operating_carriers=["VS", "AF", "KL", "DL", "NH"],
        bands=[
            DistanceAwardBand(
                min_miles=2_501, max_miles=3_900, cabin="economy", miles_one_way=6_000
            ),
            DistanceAwardBand(
                min_miles=2_501, max_miles=3_900, cabin="premium", miles_one_way=10_500
            ),
            DistanceAwardBand(
                min_miles=2_501, max_miles=3_900, cabin="business", miles_one_way=29_000
            ),
            DistanceAwardBand(
                min_miles=3_901, max_miles=5_000, cabin="economy", miles_one_way=10_000
            ),
            DistanceAwardBand(
                min_miles=3_901, max_miles=5_000, cabin="premium", miles_one_way=17_500
            ),
            DistanceAwardBand(
                min_miles=3_901, max_miles=5_000, cabin="business", miles_one_way=37_500
            ),
        ],
        typical_yq_minor=12_000,  # ~$120 US->LHR Economy Saver YQ (ex-LHR UK APD is higher ~$260)
        yq_currency="USD",
        notes=(
            "6k US East Coast -> LHR Economy Saver floor (~$120 outbound YQ; LHR return adds "
            "UK APD ~$260+). DEL->LHR Upper Class Saver floor 37.5k (~INR 35,000 YQ)."
        ),
        provenance=_unverified_prov(
            "https://flywith.virginatlantic.com/gb/en/flying-club.html",
            "Reference Virgin Atlantic dynamic saver floor rates; UNVERIFIED.",
        ),
    ),
    "qatar-avios": PartnerAwardChart(
        program_id="qatar-avios",
        program_name="Qatar Airways Privilege Club (Avios)",
        pricing_model="zone_fixed",
        operating_carriers=["QR", "BA", "AY", "AA"],
        bands=[
            DistanceAwardBand(
                min_miles=1_000, max_miles=3_000, cabin="business", miles_one_way=30_000
            ),
            DistanceAwardBand(
                min_miles=3_001, max_miles=5_499, cabin="business", miles_one_way=45_000
            ),
            DistanceAwardBand(
                min_miles=5_500, max_miles=9_500, cabin="economy", miles_one_way=35_000
            ),
            DistanceAwardBand(
                min_miles=5_500, max_miles=9_500, cabin="business", miles_one_way=70_000
            ),
            DistanceAwardBand(
                min_miles=5_500, max_miles=9_500, cabin="first", miles_one_way=105_000
            ),
        ],
        typical_yq_minor=12_500,  # ~$125 Qsuites award taxes/fees
        yq_currency="USD",
        notes=(
            "70k Saver Qsuites USA -> DOH (~$125 fees). Supports instant 1:1 Avios bridge from "
            "Finnair Plus Avios and British Airways Executive Club."
        ),
        provenance=_unverified_prov(
            "https://www.qatarairways.com/en/Privilege-Club.html",
            "Reference Qatar Avios Qsuites pricing; UNVERIFIED.",
        ),
    ),
    "jetblue-trueblue": PartnerAwardChart(
        program_id="jetblue-trueblue",
        program_name="JetBlue TrueBlue (Bilateral QR Partner)",
        pricing_model="distance_band",
        operating_carriers=["B6", "QR", "EY"],
        bands=[
            DistanceAwardBand(
                min_miles=5_500, max_miles=7_500, cabin="business", miles_one_way=74_000
            ),
            DistanceAwardBand(
                min_miles=7_501, max_miles=9_500, cabin="business", miles_one_way=83_000
            ),
        ],
        typical_yq_minor=6_500,  # Low ~$65 partner taxes
        yq_currency="USD",
        notes=(
            "Bilateral non-alliance partnership on Qatar Airways (QR) Qsuites: ~70k-84k "
            "TrueBlue points for USA -> DOH with low cash taxes."
        ),
        provenance=_unverified_prov(
            "https://www.jetblue.com/trueblue/partners/qatar-airways",
            "Reference JetBlue TrueBlue QR Qsuites bilateral rates; UNVERIFIED.",
        ),
    ),
}


DEFAULT_OPERATIONAL_RULES: dict[str, ProgramOperationalRules] = {
    "jal-mileage-bank": ProgramOperationalRules(
        program_id="jal-mileage-bank",
        min_account_age_days=60,
        yq_pass_through_level="low",
        phone_booking_recommended=False,
        typical_transfer_lag_hours_us=24,
        typical_transfer_lag_hours_in=72,
        cancel_fee_minor=3_100,
        cancel_fee_currency="JPY",
        hard_expiry_months=36,
        cross_check_programs=["etihad-guest", "flying-blue", "virgin-atlantic"],
        caveats=[
            "JAL Mileage Bank enforces a 60-day new-account lock before award redemptions.",
            "Points have a 36-month hard expiry regardless of account activity.",
            "Indian bank transfers typically take 24-120h (vs ~24h US transfer partners).",
        ],
        provenance=_unverified_prov(
            "https://www.jal.co.jp/jp/en/jalmile/",
            "JAL Mileage Bank 60-day account lock and expiry rules; UNVERIFIED.",
        ),
    ),
    "etihad-guest": ProgramOperationalRules(
        program_id="etihad-guest",
        min_account_age_days=0,
        yq_pass_through_level="moderate",
        phone_booking_recommended=True,
        typical_transfer_lag_hours_us=24,
        typical_transfer_lag_hours_in=72,
        cancel_fee_minor=2_500,
        cancel_fee_currency="USD",
        hard_expiry_months=18,
        cross_check_programs=["jal-mileage-bank", "flying-blue"],
        caveats=[
            "Strict cancellation/change penalties; cross-check partner space before transferring.",
        ],
        provenance=_unverified_prov(
            "https://www.etihadguest.com/",
            "Etihad Guest operational rules; UNVERIFIED.",
        ),
    ),
    "flying-blue": ProgramOperationalRules(
        program_id="flying-blue",
        min_account_age_days=0,
        yq_pass_through_level="high",
        phone_booking_recommended=False,
        typical_transfer_lag_hours_us=0,
        typical_transfer_lag_hours_in=48,
        cancel_fee_minor=7_500,
        cancel_fee_currency="USD",
        hard_expiry_months=24,
        cross_check_programs=["virgin-atlantic", "jal-mileage-bank"],
        caveats=[
            "Dynamic Saver vs Flexi pricing: confirm exact Saver rate before transferring.",
            "Indian card transfers can lag 24-120h (vs instant US bank transfers).",
            "Retrieve operating carrier PNR (e.g., VN for Vietnam Airlines) for seat selection.",
        ],
        provenance=_unverified_prov(
            "https://www.flyingblue.com/",
            "Flying Blue transfer lag and cancellation rules; UNVERIFIED.",
        ),
    ),
    "virgin-atlantic": ProgramOperationalRules(
        program_id="virgin-atlantic",
        min_account_age_days=0,
        yq_pass_through_level="high",
        phone_booking_recommended=False,
        typical_transfer_lag_hours_us=0,
        typical_transfer_lag_hours_in=48,
        cancel_fee_minor=10_000,
        cancel_fee_currency="USD",
        hard_expiry_months=None,
        cross_check_programs=["flying-blue", "delta-skymiles"],
        caveats=[
            "Dynamic Saver vs Flexi tiers vary sharply by date.",
            "Departures out of UK airports (LHR/MAN) add UK Air Passenger Duty (~$260+ YQ/APD).",
            "Indian bank transfers typically lag 24-120h (vs instant US bank transfers).",
        ],
        provenance=_unverified_prov(
            "https://flywith.virginatlantic.com/gb/en/flying-club.html",
            "Virgin Atlantic operational rules & UK APD asymmetry; UNVERIFIED.",
        ),
    ),
    "qatar-avios": ProgramOperationalRules(
        program_id="qatar-avios",
        min_account_age_days=0,
        yq_pass_through_level="low",
        phone_booking_recommended=False,
        typical_transfer_lag_hours_us=0,
        typical_transfer_lag_hours_in=48,
        cancel_fee_minor=2_500,
        cancel_fee_currency="USD",
        hard_expiry_months=36,
        cross_check_programs=["finnair-avios", "ba-avios", "jetblue-trueblue"],
        caveats=[
            "Supports instant 1:1 Avios bridge between Finnair Plus, BA, and Qatar.",
            "Booking for someone on My List needs an account at least 30 days old; booking for "
            "yourself does not.",
            "Confirm Qsuites equipment on exact flight number (aircraft swaps remain possible).",
        ],
        provenance=_unverified_prov(
            "https://www.qatarairways.com/en/Privilege-Club.html",
            "Qatar Privilege Club operational rules; UNVERIFIED.",
        ),
    ),
    "finnair-avios": ProgramOperationalRules(
        program_id="finnair-avios",
        min_account_age_days=0,
        yq_pass_through_level="low",
        phone_booking_recommended=False,
        typical_transfer_lag_hours_us=0,
        typical_transfer_lag_hours_in=48,
        cancel_fee_minor=5_000,
        cancel_fee_currency="EUR",
        hard_expiry_months=18,
        cross_check_programs=["ba-avios", "qatar-avios"],
        caveats=[
            "Bridges 1:1 to British Airways and Qatar Airways Privilege Club.",
        ],
        provenance=_unverified_prov(
            "https://www.finnair.com/en/finnair-plus",
            "Finnair Plus Avios bridge rules; UNVERIFIED.",
        ),
    ),
    "jetblue-trueblue": ProgramOperationalRules(
        program_id="jetblue-trueblue",
        min_account_age_days=0,
        yq_pass_through_level="none",
        phone_booking_recommended=False,
        typical_transfer_lag_hours_us=0,
        typical_transfer_lag_hours_in=72,
        cancel_fee_minor=0,
        cancel_fee_currency="USD",
        hard_expiry_months=None,
        cross_check_programs=["qatar-avios"],
        caveats=[
            "Bilateral Qatar partner Qsuites rates typically span 70k-84k points by gateway.",
        ],
        provenance=_unverified_prov(
            "https://www.jetblue.com/trueblue/partners/qatar-airways",
            "JetBlue TrueBlue QR operational rules; UNVERIFIED.",
        ),
    ),
}


DEFAULT_BUY_POINTS_OFFERS: tuple[BuyPointsOffer, ...] = (
    BuyPointsOffer(
        program_id="finnair-avios",
        base_price_per_1000_minor=2_400,  # $24.00/1k base; 50% sale = $12.00/1k ($840 for 70k)
        currency="USD",
        bonus_bp=0,
        discount_bp=5_000,  # 50% off sale -> + $125 taxes = $965 total (~$950-$975)
        annual_purchase_cap_points=200_000,
        min_purchase_points=1_000,
        increment_points=1_000,
        bridge_to_program_ids=["ba-avios", "qatar-avios"],
        provenance=_unverified_prov(
            "https://www.finnair.com/en/finnair-plus/buy-and-transfer-avios",
            "Reference Finnair Plus 50% discount Avios promo bridging 1:1 to Qatar; UNVERIFIED.",
        ),
    ),
    BuyPointsOffer(
        program_id="virgin-atlantic",
        base_price_per_1000_minor=2_500,  # $25/1k base
        currency="USD",
        bonus_bp=5_000,  # +50% bonus
        discount_bp=0,
        annual_purchase_cap_points=200_000,
        min_purchase_points=1_000,
        increment_points=1_000,
        bridge_to_program_ids=[],
        provenance=_unverified_prov(
            "https://flywith.virginatlantic.com/gb/en/flying-club/buy-points.html",
            "Reference Virgin Points buy-points promo; UNVERIFIED.",
        ),
    ),
)


def lookup_partner_award_band(
    chart: PartnerAwardChart,
    distance_miles: int,
    cabin: CabinClass,
) -> DistanceAwardBand | None:
    """Return the lowest-miles matching band for ``distance_miles`` and ``cabin``."""
    matches = [
        b
        for b in chart.bands
        if b.cabin == cabin and b.min_miles <= distance_miles <= b.max_miles
    ]
    if not matches:
        return None
    return min(matches, key=lambda b: (b.miles_one_way, b.min_miles))
