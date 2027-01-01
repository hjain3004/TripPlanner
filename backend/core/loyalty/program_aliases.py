"""Canonical loyalty program slug aliases and free instant intra-Avios bridge edges."""

from __future__ import annotations

import re
import unicodedata
from datetime import date

from core.models import Provenance, TransferEdge

_ALIAS_DATE = date(2026, 11, 28)

_UNVERIFIED_PARTNER_PROVENANCE = Provenance(
    source_url="https://www.avios.com/",
    source_type="official_page",
    last_verified=_ALIAS_DATE,
    verified_by="UNVERIFIED",
    needs_verification=True,
    confidence=0.8,
    notes="Free instant 1:1 intra-Avios household bridge; verify account linking before transfer.",
)


def _norm_key(raw: str) -> str:
    decomposed = unicodedata.normalize("NFKD", raw.casefold())
    ascii_chars = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    # Strip trailing parentheses labels ONLY after preserving tokens inside e.g. "Finnair (Avios)".
    cleaned = re.sub(r"[^a-z0-9]+", " ", ascii_chars)
    return re.sub(r"\s+", " ", cleaned).strip()


# Explicit non-partner header/metadata tokens present in aggregator exports.
_IGNORED_LABELS: frozenset[str] = frozenset(
    {
        "",
        "new",
        "total airline transfer partners",
        "total hotel transfer partners",
        "total rail transfer partners",
    }
)

