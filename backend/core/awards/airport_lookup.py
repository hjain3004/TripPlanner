"""Airport coordinates from the compact offline list, when it has been built.

``python -m gateway.reference.airports.compact`` writes the list from the public domain
OurAirports file. Nothing here reaches the network or imports the importer. Without the list
the hand-checked airports are used alone.
"""

from __future__ import annotations

import csv
from pathlib import Path

from core.awards.contracts import AirportCoord

AIRPORTS_CSV = Path(__file__).with_name("airports.csv")
AIRPORT_COLUMNS = ("iata", "name", "country", "region", "lat_micro_deg", "lon_micro_deg")


def load_airport_lookup(path: Path = AIRPORTS_CSV) -> dict[str, AirportCoord]:
    """Every listed airport by its code. A damaged list stops the start rather than half load."""
    if not path.exists():
        return {}
    lines = path.read_text(encoding="utf-8").splitlines()
    reader = csv.DictReader(line for line in lines if not line.startswith("#"))
    if tuple(reader.fieldnames or ()) != AIRPORT_COLUMNS:
        raise ValueError(f"{path.name} does not have the expected columns")
    airports: dict[str, AirportCoord] = {}
    for row in reader:
        airport = AirportCoord(
            iata=row["iata"],
            name=row["name"],
            country=row["country"],
            region=row["region"],
            lat_micro_deg=int(row["lat_micro_deg"]),
            lon_micro_deg=int(row["lon_micro_deg"]),
        )
        if airport.iata in airports:
            raise ValueError(f"{path.name} lists {airport.iata} twice")
        airports[airport.iata] = airport
    return airports
