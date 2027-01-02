"""The real places of any town or island on earth, fetched the first time somebody asks.

OpenStreetMap (ODbL) says what is there and where; Wikidata (CC0) says how well known each
sight is, by the number of Wikipedia languages that describe it. Both are free and need no key.
The result is saved as a catalog like the prepared ones, so planning, search and editing read it
the same way, and nobody waits for the same place twice.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
import unicodedata
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from gateway.catalog.activate import (
    ActivationRefused,
    CatalogArtifact,
    PinnedSource,
    activate,
    active_catalog_path,
    max_active_catalogs,
    max_active_catalogs_bytes,
)
from gateway.catalog.quality import SUPPORTED_CATEGORIES, QualityReport
from gateway.catalog.regions import Region
from gateway.catalog.sanitize import sanitize_text
from gateway.catalog.world import distance_km, fold
from gateway.places.contracts import CompactClaim, ExternalId, Place
from gateway.travel.mcp_readonly import live_search_owner
from storage.ledger import connect as ledger_connect

logger = logging.getLogger(__name__)

OFF = "TRIPWISE_LIVE_PLACES_KILL_SWITCH"
LEDGER_SCHEMA = "live_places_calls"
DAILY_FETCH_LIMIT = 40
DAILY_FETCH_LIMIT_ENV = "TRIPWISE_LIVE_PLACES_FETCHES_PER_DAY"
PER_PERSON_FETCH_LIMIT = 5
PER_PERSON_FETCH_LIMIT_ENV = "TRIPWISE_LIVE_PLACES_FETCHES_PER_PERSON_PER_DAY"
ANONYMOUS_OWNER = "anonymous"
ANONYMOUS_DAILY_FETCH_LIMIT = 0
ANONYMOUS_DAILY_FETCH_LIMIT_ENV = "TRIPWISE_LIVE_PLACES_ANON_FETCHES_PER_DAY"
_DAY_S = 24 * 60 * 60
_ledger_lock = threading.Lock()
_MAP_HOSTS = ("https://overpass-api.de/api/interpreter",
              "https://overpass.kumi.systems/api/interpreter")  # fmt: skip
_FAME_URL = "https://query.wikidata.org/sparql"
_HEADERS = {"User-Agent": "trip-planner-dev/0.1"}
_MAX_BYTES = 25_000_000
_ENOUGH_SIGHTS = 8
_ENOUGH_FOOD = 10
_FOOD = ("restaurant", "cafe", "food_court")
_WIDER_M = 30_000

_SIGHT = "attraction"
# An OpenStreetMap tag to one of the planner's categories, the first match wins.
_CATEGORY: tuple[tuple[str, dict[str, str]], ...] = (
    ("amenity", {"restaurant": "restaurant", "cafe": "cafe", "food_court": "food_court"}),
    ("tourism", {"museum": "museum", "gallery": "museum", "attraction": _SIGHT,
                 "viewpoint": _SIGHT, "zoo": _SIGHT, "theme_park": _SIGHT, "aquarium": _SIGHT}),
    ("leisure", {"park": "park", "garden": "park", "nature_reserve": "park"}),
    ("historic", {kind: _SIGHT for kind in (
        "monument", "castle", "ruins", "archaeological_site", "fort", "memorial", "temple",
        "mosque", "church", "building", "city_gate", "palace", "house", "tower", "shrine",
        "monastery", "citywalls", "ship", "bridge", "manor", "yes")}),
    ("amenity", {"place_of_worship": _SIGHT, "marketplace": _SIGHT, "theatre": _SIGHT}),
    ("natural", {"beach": _SIGHT, "peak": _SIGHT, "volcano": _SIGHT, "waterfall": _SIGHT,
                 "glacier": _SIGHT, "cave_entrance": _SIGHT}),
    ("waterway", {"waterfall": _SIGHT}),
    ("man_made", {"tower": _SIGHT, "lighthouse": _SIGHT}),
    ("place", {"square": _SIGHT}),
)  # fmt: skip
# Wikidata kinds that are not somewhere to visit: a person buried there, a district, an event.
_NOT_A_PLACE = ("Q5", "Q4167410", "Q15284", "Q123705", "Q3957", "Q532", "Q1190554")


class PlacesUnavailable(RuntimeError):
    """The map service did not answer. The place itself may be fine, so it is worth retrying."""


def live_places_enabled() -> bool:
    return os.environ.get(OFF, "").strip().lower() not in {"1", "true", "yes", "on"}


def daily_fetch_limit() -> int:
    raw = os.environ.get(DAILY_FETCH_LIMIT_ENV, "").strip()
    return int(raw) if raw.isascii() and raw.isdigit() else DAILY_FETCH_LIMIT


def per_person_fetch_limit() -> int:
    raw = os.environ.get(PER_PERSON_FETCH_LIMIT_ENV, "").strip()
    return int(raw) if raw.isascii() and raw.isdigit() else PER_PERSON_FETCH_LIMIT


def anonymous_fetch_limit() -> int:
    raw = os.environ.get(ANONYMOUS_DAILY_FETCH_LIMIT_ENV, "").strip()
    return int(raw) if raw.isascii() and raw.isdigit() else ANONYMOUS_DAILY_FETCH_LIMIT


def _owner_hash(owner: str) -> str:
    return hashlib.sha256(owner.encode()).hexdigest()


def reserve_place_fetch(
    catalog_id: str,
    folder: Path,
    *,
    now: float | None = None,
    db_path: Path | None = None,
) -> bool:
    """Count one on-demand Overpass + Wikidata fetch before sending it.

    Returns False and records nothing when the site-wide or per-user 24-hour quota is reached.
    """
    site_limit = daily_fetch_limit()
    if site_limit <= 0:
        return False
    owner = live_search_owner.get()
    if owner is None:
        bucket_limit = anonymous_fetch_limit()
        if bucket_limit <= 0:
            return False
        bucket_hash: str | None = _owner_hash(ANONYMOUS_OWNER)
    else:
        bucket_limit = per_person_fetch_limit()
        bucket_hash = _owner_hash(owner) if bucket_limit > 0 else None
    ts = time.time() if now is None else now
    path = db_path or (folder / "live_places_budget.sqlite")
    path.parent.mkdir(parents=True, exist_ok=True)
    with _ledger_lock:
        conn = ledger_connect(str(path), schema=LEDGER_SCHEMA, timeout=30)
        try:
            with conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS live_places_fetches (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        catalog_id TEXT NOT NULL,
                        sent_at REAL NOT NULL
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS live_places_owner_fetches (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        owner_hash TEXT NOT NULL,
                        sent_at REAL NOT NULL
                    )
                    """
                )
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                cutoff = ts - _DAY_S
                conn.execute("DELETE FROM live_places_fetches WHERE sent_at <= ?", (cutoff,))
                today = conn.execute("SELECT COUNT(*) FROM live_places_fetches").fetchone()
                if today is not None and int(today[0]) >= site_limit:
                    return False
                if bucket_hash is not None:
                    conn.execute(
                        "DELETE FROM live_places_owner_fetches WHERE sent_at <= ?", (cutoff,)
                    )
                    mine = conn.execute(
                        "SELECT COUNT(*) FROM live_places_owner_fetches WHERE owner_hash = ?",
                        (bucket_hash,),
                    ).fetchone()
                    if mine is not None and int(mine[0]) >= bucket_limit:
                        return False
                conn.execute(
                    "INSERT INTO live_places_fetches (catalog_id, sent_at) VALUES (?, ?)",
                    (catalog_id, ts),
                )
                if bucket_hash is not None:
                    conn.execute(
                        "INSERT INTO live_places_owner_fetches (owner_hash, sent_at) "
                        "VALUES (?, ?)",
                        (bucket_hash, ts),
                    )
                return True
        finally:
            conn.close()