_CANONICAL_ALIASES: dict[str, str] = {
    # --- Seats.aero + Airline Canonical Slugs & SQLite Partner Names ---
    "virginatlantic": "virgin-atlantic",
    "virgin atlantic": "virgin-atlantic",
    "virgin atlantic flying club": "virgin-atlantic",
    "virgin red": "virgin-red",
    "virgin red airlines and hotels": "virgin-red",
    "flyingblue": "flying-blue",
    "flying blue": "flying-blue",
    "air france klm flying blue": "flying-blue",
    "krisflyer": "krisflyer",
    "singapore airlines": "krisflyer",
    "singapore krisflyer": "krisflyer",
    "singapore airlines krisflyer": "krisflyer",
    "aeroplan": "aeroplan",
    "air canada aeroplan": "aeroplan",
    "etihad": "etihad-guest",
    "etihad guest": "etihad-guest",
    "etihad guest miles": "etihad-guest",
    "etihad airways": "etihad-guest",
    "qatar": "qatar-avios",
    "qatar avios": "qatar-avios",
    "qatar privilege club avios": "qatar-avios",
    "qatar airways privilege club": "qatar-avios",
    "qatar airways privilege club avios": "qatar-avios",
    "privilege club": "qatar-avios",
    "ba": "ba-avios",
    "ba avios": "ba-avios",
    "british airways": "ba-avios",
    "british airways avios": "ba-avios",
    "british airways club": "ba-avios",
    "the british airways club": "ba-avios",
    "british airways club avios": "ba-avios",
    "british airways executive club": "ba-avios",
    "finnair": "finnair-avios",
    "finnair avios": "finnair-avios",
    "finnair plus": "finnair-avios",
    "finnair plus avios": "finnair-avios",
    "iberia": "iberia-avios",
    "iberia avios": "iberia-avios",
    "iberia club": "iberia-avios",
    "iberia club avios": "iberia-avios",
    "iberia plus": "iberia-avios",
    "aer lingus": "aer-lingus-avios",
    "aer lingus avios": "aer-lingus-avios",
    "aer lingus aerclub": "aer-lingus-avios",
    "aer lingus aerclub avios": "aer-lingus-avios",
    "aerlingus": "aer-lingus-avios",
    "jal": "jal-mileage-bank",
    "jal mileage bank": "jal-mileage-bank",
    "jal japan airlines mileage bank": "jal-mileage-bank",
    "japan airlines": "jal-mileage-bank",
    "japan airlines mileage bank": "jal-mileage-bank",
    "jetblue": "jetblue-trueblue",
    "jetblue trueblue": "jetblue-trueblue",
    "turkish": "turkish-miles-and-smiles",
    "turkish miles smiles": "turkish-miles-and-smiles",
    "turkish miles and smiles": "turkish-miles-and-smiles",
    "miles smiles": "turkish-miles-and-smiles",
    "turkish airlines": "turkish-miles-and-smiles",
    "turkish airlines miles smiles": "turkish-miles-and-smiles",
    "united": "united-mileageplus",
    "united mileageplus": "united-mileageplus",
    "mileageplus": "united-mileageplus",
    "lifemiles": "avianca-lifemiles",
    "avianca lifemiles": "avianca-lifemiles",
    "cathay": "cathay-asia-miles",
    "cathay asia miles": "cathay-asia-miles",
    "asia miles cathay": "cathay-asia-miles",
    "cathay pacific": "cathay-asia-miles",
    "cathay pacific asia miles": "cathay-asia-miles",
    "cathay pacific cathay": "cathay-asia-miles",
    "emirates": "emirates-skywards",
    "emirates skywards": "emirates-skywards",
    "emirates skywards miles": "emirates-skywards",
    "skywards": "emirates-skywards",
    "skywards miles": "emirates-skywards",
    "maharaja club": "maharaja-club",
    "maharaja club air india": "maharaja-club",
    "air india": "maharaja-club",
    "air india maharaja club": "maharaja-club",
    "lotusmiles": "vietnam-lotusmiles",
    "lotusmiles vietnam airlines": "vietnam-lotusmiles",
    "vietnam airlines lotusmiles": "vietnam-lotusmiles",
    "royal orchid": "thai-royal-orchid",
    "royal orchid plus": "thai-royal-orchid",
    "thai airways royal orchid plus": "thai-royal-orchid",
    "ana": "ana-mileage-club",
    "ana mileage club": "ana-mileage-club",
    "alaska": "alaska-mileage-plan",
    "alaska airlines atmos rewards": "alaska-mileage-plan",
    "alaska atmos rewards": "alaska-mileage-plan",
    "atmos rewards": "alaska-mileage-plan",
    "atmos rewards alaska airlines hawaiian airlines": "alaska-mileage-plan",
    "american": "aa-aadvantage",
    "american aadvantage": "aa-aadvantage",
    "american airlines aadvantage": "aa-aadvantage",
    "aa aadvantage": "aa-aadvantage",
    "aa rewards": "aa-aadvantage",
    "delta": "delta-skymiles",
    "delta skymiles": "delta-skymiles",
    "eva air": "eva-infinity-mileage",
    "eva air infinity mileagelands": "eva-infinity-mileage",
    "qantas": "qantas-ff",
    "qantas frequent flyer": "qantas-ff",
    "virgin australia": "virgin-australia",
    "virgin australia velocity frequent flyer": "virgin-australia",
    "velocity": "virgin-australia",
    "indigo bluchip": "indigo-bluchip",
    "spiceclub": "spiceclub",
    "spicejet": "spiceclub",
    "airasia": "airasia-rewards",
    "air asia": "airasia-rewards",
    "copa": "copa-connectmiles",
    "copa airlines connectmiles": "copa-connectmiles",
    "miles more": "miles-and-more",
    "lufthansa miles more": "miles-and-more",
    "miles and more": "miles-and-more",
    "lufthansa miles and more": "miles-and-more",
    "tap miles go": "tap-miles-go",
    "tap air portugal": "tap-miles-go",
    "southwest airlines": "southwest-rapid-rewards",
    "southwest rapid rewards": "southwest-rapid-rewards",
    "frontier miles": "frontier-miles",
    "aeromexico rewards": "aeromexico-rewards",
    "aeromexico clubpremier": "aeromexico-rewards",
    "sas eurobonus": "sas-eurobonus",
    "scandinavian airlines sas eurobonus": "sas-eurobonus",
    "korean airlines": "korean-skypass",
    "hainan airlines": "hainan-fortune-wings",
    "fortune wings": "hainan-fortune-wings",
    "air china phoenix miles": "air-china-phoenix-miles",
    "china southern airlines sky pearl club": "china-southern-sky-pearl",
    "ita airways volare": "ita-volare",
    "malaysia enrich": "malaysia-enrich",
    "royal brunei royal skies": "royal-brunei-royal-skies",
    "ethiopian airlines": "ethiopian-shebamiles",
    "ethiopian shebamiles": "ethiopian-shebamiles",
    "shebamiles": "ethiopian-shebamiles",
    "saudia alfursan": "saudia-alfursan",
    "asiana": "asiana-club",
    "jet airways intermiles": "intermiles",
    "starlux": "starlux-cosmile",
    "starlux airlines": "starlux-cosmile",
    "starlux cosmile": "starlux-cosmile",
    "cosmile": "starlux-cosmile",
    "china airlines": "china-airlines-dynasty",
    "dynasty flyer": "china-airlines-dynasty",
    "china airlines dynasty flyer": "china-airlines-dynasty",
    "china eastern": "china-eastern-miles",
    "eastern miles": "china-eastern-miles",
    "xiamenair": "xiamen-egret",
    "xiamen airlines": "xiamen-egret",
    "egret club": "xiamen-egret",
    "air new zealand": "air-new-zealand-airpoints",
    "airpoints": "air-new-zealand-airpoints",
    "latam": "latam-pass",
    "latam pass": "latam-pass",
    "azul": "azul-fidelidade",
    "azul fidelidade": "azul-fidelidade",
    "gol": "gol-smiles",
    "gol smiles": "gol-smiles",
    "smiles": "gol-smiles",
    "aerolineas argentinas": "aerolineas-plus",
    "aerolineas plus": "aerolineas-plus",
    "icelandair": "icelandair-saga",
    "saga club": "icelandair-saga",
    "aegean": "aegean-miles-and-bonus",
    "aegean airlines": "aegean-miles-and-bonus",
    "miles bonus": "aegean-miles-and-bonus",
    "miles and bonus": "aegean-miles-and-bonus",
    "vueling": "vueling-club",
    "vueling club": "vueling-club",
    "norwegian reward": "norwegian-reward",
    "air europa": "air-europa-suma",
    "air europa suma": "air-europa-suma",
    "airbaltic": "air-baltic-club",
    "airbaltic club": "air-baltic-club",
    "royal air maroc": "royal-air-maroc-safar",
    "safar flyer": "royal-air-maroc-safar",
    "royal jordanian": "royal-jordanian-royal-club",
    "royal club": "royal-jordanian-royal-club",
    "gulf air": "gulf-air-falconflyer",
    "falconflyer": "gulf-air-falconflyer",
    "oman air": "oman-air-sindbad",
    "sindbad": "oman-air-sindbad",
    "kuwait airways": "kuwait-oasis-club",
    "oasis club": "kuwait-oasis-club",
    "middle east airlines": "mea-cedar-miles",
    "cedar miles": "mea-cedar-miles",
    "air arabia": "air-arabia-airrewards",
    "airrewards": "air-arabia-airrewards",
    "el al": "el-al-matmid",
    "matmid": "el-al-matmid",
    "egyptair": "egyptair-plus",
    "egyptair plus": "egyptair-plus",
    "kenya airways": "kenya-asante-rewards",
    "asante rewards": "kenya-asante-rewards",
    "south african airways": "south-african-voyager",
    "saa voyager": "south-african-voyager",
    "air mauritius": "air-mauritius-kestrelflyer",
    "kestrelflyer": "air-mauritius-kestrelflyer",
    "garuda indonesia": "garuda-miles",
    "garudamiles": "garuda-miles",
    "philippine airlines": "philippine-mabuhay",
    "mabuhay miles": "philippine-mabuhay",
    "bangkok airways": "bangkok-airways-flyerbonus",
    "flyerbonus": "bangkok-airways-flyerbonus",
    "srilankan airlines": "srilankan-flysmiles",
    "flysmiles": "srilankan-flysmiles",
    "spirit airlines": "spirit-free-spirit",
    "free spirit": "spirit-free-spirit",
    "westjet": "westjet-rewards",
    "westjet rewards": "westjet-rewards",
    "air tahiti nui": "air-tahiti-nui-club-tiare",
    "club tiare": "air-tahiti-nui-club-tiare",
    "air astana": "air-astana-nomad-club",
    "nomad club": "air-astana-nomad-club",
    "thai airways": "thai-royal-orchid",
    "vietnam airlines": "vietnam-lotusmiles",
    "malaysia airlines": "malaysia-enrich",
    "air france": "flying-blue",
    "air canada": "aeroplan",
    "china southern": "china-southern-sky-pearl",
    "air china": "air-china-phoenix-miles",
    "lufthansa": "miles-and-more",
    "swiss": "miles-and-more",
    "austrian airlines": "miles-and-more",
    "brussels airlines": "miles-and-more",
    "lot polish airlines": "miles-and-more",
    "korean air": "korean-skypass",
    "royal brunei": "royal-brunei-royal-skies",
    "american airlines": "aa-aadvantage",
    "delta air lines": "delta-skymiles",
    "copa airlines": "copa-connectmiles",
    "ita airways": "ita-volare",
    "saudia": "saudia-alfursan",
    # --- Hotels ---
    "all accor": "accor-all",
    "accor": "accor-all",
    "accor all": "accor-all",
    "accor live limitless": "accor-all",
    "accor live limitless all": "accor-all",
    "all the limitless hotel loyalty programme": "accor-all",
    "marriott": "marriott-bonvoy",
    "marriott bonvoy": "marriott-bonvoy",
    "hilton": "hilton-honors",
    "hilton honors": "hilton-honors",
    "hyatt": "world-of-hyatt",
    "world of hyatt": "world-of-hyatt",
    "ihg": "ihg-one-rewards",
    "ihg rewards": "ihg-one-rewards",
    "ihg one rewards": "ihg-one-rewards",
    "wyndham": "wyndham-rewards",
    "wyndham rewards": "wyndham-rewards",
    "itc club": "club-itc",
    "club itc": "club-itc",
    "choice": "choice-privileges",
    "choice privileges": "choice-privileges",
    "radisson": "radisson-rewards",
    "radisson rewards": "radisson-rewards",
    "shangri la circle": "shangri-la-circle",
    "golden circle": "shangri-la-circle",
    "leaders club": "lhw-leaders-club",
    "leading hotels of the world": "lhw-leaders-club",
    "the leading hotels of the world leaders club": "lhw-leaders-club",
    "i prefer hotel rewards": "iprefer-rewards",
    "preferred hotels resorts i prefer": "iprefer-rewards",
    "jumeirah one": "jumeirah-one",
    "orchid rewards": "orchid-rewards",
    "the postcard sunshine club": "postcard-sunshine-club",
    # --- Rail / Non-Hotel Specialty Partners present in Transfer Tables ---
    "amtrak guest rewards": "amtrak-guest-rewards",
    "shop your way rewards": "shop-your-way",
    # --- Card & Flexible Bank Currencies (US / India / UAE) ---
    "us chase ur": "chase-ur",
    "chase ur": "chase-ur",
    "chase ultimate rewards": "chase-ur",
    "us amex mr": "amex-mr-us",
    "amex mr": "amex-mr-us",
    "amex mr us": "amex-mr-us",
    "amex membership rewards": "amex-mr-us",
    "american express membership rewards us": "amex-mr-us",
    "us capone miles": "capital-one-miles",
    "capital one miles": "capital-one-miles",
    "capital one rewards miles": "capital-one-miles",
    "us citi typ": "citi-typ",
    "citi typ": "citi-typ",
    "citi thankyou rewards": "citi-typ",
    "citi thankyou rewards us": "citi-typ",
    "citi thankyou points": "citi-typ",
    "us bilt rewards": "bilt-rewards",
    "bilt rewards": "bilt-rewards",
    "us wf rewards": "wells-fargo-rewards",
    "wells fargo rewards": "wells-fargo-rewards",
    "us usbank rewards": "us-bank-rewards",
    "us hsbc rewards": "hsbc-rewards-us",
    "us rove miles": "rove-miles",
    "ae fab rewards": "fab-rewards",
    "fab rewards": "fab-rewards",
    "infinia": "hdfc-infinia",
    "hdfc infinia": "hdfc-infinia",
    "diners club black": "hdfc-diners-club-black",
    "hdfc diners club black": "hdfc-diners-club-black",
    "regalia gold": "hdfc-regalia-gold",
    "hdfc regalia gold": "hdfc-regalia-gold",
    "hdfc biz black": "hdfc-biz-black",
    "hdfc biz power": "hdfc-biz-power",
    "hdfc diners privilege": "hdfc-diners-privilege",
    "hdfc regalia": "hdfc-regalia",
    "in axis edge miles": "axis-atlas",
    "axis atlas": "axis-atlas",
    "atlas credit card": "axis-atlas",
    "axis magnus burgundy": "axis-magnus-burgundy",
    "magnus for burgundy": "axis-magnus-burgundy",
    "magnus for burgundy credit card": "axis-magnus-burgundy",
    "axis magnus": "axis-magnus",
    "amex mr in": "amex-mr-in",
    "amex india membership rewards": "amex-mr-in",
    "american express membership rewards india": "amex-mr-in",
}

