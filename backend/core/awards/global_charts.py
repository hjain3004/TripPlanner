"""Global reference award charts (16 airlines + 4 hotel programs) and verification URLs."""

from __future__ import annotations

import math
from collections.abc import Mapping
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from core.awards.airport_lookup import load_airport_lookup
from core.awards.contracts import (
    AirportCoord,
    BuyPointsOffer,
    CabinClass,
    DistanceAwardBand,
    PartnerAwardChart,
    ProgramOperationalRules,
)
from core.awards.distance_charts import (
    DEFAULT_BUY_POINTS_OFFERS,
    DEFAULT_OPERATIONAL_RULES,
    REFERENCE_AIRPORTS,
    REFERENCE_PARTNER_CHARTS,
)
from core.models import Provenance

_REF_DATE = date(2026, 11, 28)
_CHARTS_REREAD = date(2026, 12, 30)
_EARTH_MEAN_RADIUS_MILES = 3958.7613


def _unverified_prov(source_url: str, notes: str, read_on: date = _REF_DATE) -> Provenance:
    return Provenance(
        source_url=source_url,
        source_type="manual_curation",
        last_verified=read_on,
        verified_by="UNVERIFIED",
        needs_verification=True,
        confidence=0.55,
        notes=notes,
    )


class HotelAwardReferenceProfile(BaseModel):
    """Unverified reference award tier profile for major global hotel loyalty programs."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    program_id: str = Field(min_length=1)
    program_name: str = Field(min_length=1)
    pricing_model: Literal["fixed_category_chart", "dynamic_points", "revenue_eur_peg"]
    standard_points_floor: int = Field(ge=0)
    standard_points_ceiling: int = Field(ge=0)
    nth_night_free: int | None = Field(default=None, ge=2)
    waives_resort_fees_on_points: bool
    notes: str = ""
    provenance: Provenance


_EXTRA_AIRPORTS: dict[str, AirportCoord] = {
    "MXP": AirportCoord(
        iata="MXP",
        name="Milan Malpensa",
        country="IT",
        region="EUROPE",
        lat_micro_deg=45_630_100,
        lon_micro_deg=8_725_500,
    ),
    "ATH": AirportCoord(
        iata="ATH",
        name="Athens International",
        country="GR",
        region="EUROPE",
        lat_micro_deg=37_936_400,
        lon_micro_deg=23_944_500,
    ),
    "MAD": AirportCoord(
        iata="MAD",
        name="Adolfo Suarez Madrid-Barajas",
        country="ES",
        region="EUROPE",
        lat_micro_deg=40_498_300,
        lon_micro_deg=-3_567_600,
    ),
    "IST": AirportCoord(
        iata="IST",
        name="Istanbul Airport",
        country="TR",
        region="EUROPE",
        lat_micro_deg=41_275_300,
        lon_micro_deg=28_751_900,
    ),
    "YYZ": AirportCoord(
        iata="YYZ",
        name="Toronto Pearson International",
        country="CA",
        region="CANADA",
        lat_micro_deg=43_677_700,
        lon_micro_deg=-79_624_800,
    ),
    "YVR": AirportCoord(
        iata="YVR",
        name="Vancouver International",
        country="CA",
        region="CANADA",
        lat_micro_deg=49_196_700,
        lon_micro_deg=-123_181_500,
    ),
    "BKK": AirportCoord(
        iata="BKK",
        name="Suvarnabhumi Airport",
        country="TH",
        region="SE_ASIA",
        lat_micro_deg=13_690_000,
        lon_micro_deg=100_750_100,
    ),
    "KUL": AirportCoord(
        iata="KUL",
        name="Kuala Lumpur International",
        country="MY",
        region="SE_ASIA",
        lat_micro_deg=2_745_600,
        lon_micro_deg=101_709_900,
    ),
}

# The hand-checked airports. Their codes are the only ones read out of loose text, because in a
# full world list everyday words such as "FOR" and "GET" are airports too.
CURATED_AIRPORTS: dict[str, AirportCoord] = {**REFERENCE_AIRPORTS, **_EXTRA_AIRPORTS}
GLOBAL_AIRPORTS: dict[str, AirportCoord] = {**load_airport_lookup(), **CURATED_AIRPORTS}


def global_great_circle_distance_miles(origin_iata: str, dest_iata: str) -> int:
    """Compute great-circle distance in integer statute miles across all ``GLOBAL_AIRPORTS``."""
    orig_code = origin_iata.strip().upper()
    dest_code = dest_iata.strip().upper()
    if orig_code not in GLOBAL_AIRPORTS:
        raise ValueError(f"Unknown airport IATA code: {origin_iata!r}")
    if dest_code not in GLOBAL_AIRPORTS:
        raise ValueError(f"Unknown airport IATA code: {dest_iata!r}")
    if orig_code == dest_code:
        return 0

    orig = GLOBAL_AIRPORTS[orig_code]
    dest = GLOBAL_AIRPORTS[dest_code]
    lat1 = math.radians(orig.lat_micro_deg / 1_000_000)
    lon1 = math.radians(orig.lon_micro_deg / 1_000_000)
    lat2 = math.radians(dest.lat_micro_deg / 1_000_000)
    lon2 = math.radians(dest.lon_micro_deg / 1_000_000)
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    hav = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    miles = 2.0 * _EARTH_MEAN_RADIUS_MILES * math.asin(math.sqrt(min(1.0, hav)))
    return int(round(miles))


REGION_GATEWAYS: dict[str, tuple[str, ...]] = {
    "USA": ("JFK", "BOS", "IAD", "EWR", "LAX", "SFO", "ORD"),
    "US": ("JFK", "BOS", "IAD", "EWR", "LAX", "SFO", "ORD"),
    "CANADA": ("YYZ", "YVR"),
    "US_EAST": ("JFK", "BOS", "IAD", "EWR"),
    "US_WEST": ("LAX", "SFO"),
    "INDIA": ("DEL", "BOM", "BLR"),
    "EUROPE": ("LHR", "CDG", "AMS", "FRA", "HEL"),
    "EU": ("LHR", "CDG", "AMS", "FRA", "HEL"),
    "UK": ("LHR", "MAN"),
    "MIDDLE_EAST": ("DOH", "DXB", "AUH"),
    "JAPAN": ("NRT", "HND"),
    "SOUTHEAST_ASIA": ("SIN", "BKK", "KUL", "HAN", "SGN"),
    "SE_ASIA": ("SIN", "BKK", "KUL", "HAN", "SGN"),
}


def expand_location_gateways(
    token: str,
    region_gateways: Mapping[str, tuple[str, ...]] = REGION_GATEWAYS,
) -> tuple[str, ...]:
    """Expand a region name (e.g. 'USA', 'EUROPE') or 3-letter IATA code into hub IATAs."""
    norm = token.strip().upper().replace(" ", "_")
    if norm in region_gateways:
        return region_gateways[norm]
    if norm in GLOBAL_AIRPORTS:
        return (norm,)
    raise ValueError(f"Unknown airport IATA or region: {token!r}")


_ADDITIONAL_PARTNER_CHARTS: dict[str, PartnerAwardChart] = {
    "aeroplan": PartnerAwardChart(
        program_id="aeroplan",
        program_name="Air Canada Aeroplan",
        pricing_model="distance_band",
        operating_carriers=["AC", "SQ", "LH", "NH", "AI", "UA", "EK", "EY"],
        bands=[
            DistanceAwardBand(min_miles=0, max_miles=2_500, cabin="economy", miles_one_way=12_500),
            DistanceAwardBand(min_miles=0, max_miles=2_500, cabin="business", miles_one_way=30_000),
            DistanceAwardBand(
                min_miles=2_501, max_miles=4_000, cabin="economy", miles_one_way=32_500
            ),
            DistanceAwardBand(
                min_miles=2_501, max_miles=4_000, cabin="business", miles_one_way=60_000
            ),
            DistanceAwardBand(
                min_miles=4_001, max_miles=6_000, cabin="economy", miles_one_way=42_500
            ),
            DistanceAwardBand(
                min_miles=4_001, max_miles=6_000, cabin="business", miles_one_way=75_000
            ),
            DistanceAwardBand(
                min_miles=4_001, max_miles=6_000, cabin="first", miles_one_way=100_000
            ),
            DistanceAwardBand(
                min_miles=6_001, max_miles=8_000, cabin="economy", miles_one_way=60_000
            ),
            DistanceAwardBand(
                min_miles=6_001, max_miles=8_000, cabin="business", miles_one_way=90_000
            ),
            DistanceAwardBand(
                min_miles=8_001, max_miles=12_000, cabin="business", miles_one_way=110_000
            ),
        ],
        typical_yq_minor=6_500,  # Partner booking fee + gov taxes; zero carrier YQ
        yq_currency="USD",
        notes=(
            "Star Alliance & Emirates/Etihad bilateral partner chart; zero carrier surcharges; "
            "optional 5,000-point one-way stopover add-on."
        ),
        provenance=_unverified_prov(
            "https://www.aircanada.com/content/dam/aircanada/loyalty-content/documents/"
            "flight-rewards-chart-june2026-en.pdf",
            "Aeroplan partner prices: North America to Atlantic above 2,500 miles; UNVERIFIED.",
            _CHARTS_REREAD,
        ),
    ),
    "krisflyer": PartnerAwardChart(
        program_id="krisflyer",
        program_name="Singapore Airlines KrisFlyer (Saver)",
        pricing_model="zone_fixed",
        operating_carriers=["SQ", "LH", "AI", "NH", "UA"],
        bands=[
            DistanceAwardBand(
                min_miles=2_000, max_miles=3_000, cabin="economy", miles_one_way=19_000
            ),
            DistanceAwardBand(
                min_miles=2_000, max_miles=3_000, cabin="business", miles_one_way=45_000
            ),
            DistanceAwardBand(
                min_miles=2_000, max_miles=3_000, cabin="first", miles_one_way=61_500
            ),
            DistanceAwardBand(
                min_miles=3_001, max_miles=4_000, cabin="business", miles_one_way=54_500
            ),
            DistanceAwardBand(
                min_miles=4_001, max_miles=7_500, cabin="economy", miles_one_way=44_000
            ),
            DistanceAwardBand(
                min_miles=4_001, max_miles=7_500, cabin="business", miles_one_way=108_500
            ),
            DistanceAwardBand(
                min_miles=4_001, max_miles=7_500, cabin="first", miles_one_way=148_000
            ),
            DistanceAwardBand(
                min_miles=7_501, max_miles=9_000, cabin="business", miles_one_way=112_500
            ),
            DistanceAwardBand(
                min_miles=9_001, max_miles=10_500, cabin="business", miles_one_way=117_000
            ),
            DistanceAwardBand(
                min_miles=7_501, max_miles=9_000, cabin="first", miles_one_way=154_000
            ),
            DistanceAwardBand(
                min_miles=9_001, max_miles=10_500, cabin="first", miles_one_way=156_000
            ),
        ],
        typical_yq_minor=7_500,
        yq_currency="USD",
        notes=(
            "SQ Saver chart from 1 November 2025 (45k DEL/BOM->SIN Business; 108.5k SIN->LHR; "
            "112.5k SIN->SFO; 117k SIN->JFK). "
            "36-month hard mileage expiry."
        ),
        provenance=_unverified_prov(
            "https://www.singaporeair.com/content/dam/sia/web-assets/pdfs/ppsclub-krisflyer/"
            "krisflyer/progupdates/awardcharts/"
            "Singapore_Airlines_One-Way_AdvantageSaver_Award_Chart_261002.pdf",
            "Reference KrisFlyer Saver award chart; UNVERIFIED.",
            _CHARTS_REREAD,
        ),
    ),
    "ba-avios": PartnerAwardChart(
        program_id="ba-avios",
        program_name="British Airways Executive Club (Avios)",
        pricing_model="distance_band",
        operating_carriers=["BA", "QR", "AY", "IB", "EI", "JL", "CX", "AA"],
        bands=[
            DistanceAwardBand(min_miles=0, max_miles=650, cabin="economy", miles_one_way=4_750),
            DistanceAwardBand(min_miles=651, max_miles=1_150, cabin="economy", miles_one_way=9_250),
            DistanceAwardBand(
                min_miles=1_151, max_miles=3_000, cabin="economy", miles_one_way=13_000
            ),
            DistanceAwardBand(
                min_miles=1_151, max_miles=3_000, cabin="business", miles_one_way=38_750
            ),
            DistanceAwardBand(
                min_miles=3_001, max_miles=4_500, cabin="economy", miles_one_way=30_000
            ),
            DistanceAwardBand(
                min_miles=3_001, max_miles=4_500, cabin="business", miles_one_way=80_000
            ),
            DistanceAwardBand(
                min_miles=4_501, max_miles=6_500, cabin="economy", miles_one_way=35_000
            ),
            DistanceAwardBand(
                min_miles=4_501, max_miles=6_500, cabin="business", miles_one_way=92_750
            ),
        ],
        typical_yq_minor=35_000,
        yq_currency="USD",
        notes=(
            "Distance-based Avios chart with high BA long-haul carrier YQ; bridges 1:1 with "
            "Finnair Plus and Qatar Privilege Club for lower YQ or partner rates."
        ),
        provenance=_unverified_prov(
            "https://www.britishairways.com/content/executive-club/avios/spending-avios",
            "Reference BA Avios off-peak/standard reward bands; UNVERIFIED.",
        ),
    ),
    "finnair-avios": PartnerAwardChart(
        program_id="finnair-avios",
        program_name="Finnair Plus (Avios)",
        pricing_model="zone_fixed",
        operating_carriers=["AY", "BA", "QR", "AA", "JL"],
        bands=[
            DistanceAwardBand(min_miles=0, max_miles=1_500, cabin="economy", miles_one_way=11_500),
            DistanceAwardBand(
                min_miles=3_001, max_miles=6_500, cabin="economy", miles_one_way=30_000
            ),
            DistanceAwardBand(
                min_miles=3_001, max_miles=6_500, cabin="premium", miles_one_way=43_500
            ),
            DistanceAwardBand(
                min_miles=3_001, max_miles=6_500, cabin="business", miles_one_way=62_500
            ),
        ],
        typical_yq_minor=14_000,
        yq_currency="USD",
        notes=(
            "62.5k Avios long-haul AY Business (US/India <-> HEL) plus 1:1 Avios bridge to BA & QR."
        ),
        provenance=_unverified_prov(
            "https://www.finnair.com/en/finnair-plus/use-avios/finnair-award-flights",
            "Reference Finnair Plus Avios chart; UNVERIFIED.",
        ),
    ),
    "ana-mileage-club": PartnerAwardChart(
        program_id="ana-mileage-club",
        program_name="ANA Mileage Club",
        pricing_model="zone_fixed",
        operating_carriers=["NH", "UA", "LH", "SQ", "AC", "AI"],
        bands=[
            DistanceAwardBand(
                min_miles=3_000, max_miles=5_000, cabin="economy", miles_one_way=27_500
            ),
            DistanceAwardBand(
                min_miles=3_000, max_miles=5_000, cabin="business", miles_one_way=50_000
            ),
            DistanceAwardBand(
                min_miles=5_001, max_miles=7_500, cabin="economy", miles_one_way=30_000
            ),
            DistanceAwardBand(
                min_miles=5_001, max_miles=7_500, cabin="business", miles_one_way=55_000
            ),
            DistanceAwardBand(
                min_miles=5_001, max_miles=7_500, cabin="first", miles_one_way=85_000
            ),
        ],
        typical_yq_minor=28_000,
        yq_currency="USD",
        notes=(
            "Half-round-trip equivalent shown. ANA replaced mandatory round trips with one-way "
            "awards on June 24, 2025; confirm the current partner-booking rules. Notable fuel "
            "surcharges pass through on NH/LH metal."
        ),
        provenance=_unverified_prov(
            "https://www.ana.co.jp/en/us/amc/international-flight-awards/",
            "Reference ANA regular-season award chart (half-RT equivalent); UNVERIFIED.",
        ),
    ),
    "aa-aadvantage": PartnerAwardChart(
        program_id="aa-aadvantage",
        program_name="American Airlines AAdvantage",
        pricing_model="zone_fixed",
        operating_carriers=["AA", "JL", "QR", "CX", "EY", "AY"],
        bands=[
            DistanceAwardBand(min_miles=0, max_miles=2_500, cabin="economy", miles_one_way=12_500),
            DistanceAwardBand(
                min_miles=2_501, max_miles=4_500, cabin="economy", miles_one_way=22_500
            ),
            DistanceAwardBand(
                min_miles=2_501, max_miles=4_500, cabin="business", miles_one_way=57_500
            ),
            DistanceAwardBand(
                min_miles=4_501, max_miles=6_800, cabin="economy", miles_one_way=35_000
            ),
            DistanceAwardBand(
                min_miles=4_501, max_miles=6_800, cabin="business", miles_one_way=60_000
            ),
            DistanceAwardBand(
                min_miles=4_501, max_miles=6_800, cabin="first", miles_one_way=80_000
            ),
            DistanceAwardBand(
                min_miles=6_801, max_miles=10_000, cabin="business", miles_one_way=70_000
            ),
        ],
        typical_yq_minor=5_500,
        yq_currency="USD",
        notes=(
            "Partner sweet spots with ~$55 low taxes: 60k US<->Japan on JAL Business (80k First), "
            "70k US<->DOH on QR Qsuites, 57.5k US<->Europe. Limited bank transfer partners (Bilt)."
        ),
        provenance=_unverified_prov(
            "https://www.aa.com/i18n/aadvantage-program/miles/redeem/award-travel/oneworld-and-partner-airline-awards.jsp",
            "Reference AAdvantage partner chart; UNVERIFIED.",
        ),
    ),
    "alaska-mileage-plan": PartnerAwardChart(
        program_id="alaska-mileage-plan",
        program_name="Alaska Airlines Atmos / Mileage Plan",
        pricing_model="distance_band",
        operating_carriers=["AS", "JL", "CX", "JX", "DE", "QR", "AY", "SQ"],
        bands=[
            DistanceAwardBand(min_miles=0, max_miles=1_500, cabin="economy", miles_one_way=7_500),
            DistanceAwardBand(
                min_miles=1_501, max_miles=3_500, cabin="economy", miles_one_way=15_000
            ),
            DistanceAwardBand(
                min_miles=1_501, max_miles=3_500, cabin="business", miles_one_way=45_000
            ),
            DistanceAwardBand(
                min_miles=3_501, max_miles=5_000, cabin="economy", miles_one_way=27_500
            ),
            DistanceAwardBand(
                min_miles=3_501, max_miles=5_000, cabin="business", miles_one_way=55_000
            ),
            DistanceAwardBand(
                min_miles=5_001, max_miles=7_000, cabin="economy", miles_one_way=35_000
            ),
            DistanceAwardBand(
                min_miles=5_001, max_miles=7_000, cabin="business", miles_one_way=75_000
            ),
            DistanceAwardBand(
                min_miles=7_001, max_miles=10_000, cabin="economy", miles_one_way=42_500
            ),
            DistanceAwardBand(
                min_miles=7_001, max_miles=10_000, cabin="business", miles_one_way=85_000
            ),
        ],
        typical_yq_minor=6_000,
        yq_currency="USD",
        notes=(
            "Distance-band partner chart across oneworld plus Starlux/Condor/Singapore Airlines; "
            "complimentary one-way stopover on partner itineraries."
        ),
        provenance=_unverified_prov(
            "https://www.alaskaair.com/content/mileage-plan/use-miles/award-charts",
            "Reference Alaska global distance award bands; UNVERIFIED.",
        ),
    ),
    "turkish-miles-and-smiles": PartnerAwardChart(
        program_id="turkish-miles-and-smiles",
        program_name="Turkish Airlines Miles&Smiles",
        pricing_model="zone_fixed",
        operating_carriers=["TK", "UA", "LH", "SQ", "AI", "NH"],
        bands=[
            DistanceAwardBand(min_miles=0, max_miles=2_600, cabin="economy", miles_one_way=10_000),
            DistanceAwardBand(
                min_miles=2_601, max_miles=6_000, cabin="economy", miles_one_way=40_000
            ),
            DistanceAwardBand(
                min_miles=2_601, max_miles=6_000, cabin="business", miles_one_way=65_000
            ),
            DistanceAwardBand(
                min_miles=6_001, max_miles=9_500, cabin="business", miles_one_way=85_000
            ),
        ],
        typical_yq_minor=18_000,
        yq_currency="USD",
        notes=(
            "Star Alliance sweet spots (10k US domestic UA; 65k US<->Europe TK Business). "
            "36-month hard expiry; partner awards sometimes require ticket-office email/phone."
        ),
        provenance=_unverified_prov(
            "https://www.turkishairlines.com/en-int/miles-and-smiles/awards/",
            "Reference Miles&Smiles award table; UNVERIFIED.",
        ),
    ),
    "united-mileageplus": PartnerAwardChart(
        program_id="united-mileageplus",
        program_name="United MileagePlus",
        pricing_model="dynamic_saver_floor",
        operating_carriers=["UA", "LH", "SQ", "NH", "AC", "AI", "TK"],
        bands=[
            DistanceAwardBand(min_miles=0, max_miles=2_500, cabin="economy", miles_one_way=15_000),
            DistanceAwardBand(
                min_miles=2_501, max_miles=5_000, cabin="economy", miles_one_way=40_000
            ),
            DistanceAwardBand(
                min_miles=2_501, max_miles=5_000, cabin="business", miles_one_way=80_000
            ),
            DistanceAwardBand(
                min_miles=5_001, max_miles=8_500, cabin="economy", miles_one_way=45_000
            ),
            DistanceAwardBand(
                min_miles=5_001, max_miles=8_500, cabin="business", miles_one_way=88_000
            ),
        ],
        typical_yq_minor=5_500,
        yq_currency="USD",
        notes="Zero carrier YQ on Star Alliance partners; dynamic saver floor rates.",
        provenance=_unverified_prov(
            "https://www.united.com/en/us/fly/mileageplus/awards.html",
            "Reference United MileagePlus saver floors; UNVERIFIED.",
        ),
    ),
    "emirates-skywards": PartnerAwardChart(
        program_id="emirates-skywards",
        program_name="Emirates Skywards",
        pricing_model="distance_band",
        operating_carriers=["EK"],
        bands=[
            DistanceAwardBand(
                min_miles=1_000, max_miles=2_500, cabin="economy", miles_one_way=17_500
            ),
            DistanceAwardBand(
                min_miles=1_000, max_miles=2_500, cabin="business", miles_one_way=36_000
            ),
            DistanceAwardBand(
                min_miles=2_501, max_miles=3_499, cabin="economy", miles_one_way=30_000
            ),
            DistanceAwardBand(
                min_miles=2_501, max_miles=3_499, cabin="business", miles_one_way=62_500
            ),
            DistanceAwardBand(
                min_miles=3_500, max_miles=5_500, cabin="economy", miles_one_way=38_750
            ),
            DistanceAwardBand(
                min_miles=3_500, max_miles=5_500, cabin="business", miles_one_way=87_000
            ),
            DistanceAwardBand(
                min_miles=3_500, max_miles=5_500, cabin="first", miles_one_way=102_000
            ),
            DistanceAwardBand(
                min_miles=5_501, max_miles=9_000, cabin="business", miles_one_way=138_000
            ),
            DistanceAwardBand(
                min_miles=5_501, max_miles=9_000, cabin="first", miles_one_way=186_000
            ),
        ],
        typical_yq_minor=45_000,  # Heavy Emirates carrier fuel surcharges ($450+)
        yq_currency="USD",
        notes=(
            "High YQ warning ($450-$850+ cash co-pay on EK metal); fifth-freedom JFK->MXP and "
            "EWR->ATH Business/First upgrades remain standout options."
        ),
        provenance=_unverified_prov(
            "https://www.emirates.com/english/skywards/miles-calculator/",
            "Reference Emirates Skywards mileage & YQ bands; UNVERIFIED.",
        ),
    ),
    "miles-and-more": PartnerAwardChart(
        program_id="miles-and-more",
        program_name="Lufthansa / SWISS Miles & More",
        pricing_model="dynamic_saver_floor",
        operating_carriers=["LH", "LX", "OS", "SN", "EN", "UA", "AC", "SQ", "NH"],
        bands=[
            DistanceAwardBand(min_miles=0, max_miles=2_500, cabin="economy", miles_one_way=17_500),
            DistanceAwardBand(min_miles=0, max_miles=2_500, cabin="business", miles_one_way=25_000),
            DistanceAwardBand(
                min_miles=2_501, max_miles=6_000, cabin="economy", miles_one_way=30_000
            ),
            DistanceAwardBand(
                min_miles=2_501, max_miles=6_000, cabin="business", miles_one_way=56_000
            ),
            DistanceAwardBand(
                min_miles=2_501, max_miles=6_000, cabin="first", miles_one_way=91_000
            ),
            DistanceAwardBand(
                min_miles=6_001, max_miles=9_500, cabin="business", miles_one_way=71_000
            ),
            DistanceAwardBand(
                min_miles=6_001, max_miles=9_500, cabin="first", miles_one_way=111_000
            ),
        ],
        typical_yq_minor=40_000,
        yq_currency="USD",
        notes=(
            "Reference Miles & More partner/own-metal floor levels (dynamic own-metal pricing "
            "since June 2025; high carrier surcharges; verify live checkout totals)."
        ),
        provenance=_unverified_prov(
            "https://www.miles-and-more.com/",
            "Reference Miles & More mileage & YQ levels; UNVERIFIED.",
        ),
    ),
}

# Separate 70k USA->DOH (5,500-7,000 mi) from 85k USA->India (7,001-9,500 mi) on Qatar Avios.
_QATAR_REFINED = PartnerAwardChart(
    program_id="qatar-avios",
    program_name="Qatar Airways Privilege Club (Avios)",
    pricing_model="zone_fixed",
    operating_carriers=["QR", "BA", "AY", "AA"],
    bands=[
        DistanceAwardBand(min_miles=1_000, max_miles=3_000, cabin="business", miles_one_way=30_000),
        DistanceAwardBand(min_miles=3_001, max_miles=5_499, cabin="business", miles_one_way=45_000),
        DistanceAwardBand(min_miles=5_500, max_miles=7_000, cabin="economy", miles_one_way=35_000),
        DistanceAwardBand(min_miles=5_500, max_miles=7_000, cabin="business", miles_one_way=70_000),
        DistanceAwardBand(min_miles=7_001, max_miles=9_500, cabin="economy", miles_one_way=42_500),
        DistanceAwardBand(min_miles=7_001, max_miles=9_500, cabin="business", miles_one_way=85_000),
        DistanceAwardBand(min_miles=5_500, max_miles=9_500, cabin="first", miles_one_way=105_000),
    ],
    typical_yq_minor=12_500,
    yq_currency="USD",
    notes=(
        "70k Saver Qsuites USA -> DOH / 85k USA -> India (~$125 fees). Supports 1:1 Avios bridge "
        "from Finnair Plus Avios and British Airways Executive Club."
    ),
    provenance=_unverified_prov(
        "https://www.qatarairways.com/en/Privilege-Club.html",
        "Reference Qatar Avios Qsuites pricing; UNVERIFIED.",
    ),
)

GLOBAL_PARTNER_CHARTS: dict[str, PartnerAwardChart] = {
    **REFERENCE_PARTNER_CHARTS,
    **_ADDITIONAL_PARTNER_CHARTS,
    "qatar-avios": _QATAR_REFINED,
}

HOTEL_AWARD_REFERENCE_CHARTS: dict[str, HotelAwardReferenceProfile] = {
    "world-of-hyatt": HotelAwardReferenceProfile(
        program_id="world-of-hyatt",
        program_name="World of Hyatt",
        pricing_model="fixed_category_chart",
        standard_points_floor=5_000,
        standard_points_ceiling=45_000,
        nth_night_free=None,
        waives_resort_fees_on_points=True,
        notes="Category 1-8 chart (3.5k-45k/night); waives resort fees on 100% points stays.",
        provenance=_unverified_prov(
            "https://world.hyatt.com/", "Hyatt category chart; UNVERIFIED."
        ),
    ),
    "marriott-bonvoy": HotelAwardReferenceProfile(
        program_id="marriott-bonvoy",
        program_name="Marriott Bonvoy",
        pricing_model="dynamic_points",
        standard_points_floor=10_000,
        standard_points_ceiling=120_000,
        nth_night_free=5,
        waives_resort_fees_on_points=False,
        notes="5th night free on points stays; still charges mandatory destination/resort fees.",
        provenance=_unverified_prov(
            "https://www.marriott.com/loyalty.mi", "Marriott Bonvoy terms; UNVERIFIED."
        ),
    ),
    "hilton-honors": HotelAwardReferenceProfile(
        program_id="hilton-honors",
        program_name="Hilton Honors",
        pricing_model="dynamic_points",
        standard_points_floor=20_000,
        standard_points_ceiling=150_000,
        nth_night_free=5,
        waives_resort_fees_on_points=True,
        notes="5th night free for Silver+ elites; waives resort fees on 100% reward stays.",
        provenance=_unverified_prov(
            "https://www.hilton.com/en/hilton-honors/", "Hilton Honors terms; UNVERIFIED."
        ),
    ),
    "accor-all": HotelAwardReferenceProfile(
        program_id="accor-all",
        program_name="ALL - Accor Live Limitless",
        pricing_model="revenue_eur_peg",
        standard_points_floor=2_000,
        standard_points_ceiling=200_000,
        nth_night_free=None,
        waives_resort_fees_on_points=False,
        notes="Fixed revenue peg: 2,000 ALL points = EUR 40 off eligible hotel bill.",
        provenance=_unverified_prov("https://all.accor.com/", "Accor ALL EUR peg; UNVERIFIED."),
    ),
}

GLOBAL_OPERATIONAL_RULES: dict[str, ProgramOperationalRules] = {
    **DEFAULT_OPERATIONAL_RULES,
    "aeroplan": ProgramOperationalRules(
        program_id="aeroplan",
        yq_pass_through_level="none",
        typical_transfer_lag_hours_us=0,
        typical_transfer_lag_hours_in=24,
        cancel_fee_minor=11_000,
        cancel_fee_currency="USD",
        cross_check_programs=["united-mileageplus", "turkish-miles-and-smiles", "krisflyer"],
        caveats=["Aeroplan charges ~$39 CAD partner booking fee; zero carrier YQ."],
        provenance=_unverified_prov(
            "https://www.aircanada.com/aeroplan", "Aeroplan operational rules; UNVERIFIED."
        ),
    ),
    "krisflyer": ProgramOperationalRules(
        program_id="krisflyer",
        yq_pass_through_level="low",
        typical_transfer_lag_hours_us=24,
        typical_transfer_lag_hours_in=48,
        cancel_fee_minor=7_500,
        cancel_fee_currency="USD",
        hard_expiry_months=36,
        cross_check_programs=["aeroplan", "united-mileageplus"],
        caveats=[
            "36-month hard expiry from credit date even with ongoing account activity.",
            "Indian card transfers typically settle in 24-72h.",
        ],
        provenance=_unverified_prov(
            "https://www.singaporeair.com/krisflyer", "KrisFlyer rules; UNVERIFIED."
        ),
    ),
    "ba-avios": ProgramOperationalRules(
        program_id="ba-avios",
        yq_pass_through_level="high",
        typical_transfer_lag_hours_us=0,
        typical_transfer_lag_hours_in=48,
        cancel_fee_minor=5_500,
        cancel_fee_currency="USD",
        cross_check_programs=["finnair-avios", "qatar-avios"],
        caveats=[
            "Departing UK airports (LHR/MAN) triggers UK Air Passenger Duty (APD) + heavy YQ.",
        ],
        provenance=_unverified_prov(
            "https://www.britishairways.com/", "BA Avios operational rules; UNVERIFIED."
        ),
    ),
    "ana-mileage-club": ProgramOperationalRules(
        program_id="ana-mileage-club",
        yq_pass_through_level="high",
        typical_transfer_lag_hours_us=48,
        typical_transfer_lag_hours_in=96,
        cancel_fee_minor=3_000,
        cancel_fee_currency="JPY",
        hard_expiry_months=36,
        cross_check_programs=["virgin-atlantic", "aeroplan"],
        caveats=[
            "One-way awards replaced mandatory round trips on June 24, 2025; confirm the current "
            "partner-booking rules.",
            "Expect 48-72h bank transfer lag and high carrier fuel surcharges on NH/LH.",
        ],
        provenance=_unverified_prov("https://www.ana.co.jp/", "ANA AMC rules; UNVERIFIED."),
    ),
    "aa-aadvantage": ProgramOperationalRules(
        program_id="aa-aadvantage",
        yq_pass_through_level="none",
        typical_transfer_lag_hours_us=0,
        typical_transfer_lag_hours_in=72,
        cancel_fee_minor=0,
        cancel_fee_currency="USD",
        cross_check_programs=["alaska-mileage-plan", "qatar-avios"],
        caveats=["Free award cancellation; very limited bank transfer partners (primarily Bilt)."],
        provenance=_unverified_prov("https://www.aa.com/", "AAdvantage rules; UNVERIFIED."),
    ),
    "alaska-mileage-plan": ProgramOperationalRules(
        program_id="alaska-mileage-plan",
        yq_pass_through_level="low",
        typical_transfer_lag_hours_us=0,
        typical_transfer_lag_hours_in=72,
        cancel_fee_minor=1_250,
        cancel_fee_currency="USD",
        cross_check_programs=["aa-aadvantage", "ba-avios"],
        caveats=["Partner booking fee ($12.50 one-way) is non-refundable on cancellation."],
        provenance=_unverified_prov(
            "https://www.alaskaair.com/", "Alaska Atmos/Mileage Plan rules; UNVERIFIED."
        ),
    ),
    "turkish-miles-and-smiles": ProgramOperationalRules(
        program_id="turkish-miles-and-smiles",
        yq_pass_through_level="moderate",
        typical_transfer_lag_hours_us=24,
        typical_transfer_lag_hours_in=48,
        cancel_fee_minor=7_000,
        cancel_fee_currency="USD",
        hard_expiry_months=36,
        cross_check_programs=["aeroplan", "united-mileageplus"],
        caveats=["36-month hard mileage expiry; Star Alliance awards may require phone ticketing."],
        provenance=_unverified_prov(
            "https://www.turkishairlines.com/", "Turkish M&S rules; UNVERIFIED."
        ),
    ),
    "united-mileageplus": ProgramOperationalRules(
        program_id="united-mileageplus",
        yq_pass_through_level="none",
        typical_transfer_lag_hours_us=0,
        typical_transfer_lag_hours_in=48,
        cancel_fee_minor=0,
        cancel_fee_currency="USD",
        cross_check_programs=["aeroplan", "krisflyer"],
        caveats=["Dynamic saver pricing; zero carrier YQ."],
        provenance=_unverified_prov("https://www.united.com/", "United MP rules; UNVERIFIED."),
    ),
    "emirates-skywards": ProgramOperationalRules(
        program_id="emirates-skywards",
        yq_pass_through_level="high",
        typical_transfer_lag_hours_us=0,
        typical_transfer_lag_hours_in=48,
        cancel_fee_minor=7_500,
        cancel_fee_currency="USD",
        hard_expiry_months=36,
        cross_check_programs=["aeroplan", "qantas-ff"],
        caveats=["Very high carrier-imposed fuel surcharges ($450-$850+); 36-month hard expiry."],
        provenance=_unverified_prov(
            "https://www.emirates.com/", "Emirates Skywards rules; UNVERIFIED."
        ),
    ),
}

GLOBAL_BUY_POINTS_OFFERS: tuple[BuyPointsOffer, ...] = DEFAULT_BUY_POINTS_OFFERS

_VERIFICATION_URL_BUILDERS: dict[str, str] = {
    "virgin-atlantic": "https://www.virginatlantic.com/flight-search/search",
    "flying-blue": "https://www.airfrance.com/search/offers",
    "jal-mileage-bank": "https://www.jal.co.jp/jp/en/inter/award/",
    "qatar-avios": "https://www.qatarairways.com/en/Privilege-Club/redeem-avios.html",
    "aeroplan": "https://www.aircanada.com/en-us/book-flights",
    "krisflyer": "https://www.singaporeair.com/en_UK/plan-and-book/your-booking/",
    "jetblue-trueblue": "https://www.jetblue.com/booking/flights",
    "ba-avios": "https://www.britishairways.com/travel/redeem/execclub/_gf/en_us",
    "finnair-avios": "https://www.finnair.com/en/booking",
    "aa-aadvantage": "https://www.aa.com/booking/find-flights",
    "alaska-mileage-plan": "https://www.alaskaair.com/booking/flights",
    "turkish-miles-and-smiles": "https://www.turkishairlines.com/en-int/flights/booking/",
    "united-mileageplus": "https://www.united.com/en/us/fsr/choose-flights",
    "ana-mileage-club": "https://www.ana.co.jp/en/us/amc/international-flight-awards/",
    "emirates-skywards": "https://www.emirates.com/english/book/",
    "etihad-guest": "https://www.etihad.com/en/book",
    "miles-and-more": "https://www.miles-and-more.com/row/en/spend/flights/flight-awards.html",
}


def build_award_verification_url(
    program_id: str,
    origin: str,
    destination: str,
    travel_date: date,
    cabin: CabinClass,
) -> str:
    """Build a deterministic HTTPS seat-verification deep link for a target award program."""
    orig = origin.strip().upper()
    dest = destination.strip().upper()
    if (
        len(orig) != 3
        or len(dest) != 3
        or not (orig.isascii() and orig.isalpha() and dest.isascii() and dest.isalpha())
    ):
        raise ValueError(
            f"origin and destination must be 3-letter IATA codes: {origin}/{destination}"
        )
    base = _VERIFICATION_URL_BUILDERS.get(program_id, "https://www.google.com/travel/flights")
    query = f"from={orig}&to={dest}&depart={travel_date.isoformat()}&cabin={cabin}&award=true"
    return f"{base}?{query}"