def places_root() -> Path:
    """Where fetched places are kept between restarts."""
    folder = os.environ.get("TRIPWISE_DATA_DIR", "").strip()
    return (Path(folder) if folder else Path.home() / ".tripwise") / "places"


def http_client() -> httpx.Client:
    return httpx.Client(headers=_HEADERS, timeout=45, follow_redirects=False)


def _json(response: httpx.Response) -> Any:
    response.raise_for_status()
    if len(response.content) > _MAX_BYTES:
        raise PlacesUnavailable("the map service sent too much")
    return response.json()


def _map_query(region: Region, radius: int) -> str:
    here = f"{region.centroid_lat},{region.centroid_lon}"
    around, close = f"(around:{radius},{here})", f"(around:{min(radius, 3_500)},{here})"
    known = f"nwr{around}[wikidata][name]"
    other = f"nwr{around}[!wikidata][name]"
    return f"""[out:json][timeout:40];
({known}[tourism~"^(attraction|museum|gallery|viewpoint|zoo|theme_park|aquarium)$"];
{known}[historic];
{known}[amenity~"^(place_of_worship|marketplace|theatre)$"];
{known}[leisure~"^(park|garden|nature_reserve)$"];
{known}[natural~"^(beach|peak|volcano|waterfall|glacier|cave_entrance)$"];
{known}[waterway=waterfall];
{known}[man_made~"^(tower|lighthouse)$"];
{known}[place=square];
)->.known; .known out tags center 4000;
node{around}[place~"^(suburb|quarter|neighbourhood|village|town)$"][name]->.parts; .parts out 800;
nwr{close}[name][amenity~"^(restaurant|cafe|food_court)$"]->.food; .food out tags center 1500;
({other}[tourism~"^(attraction|museum|gallery|viewpoint|zoo|aquarium)$"];
{other}[historic~"^(monument|castle|ruins|archaeological_site|fort)$"];
{other}[natural~"^(beach|waterfall)$"];
nwr{close}[!wikidata][name][leisure~"^(park|garden)$"];
nwr{close}[!wikidata][name][amenity~"^(marketplace|place_of_worship)$"];
)->.other; .other out tags center 1500;"""


