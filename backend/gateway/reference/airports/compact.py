"""Manual, offline developer command: OurAirports file in, compact airport list out.

Usage: python -m gateway.reference.airports.compact --csv /tmp/airports.csv --retrieved 2026-12-28

The list holds only what award distances need. It is reference data in the public domain, not a
financial fact. No request path imports this module.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path

from core.awards.airport_lookup import AIRPORT_COLUMNS, AIRPORTS_CSV
from gateway.reference.airports.build import build_airport_snapshot
from gateway.reference.airports.contracts import AirportRecord, AirportSnapshot
from gateway.reference.airports.fetch import AIRPORTS_URL
from gateway.reference.airports.parse import parse_ourairports_csv

# The whole world file is larger than the importer's cautious defaults.
MAX_BYTES = 30_000_000
MAX_RECORDS = 200_000
_MICRO = Decimal(1_000_000)


def _micro(degrees: float) -> int:
    return int((Decimal(str(degrees)) * _MICRO).to_integral_value())


def _usable(airport: AirportRecord) -> bool:
    code = airport.iata_code or ""
    return (
        airport.scheduled_service
        and airport.airport_type in {"large_airport", "medium_airport", "small_airport"}
        and len(code) == 3
        and code.isascii()
        and code.isalpha()
        and airport.lat is not None
        and airport.lon is not None
        and airport.iso_country is not None
        and airport.continent is not None
    )


def compact_airports(snapshot: AirportSnapshot) -> str:
    """The list as text. A code that two open airports share is left out, never guessed."""
    usable = [airport for airport in snapshot.airports if _usable(airport)]
    uses = Counter(airport.iata_code for airport in usable)
    source = snapshot.provenance
    out = io.StringIO()
    out.write(
        f"# {source.attribution}; {source.licence_id}; {source.source_url}; "
        f"retrieved {source.retrieved_at.isoformat()}; sha256 {source.content_hash}\n"
    )
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(AIRPORT_COLUMNS)
    for airport in sorted(usable, key=lambda a: a.iata_code or ""):
        if uses[airport.iata_code] > 1 or airport.lat is None or airport.lon is None:
            continue
        writer.writerow(
            [
                airport.iata_code,
                airport.name,
                airport.iso_country,
                airport.continent,
                _micro(airport.lat),
                _micro(airport.lon),
            ]
        )
    return out.getvalue()


def compact_from_bytes(raw: bytes, *, retrieved: date) -> str:
    digest = hashlib.sha256(raw).hexdigest()
    rows = parse_ourairports_csv(raw, max_bytes=MAX_BYTES, max_records=MAX_RECORDS)
    snapshot = build_airport_snapshot(
        rows,
        source={
            "source_id": "ourairports",
            "source_owner": "OurAirports",
            "source_url": AIRPORTS_URL,
            "release_id": f"{retrieved.isoformat()}:{digest[:12]}",
            "retrieved_at": retrieved,
            "licence_id": "Public Domain",
            "attribution": "OurAirports",
            "terms_reference": "https://ourairports.com/data/",
            "content_hash": digest,
        },
    )
    return compact_airports(snapshot)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", required=True, type=Path)
    parser.add_argument("--retrieved", required=True, type=date.fromisoformat)
    parser.add_argument("--out", type=Path, default=AIRPORTS_CSV)
    args = parser.parse_args()
    args.out.write_text(
        compact_from_bytes(args.csv.read_bytes(), retrieved=args.retrieved), encoding="utf-8"
    )
    print(f"Wrote {args.out}")


if __name__ == "__main__":
    main()
