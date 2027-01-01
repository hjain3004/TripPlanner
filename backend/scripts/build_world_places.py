"""Builds the worldwide list of places the planner can go to, from free public lists.

    python -m scripts.build_world_places DOWNLOADS_DIR [--ask-wikidata]

DOWNLOADS_DIR holds ``cities500.txt``, ``admin1CodesASCII.txt`` and ``countryInfo.txt`` (GeoNames,
CC BY 4.0, https://download.geonames.org/export/dump/) and ``airports.csv`` (OurAirports, public
domain). ``--ask-wikidata`` also saves there what Wikidata (CC0) says about how well known places
are, through the public copy at qlever.dev. Writes ``gateway/catalog/world_data/*.tsv.gz``.
Nothing is made up: a place, name or number that no list holds is left out.
"""

from __future__ import annotations

import csv
import gzip
import math
import re
import sys
from collections import defaultdict
from collections.abc import Iterable, Iterator
from pathlib import Path

import httpx

OUT = Path(__file__).resolve().parent.parent / "gateway" / "catalog" / "world_data"
_TYPES = {"large_airport": "L", "medium_airport": "M", "small_airport": "S", "seaplane_base": "S"}
# Parts of a city, and places that are gone.
_SKIP = {"PPLX", "PPLH", "PPLQ", "PPLW", "PPLCH"}
_PART = re.compile(r"\D \d+ \D")  # "Paris 15 Vaugirard" is a district
_POINT = re.compile(r"POINT\((-?[\d.]+) (-?[\d.]+)\)")

_PREFIXES = """PREFIX wd: <http://www.wikidata.org/entity/>
PREFIX wdt: <http://www.wikidata.org/prop/direct/>
PREFIX p: <http://www.wikidata.org/prop/>
PREFIX psn: <http://www.wikidata.org/prop/statement/value-normalized/>
PREFIX wikibase: <http://wikiba.se/ontology#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
"""


def _kinds(*roots: str) -> str:
    values = " ".join(f"wd:{root}" for root in roots)
    return f"SELECT DISTINCT ?k WHERE {{ VALUES ?r {{ {values} }} ?k wdt:P279* ?r }}"


_QUERIES = {
    "known": """SELECT ?i ?l ?n ?cc ?p ?a ?k WHERE {
 ?i wikibase:sitelinks ?n . FILTER(?n >= 15)
 ?i wdt:P625 ?p . ?i wdt:P17 ?c . ?c wdt:P297 ?cc . ?i wdt:P31 ?k .
 ?i rdfs:label ?l . FILTER(LANG(?l)="en")
 OPTIONAL { ?i p:P2046/psn:P2046/wikibase:quantityAmount ?a } }""",
    "geoid": "SELECT ?g ?n WHERE { ?i wdt:P1566 ?g . ?i wikibase:sitelinks ?n . FILTER(?n>=4) }",
    "countries": "SELECT ?i WHERE { ?i wdt:P297 ?c }",
    # Islands, regions, towns, parks, old cities, beaches, valleys, coasts, deserts, canyons.
    "kinds_place": _kinds(
        "Q23442", "Q33837", "Q1402592", "Q82794", "Q56061", "Q486972", "Q473972", "Q839954",
        "Q570116", "Q40080", "Q39816", "Q34763", "Q46831", "Q8514", "Q43742", "Q42523",
        "Q150784", "Q93352",
    ),
    # Mountains, volcanoes, lakes, waterfalls, fjords: a destination only when well known.
    "kinds_nature": _kinds("Q8502", "Q8072", "Q23397", "Q34038", "Q45776"),
    # Former countries, continents, quarters, airports, roads, rivers, railway stations.
    "kinds_not": _kinds(
        "Q3024240", "Q5107", "Q123705", "Q1248784", "Q34442", "Q4022", "Q55488", "Q3957000"
    ),
    "kinds_building": _kinds("Q41176"),
}  # fmt: skip


def ask_wikidata(folder: Path) -> None:
    headers = {"User-Agent": "trip-planner-dev/0.1", "Accept": "text/tab-separated-values"}
    with httpx.Client(headers=headers, timeout=60) as client:
        for name, query in _QUERIES.items():
            reply = client.post(
                "https://qlever.dev/api/wikidata", data={"query": _PREFIXES + query}
            )
            reply.raise_for_status()
            (folder / f"{name}.tsv").write_bytes(reply.content)


def _answers(folder: Path, name: str) -> Iterator[list[str]]:
    with (folder / f"{name}.tsv").open(encoding="utf-8") as handle:
        next(handle)
        for line in handle:
            yield [value.strip("<>") for value in line.rstrip("\n").split("\t")]


def _entity(value: str) -> str:
    return value.rsplit("/", 1)[1]


def _write(name: str, rows: Iterable[list[str]]) -> int:
    lines = ["\t".join(row) for row in rows]
    data = ("\n".join(lines) + "\n").encode()
    (OUT / name).write_bytes(gzip.compress(data, 9, mtime=0))
    return len(lines)