def _from_map(client: httpx.Client, query: str) -> list[dict[str, Any]]:
    problem: Exception | None = None
    for host in _MAP_HOSTS:
        try:
            reply = _json(client.post(host, data={"data": query}))
        except (httpx.HTTPError, ValueError) as exc:
            problem = exc
            continue
        # A query that ran out of time still answers 200, with a remark and part of the places.
        if reply.get("elements") or "remark" not in reply:
            return list(reply.get("elements", []))
        problem = PlacesUnavailable("the map service ran out of time")
    raise PlacesUnavailable("the map service did not answer") from problem


def _ask(client: httpx.Client, query: str) -> list[dict[str, Any]]:
    headers = {"Accept": "application/sparql-results+json"}
    reply = client.post(_FAME_URL, data={"query": query}, headers=headers)
    return list(_json(reply)["results"]["bindings"])


def _fame(client: httpx.Client, ids: list[str]) -> dict[str, tuple[int, str, str]]:
    """Wikidata id to (Wikipedia languages, English name, English description)."""
    found: dict[str, tuple[int, str, str]] = {}
    not_places = ",".join(f"wd:{kind}" for kind in _NOT_A_PLACE)
    for start in range(0, len(ids), 800):
        values = " ".join(f"wd:{item}" for item in ids[start : start + 800])
        query = (
            f"SELECT ?i ?n ?l ?d WHERE {{ VALUES ?i {{ {values} }} ?i wikibase:sitelinks ?n ."
            " OPTIONAL { ?i rdfs:label ?l FILTER(LANG(?l)='en') }"
            " OPTIONAL { ?i schema:description ?d FILTER(LANG(?d)='en') }"
            f" FILTER NOT EXISTS {{ ?i wdt:P31 ?kind FILTER(?kind IN ({not_places})) }} }}"
        )
        for row in _ask(client, query):
            found[row["i"]["value"].rsplit("/", 1)[1]] = (
                int(row["n"]["value"]),
                row.get("l", {}).get("value", ""),
                row.get("d", {}).get("value", ""),
            )
    return found