# Ordered longest-substring token rules used for card-scoped strings like
# "Diners Club Black and Infinia" or "Reserve, Magnus Credit Cards".
_CARD_SCOPE_RULES: tuple[tuple[str, str], ...] = (
    ("diners club black", "hdfc-diners-club-black"),
    ("infinia", "hdfc-infinia"),
    ("regalia gold", "hdfc-regalia-gold"),
    ("biz black", "hdfc-biz-black"),
    ("biz power", "hdfc-biz-power"),
    ("corporate premium", "hdfc-corporate-premium"),
    ("diners privilege", "hdfc-diners-privilege"),
    ("regalia", "hdfc-regalia"),
    ("magnus for burgundy", "axis-magnus-burgundy"),
    ("burgundy pvt", "axis-burgundy-private"),
    ("burgundy private", "axis-burgundy-private"),
    ("magnus", "axis-magnus"),
    ("reserve", "axis-reserve"),
    ("atlas", "axis-atlas"),
    ("olympus", "axis-olympus"),
    ("horizon", "axis-horizon"),
    ("indianoil", "axis-iocl-premium"),
    ("select", "axis-select-edge"),
    ("amex", "amex-mr-in"),
    ("travelone", "hsbc-travelone-in"),
    ("hsbc premier", "hsbc-premier-in"),
    ("visaplatinum", "hsbc-visaplatinum-in"),
    ("emeralde private metal", "icici-emeralde-private"),
    ("times black", "icici-times-black"),
    ("icici emeralde", "icici-emeralde"),
    ("au zenith plus", "au-zenith-plus"),
    ("au zenith", "au-zenith"),
    ("pioneer private", "indusind-pioneer-private"),
    ("celesta", "indusind-celesta"),
    ("crest", "indusind-crest"),
    ("pinnacle", "indusind-pinnacle"),
    ("heritage", "indusind-heritage"),
    ("indulge", "indusind-indulge"),
    ("legend", "indusind-legend"),
    ("tiger", "indusind-tiger"),
    ("kotak solitaire", "kotak-solitaire"),
    ("kotak air plus", "kotak-air-plus"),
    ("kotak air", "kotak-air"),
    ("sbi miles", "sbi-miles"),
    ("sbi aurum", "sbi-aurum"),
    ("air india", "sbi-air-india"),
    ("yes marquee", "yes-marquee"),
    ("yes reserv", "yes-reserv"),
    ("yes private", "yes-private"),
    ("insignia", "rbl-insignia"),
    ("world safari", "rbl-world-safari"),
    ("lumiere", "rbl-lumiere"),
    ("nova", "rbl-nova"),
    ("iglobe", "rbl-iglobe"),
    ("jupiter", "jupiter-jewels"),
    ("sapphire preferred", "chase-ur"),
    ("ink business preferred", "chase-ur"),
    ("capital one", "capital-one-miles"),
    ("fab", "fab-rewards"),
)