def _other_names(names: str, known: set[str], population: int) -> str:
    """Spellings a traveler might type. Only for places large enough to be searched for by them."""
    if population < 2_000:
        return ""
    kept: dict[str, None] = {}
    for name in names.split(","):
        if name.isascii() and 3 < len(name) < 30 and name.casefold() not in known:
            kept.setdefault(name, None)
    return "|".join(list(kept)[: 30 if population > 30_000 else 8])


def main(source: Path) -> None:
    from gateway.catalog.world import core_name, distance_km, fold

    OUT.mkdir(exist_ok=True)
    fame = defaultdict(int)
    for number, languages in _answers(source, "geoid"):
        key = number.strip('"')
        fame[key] = max(fame[key], int(languages))
    states = {
        row[0]: row[1]
        for line in (source / "admin1CodesASCII.txt").read_text(encoding="utf-8").splitlines()
        if (row := line.split("\t"))
    }

    towns: list[list[str]] = []
    by_name: dict[str, list[list[str]]] = defaultdict(list)
    for line in (source / "cities500.txt").read_text(encoding="utf-8").splitlines():
        f = line.split("\t")
        if f[7] in _SKIP or _PART.search(f[1]):
            continue
        known = {f[1].casefold(), f[2].casefold()}
        plain = f[2] if f[2] != f[1] else ""
        others = _other_names(f[3], known, int(f[14]))
        state = states.get(f"{f[8]}.{f[10]}", "")
        row = [f[0], f[1], plain, f[4], f[5], f[8], f[14], f[17], others, state, str(fame[f[0]])]
        towns.append(row)
        for word in {fold(f[1]), fold(f[2])}:
            by_name[word].append(row)

    kinds = {
        name: {_entity(row[0]) for row in _answers(source, f"kinds_{name}")}
        for name in ("place", "nature", "not", "building")
    }
    countries_in_wikidata = {_entity(row[0]) for row in _answers(source, "countries")}
    found: dict[str, list[str]] = {}
    of_kind: dict[str, set[str]] = defaultdict(set)
    lies_in: dict[str, set[str]] = defaultdict(set)
    for item, label, languages, country, point, area, kind in _answers(source, "known"):
        key = _entity(item)
        found.setdefault(key, [label.rsplit("@", 1)[0].strip('"'), languages, point, area])
        of_kind[key].add(_entity(kind))
        lies_in[key].add(country.strip('"'))

    regions: list[list[str]] = []
    for key, (name, languages, point, area) in sorted(found.items()):
        known_in, at = int(languages), _POINT.search(point)
        if at is None or key in countries_in_wikidata or of_kind[key] & kinds["not"]:
            continue
        lon, lat = float(at[1]), float(at[2])
        same = [
            town for town in by_name[fold(name)]
            if distance_km(lat, lon, float(town[3]), float(town[4])) < 20
        ]  # fmt: skip
        if same:  # one of the towns: note how well known it is instead of listing it twice
            town = max(same, key=lambda town: int(town[6]))
            town[10] = str(max(int(town[10]), known_in))
            continue
        needed = 999
        if of_kind[key] & kinds["nature"]:
            needed = 35
        if of_kind[key] & kinds["place"]:
            needed = 20
        if of_kind[key] & kinds["building"]:
            needed = max(needed, 60)
        if known_in < needed or not core_name(name):
            continue
        across = f"{math.sqrt(float(area)) / 1_000:.1f}" if area else ""
        several = "1" if len(lies_in[key]) > 1 else ""
        # Listed first is the country most of Patagonia is in only by luck, so keep a fixed order.
        country = sorted(lies_in[key])[0]
        regions.append([key, name, f"{lat:.5f}", f"{lon:.5f}", country, languages, across, several])

    def airports() -> Iterable[list[str]]:
        with (source / "airports.csv").open(encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                kind = _TYPES.get(row["type"])
                if row["iata_code"] and row["scheduled_service"] == "yes" and kind:
                    yield [
                        row["iata_code"], f"{float(row['latitude_deg']):.4f}",
                        f"{float(row['longitude_deg']):.4f}", row["iso_country"], kind,
                        row["municipality"].split(" (")[0], row["name"],
                    ]  # fmt: skip

    def countries() -> Iterable[list[str]]:
        for line in (source / "countryInfo.txt").read_text(encoding="utf-8").splitlines():
            if line and not line.startswith("#"):
                f = line.split("\t")
                yield [f[0], f[4], f[5], f[10]]  # code, name, capital, currency

    print("towns", _write("places.tsv.gz", towns))
    print("regions", _write("regions.tsv.gz", regions))
    print("airports", _write("airports.tsv.gz", airports()))
    print("countries", _write("countries.tsv.gz", countries()))


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    if "--ask-wikidata" in sys.argv:
        ask_wikidata(folder)
    main(folder)