def _category(tags: dict[str, str]) -> str | None:
    if any(key.split(":")[0] in ("disused", "abandoned", "demolished", "razed") for key in tags):
        return None
    for key, kinds in _CATEGORY:
        if tags.get(key) in kinds:
            return kinds[tags[key]]
    return None


def _position(row: dict[str, Any]) -> tuple[float, float] | None:
    at = row.get("center", row)
    lat, lon = at.get("lat"), at.get("lon")
    return (float(lat), float(lon)) if lat is not None and lon is not None else None


def _wikidata(tags: dict[str, str]) -> str | None:
    first = tags.get("wikidata", "").split(";")[0].strip()
    return first if first[:1] == "Q" and first[1:].isdigit() else None


def _readable(tags: dict[str, str], english: str) -> str:
    name = tags.get("name:en") or english or tags.get("int_name") or tags["name"]
    return sanitize_text(name)[:120]


def _legible(
    rows: list[dict[str, Any]], fame: dict[str, tuple[int, str, str]]
) -> list[dict[str, Any]]:
    """Leave out names a visitor cannot read, where a place has enough of the same kind without."""

    def readable(row: dict[str, Any]) -> bool:
        tags = row["tags"]
        _, english, _ = fame.get(_wikidata(tags) or "", (0, "", ""))
        name = _readable(tags, english)
        return any("LATIN" in unicodedata.name(letter, "") for letter in name if letter.isalpha())

    kinds: dict[str | None, list[dict[str, Any]]] = {}
    for row in rows:
        kinds.setdefault(
            _category(row.get("tags", {})) if row.get("tags", {}).get("name") else None, []
        ).append(row)
    kept: list[dict[str, Any]] = []
    for kind, found in kinds.items():
        easy = found if kind is None else [row for row in found if readable(row)]
        kept += easy if len(easy) >= _ENOUGH_FOOD else found
    return kept