def resolve_program_id(raw_name: str) -> str | None:
    """Resolve provider slugs, aggregator names, or currency labels to a canonical program ID."""
    norm = _norm_key(raw_name)
    if norm in _IGNORED_LABELS:
        return None
    direct = _CANONICAL_ALIASES.get(norm)
    if direct is not None:
        return direct
    # Strip trailing parenthetical qualifiers like "Qatar Airways Privilege Club (Avios)"
    # when the full normalized string isn't listed directly.
    stripped = re.sub(r"\s*\([^)]*\)\s*", " ", raw_name)
    norm_stripped = _norm_key(stripped)
    if norm_stripped in _IGNORED_LABELS:
        return None
    return _CANONICAL_ALIASES.get(norm_stripped)


def resolve_observation_source_cards(source_program: str, card_scope: str) -> tuple[str, ...]:
    """Expand card-scoped SQLite observation headers into canonical source currency/card IDs."""
    norm_scope = _norm_key(card_scope)
    norm_source = _norm_key(source_program)
    matched: list[str] = []
    covered_spans: list[tuple[int, int]] = []

    for needle, canonical_id in _CARD_SCOPE_RULES:
        idx = norm_scope.find(needle)
        if idx == -1:
            continue
        end = idx + len(needle)
        # Skip sub-phrase matches completely contained inside an already matched longer card name.
        if any(start <= idx and end <= stop for start, stop in covered_spans):
            continue
        covered_spans.append((idx, end))
        if canonical_id not in matched:
            matched.append(canonical_id)

    if matched:
        return tuple(matched)

    fallback = resolve_program_id(source_program)
    if fallback is not None:
        return (fallback,)
    if "edge reward" in norm_source:
        return ("axis-edge-other",)
    if "hdfc" in norm_source:
        return ("hdfc-reward-points",)
    return ()


_AVIOS_HUB = "ba-avios"
_AVIOS_PROGRAMS: tuple[str, ...] = (
    "finnair-avios",
    "ba-avios",
    "qatar-avios",
    "iberia-avios",
    "aer-lingus-avios",
)


def _build_avios_bridge_edges() -> tuple[TransferEdge, ...]:
    """Link each program to British Airways only; no other pair moves Avios directly."""
    edges: list[TransferEdge] = []
    for from_hub in _AVIOS_PROGRAMS:
        for to_hub in _AVIOS_PROGRAMS:
            if from_hub == to_hub or _AVIOS_HUB not in (from_hub, to_hub):
                continue
            edges.append(
                TransferEdge(
                    id=f"avios-bridge-{from_hub}-to-{to_hub}",
                    from_id=from_hub,
                    to_id=to_hub,
                    ratio_from=1,
                    ratio_to=1,
                    min_transfer=1,
                    increment=1,
                    transfer_time_hours_typical=0,
                    transfer_time_hours_max=0,
                    provenance=_UNVERIFIED_PARTNER_PROVENANCE,
                )
            )
    return tuple(edges)


AVIOS_BRIDGE_EDGES: tuple[TransferEdge, ...] = _build_avios_bridge_edges()
