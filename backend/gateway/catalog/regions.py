"""The place a trip goes to. ``regions.yaml`` holds cities with a place list built in advance.

It is not the list of places that can be planned: ``get_region`` answers for any place on earth
(see ``world.py`` and ``live_places.py``).
"""

import os
from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel, Field

from core.place_codes import is_airport_code

DEFAULT_REGIONS_PATH = Path(__file__).parent / "fixtures" / "regions.yaml"
# Testing on the cities that were prepared by hand hides what every other place gets.
NO_PREPARED_CITIES = "TRIPWISE_EXCLUDE_PREPARED_CITIES"


class Region(BaseModel):
    iata: str
    city_name: str
    country_code: str
    timezone: str
    catalog_id: str
    centroid_lat: float
    centroid_lon: float
    currency: str
    budget_supported: bool
    # The place has no airport code, so `iata` holds one of our own. It is never shown.
    own_code: bool = False
    country_name: str | None = None
    state_name: str | None = None
    # Its place list is fetched the first time somebody asks for it.
    on_request: bool = False
    population: int = 0
    radius_m: int = Field(default=10_000, gt=0, le=60_000)
    across_km: float = 0.0
    # Too large for one trip (Tuscany, Patagonia), so a town in it has to be chosen.
    whole_region: bool = False

    @property
    def label(self) -> str:
        if self.own_code and self.country_name and self.country_name != self.city_name:
            return f"{self.city_name}, {self.country_name}"
        return self.city_name if self.own_code else f"{self.city_name} ({self.iata})"


def load_regions(path: Path) -> dict[str, Region]:
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return {r["iata"]: Region.model_validate(r) for r in data.get("regions", [])}


@lru_cache(maxsize=1)
def prepared_regions() -> dict[str, Region]:
    return load_regions(DEFAULT_REGIONS_PATH)


def prepared_cities_excluded() -> bool:
    return os.environ.get(NO_PREPARED_CITIES, "").strip().lower() in {"1", "true", "yes", "on"}


def listed_regions() -> dict[str, Region]:
    """The prepared cities, or none of them while testing everywhere else."""
    return {} if prepared_cities_excluded() else prepared_regions()


def get_region(code: str) -> Region | None:
    """The place a code stands for, anywhere on earth, or None when it stands for nothing."""
    if code in prepared_regions():
        return listed_regions().get(code)
    from gateway.catalog import world

    if code[:1] == "G" and code[1:].isdigit():
        return world.town_region(int(code[1:]))
    if code[:1] == "Q" and code[1:].isdigit():
        return world.known_region(int(code[1:]))
    if is_airport_code(code):
        number = world.town_of_airport(code)
        town = world.town_region(number) if number is not None else None
        if town is None or not town.on_request:
            return town
        return town.model_copy(update={"iata": code, "own_code": False})
    return None