def build_artifact(
    region: Region,
    rows: list[dict[str, Any]],
    fame: dict[str, tuple[int, str, str]],
    *,
    now: datetime,
) -> CatalogArtifact:
    """The map's rows as a catalog. Nothing is added that neither source says."""
    parts = [
        (sanitize_text(tags.get("name:en") or tags["name"]), *at)
        for row in rows
        if (tags := row.get("tags", {})).get("place")
        in ("suburb", "quarter", "neighbourhood", "village", "town")
        and tags.get("name")
        and (at := _position(row))
    ]
    places: list[Place] = []
    claims: list[CompactClaim] = []
    seen: dict[str, list[tuple[float, float]]] = {}
    same_sight: set[str] = set()
    count = dict.fromkeys(SUPPORTED_CATEGORIES, 0)
    no_hours = 0

    def importance(row: dict[str, Any]) -> tuple[int, int, str]:
        tags = row.get("tags", {})
        known = fame.get(_wikidata(tags) or "")
        detail = sum(key in tags for key in ("website", "opening_hours", "phone", "cuisine"))
        return (-(known[0] if known else 0), -detail, f"{row['type']}/{row['id']}")

    for row in sorted(rows, key=importance):
        tags = row.get("tags", {})
        category, at = _category(tags), _position(row)
        if category is None or at is None or not tags.get("name"):
            continue
        linked = _wikidata(tags)
        known = fame.get(linked or "")
        if linked and fame and known is None:
            continue  # the link leads to a person, a district or an event, not a place to see
        name = _readable(tags, known[1] if known else "")
        key = fold(name)
        if linked in same_sight:
            continue
        # The same sight is often on the map twice, as a point and as an outline.
        if not key or any(distance_km(*at, *other) < 1 for other in seen.get(key, [])):
            continue
        seen.setdefault(key, []).append(at)
        if linked:
            same_sight.add(linked)
        place_id = f"osm:{row['type']}/{row['id']}"
        detail = -importance(row)[1]
        nearest = min(parts, key=lambda part: distance_km(*at, part[1], part[2]), default=None)
        area = region.city_name
        if nearest and distance_km(*at, nearest[1], nearest[2]) < 3:
            area = nearest[0]
        ids = [ExternalId(namespace="osm", value=f"{row['type']}/{row['id']}")]
        if linked:
            ids.append(ExternalId(namespace="wikidata", value=linked))
        cuisine = [fold(kind) for kind in tags.get("cuisine", "").split(";") if kind.strip()]
        diets = [
            diet for diet in ("vegetarian", "vegan", "halal", "kosher")
            if tags.get(f"diet:{diet}") in ("yes", "only")
        ]  # fmt: skip
        places.append(
            Place(
                place_id=place_id,
                external_ids=ids,
                prominence=(known[0] * 10 if known else 0) + detail + 1,
                area_name=area,
                tags=sorted({*cuisine[:3], *diets}) or None,
            )
        )
        facts: list[tuple[str, Any, str, float]] = [
            ("name", name, "osm", 0.8),
            ("category", category, "osm", 0.8),
            ("coordinates", {"lat": at[0], "lon": at[1]}, "osm", 0.9),
        ]
        if known and known[2]:
            facts.append(("description", sanitize_text(known[2])[:300], "wikidata", 0.8))
        if tags.get("opening_hours"):
            facts.append(("opening_hours", sanitize_text(tags["opening_hours"])[:200], "osm", 0.6))
        else:
            no_hours += 1
        if tags.get("wheelchair"):
            facts.append(("accessibility", {"wheelchair": tags["wheelchair"][:20]}, "osm", 0.6))
        claims.extend(
            CompactClaim(
                place_id=place_id, field=field, value=value, source_id=source,
                confidence=confidence, needs_verification=True,
            )
            for field, value, source, confidence in facts
        )  # fmt: skip
        count[category] += 1

    day = now.date().isoformat()
    checksum = hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()
    return CatalogArtifact(
        catalog_id=region.catalog_id,
        catalog_release=day,
        sources=[
            PinnedSource(
                id="osm",
                format="overpass_json",
                release=day,
                checksum=checksum,
                url="https://www.openstreetmap.org/copyright",
                licence_id="ODbL-1.0",
                attribution_text="© OpenStreetMap contributors",
            ),
            PinnedSource(
                id="wikidata",
                format="sparql_json",
                release=day,
                checksum=checksum,
                url="https://www.wikidata.org",
                licence_id="CC0-1.0",
                attribution_text="Wikidata",
            ),
        ],  # fmt: skip
        places=places,
        claims=claims,
        contradictions=[],
        # A village has no food court. Any real place is better than refusing the trip, so the
        # only thing that fails is having none.
        quality=QualityReport(
            passed=bool(places),
            failures=[] if places else ["no places found"],
            by_category=count,
            places_without_coordinates=0,
            places_with_unknown_hours=no_hours,
            dropped_uncategorized=0,
            dropped_out_of_bbox=0,
        ),
    )


def _food_near_sights(
    client: httpx.Client, rows: list[dict[str, Any]], fame: dict[str, tuple[int, str, str]]
) -> list[dict[str, Any]]:
    """Places to eat by the best known sights. The middle of an island is often a mountain."""
    ranked = sorted(
        (
            (fame.get(_wikidata(row.get("tags", {})) or "", (0, "", ""))[0], *at)
            for row in rows
            if _category(row.get("tags", {})) is not None and (at := _position(row))
        ),
        reverse=True,
    )
    near = "".join(
        f'nwr(around:2000,{lat},{lon})[name][amenity~"^(restaurant|cafe|food_court)$"];'
        for _known, lat, lon in ranked[:8]
    )
    if not near:
        return []
    try:
        return _from_map(client, f"[out:json][timeout:25];({near});out tags center 600;")
    except PlacesUnavailable:
        return []  # the sights alone still make a plan


def fetch_places(region: Region, client: httpx.Client, *, now: datetime) -> CatalogArtifact:
    rows = _from_map(client, _map_query(region, region.radius_m))

    def sights(found: list[dict[str, Any]]) -> int:
        kinds = [_category(row.get("tags", {})) for row in found]
        return sum(kind in (_SIGHT, "museum", "park") for kind in kinds)

    if sights(rows) < _ENOUGH_SIGHTS and region.radius_m < _WIDER_M:
        wider = _from_map(client, _map_query(region, _WIDER_M))
        rows = wider if len(wider) > len(rows) else rows
    linked = sorted({item for row in rows if (item := _wikidata(row.get("tags", {})))})
    try:
        fame = _fame(client, linked) if linked else {}
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        # The places are still real without it. They are only ordered less well.
        logger.warning("could not rank the sights of %s: %s", region.catalog_id, type(exc).__name__)
        fame = {}
    food = [row for row in rows if _category(row.get("tags", {})) in _FOOD]
    if len(food) < _ENOUGH_FOOD:
        rows = [*rows, *_food_near_sights(client, rows, fame)]
    return build_artifact(region, _legible(rows, fame), fame, now=now)


_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()
# A place whose list could not be fetched is not asked for again for a while, so many plans
# to one place at once wait on the map service once, not once each.
FAILED_FETCH_PAUSE_S = 600.0
_failed_until: dict[str, tuple[float, bool]] = {}  # catalog id -> (until, map service down)


def _recent_failure(catalog_id: str) -> bool | None:
    """``True``: the map service was down; ``False``: the place had too few places; else None."""
    with _locks_guard:
        entry = _failed_until.get(catalog_id)
        if entry is None:
            return None
        until, unavailable = entry
        if time.monotonic() >= until:
            del _failed_until[catalog_id]
            return None
        return unavailable


def _remember_failure(catalog_id: str, *, unavailable: bool) -> None:
    with _locks_guard:
        _failed_until[catalog_id] = (time.monotonic() + FAILED_FETCH_PAUSE_S, unavailable)


def forget_failed_fetches() -> None:
    with _locks_guard:
        _failed_until.clear()


def ensure_places(
    region: Region,
    *,
    root: Path | None = None,
    client_factory: Callable[[], httpx.Client] | None = None,
    budget_db_path: Path | None = None,
) -> Path | None:
    """The saved place list of a region, fetched now if nobody asked for it before.

    Returns None when it has no places. Raises ``PlacesUnavailable`` when nobody could be asked.
    """
    folder = root or places_root()
    if (ready := active_catalog_path(folder, region.catalog_id)) is not None:
        return ready
    if not live_places_enabled():
        return None
    with _locks_guard:
        lock = _locks.setdefault(region.catalog_id, threading.Lock())
    with lock:
        if (ready := active_catalog_path(folder, region.catalog_id)) is not None:
            return ready
        failed = _recent_failure(region.catalog_id)
        if failed is True:
            raise PlacesUnavailable(f"the map service did not answer for {region.catalog_id}")
        if failed is False:
            return None
        if max_active_catalogs() <= 0 or max_active_catalogs_bytes() <= 0:
            raise PlacesUnavailable("active catalog storage is disabled")
        if not reserve_place_fetch(region.catalog_id, folder, db_path=budget_db_path):
            raise PlacesUnavailable(
                f"daily live places fetch limit reached for {region.catalog_id}"
            )
        try:
            with (client_factory or http_client)() as client:
                artifact = fetch_places(region, client, now=datetime.now(UTC))
        except PlacesUnavailable:
            _remember_failure(region.catalog_id, unavailable=True)
            raise
        if not artifact.quality.passed:
            _remember_failure(region.catalog_id, unavailable=False)
            return None
        try:
            return activate(artifact, folder)
        except ActivationRefused as exc:
            raise PlacesUnavailable(str(exc)) from exc
