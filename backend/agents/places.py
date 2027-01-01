"""Airports and wording for the place a trip starts from or goes to."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from core.place_codes import is_airport_code, normalize_place_code
from gateway.catalog import world
from gateway.catalog.regions import (
    get_region,
    listed_regions,
    prepared_cities_excluded,
    prepared_regions,
)
from gateway.travel.contracts import FlightQuote

# Airport codes that mean a city which has a code of its own.
CITY_OF_AIRPORT: dict[str, str] = {
    "CDG": "PAR", "ORY": "PAR", "LHR": "LON", "LGW": "LON", "STN": "LON", "LCY": "LON",
    "LTN": "LON", "JFK": "NYC", "EWR": "NYC", "LGA": "NYC", "DWC": "DXB", "MXP": "MIL",
    "LIN": "MIL", "BGY": "MIL",
}  # fmt: skip


# Other names of the prepared cities, and places that mean one of them.
_ALSO_CALLED: dict[str, str] = {
    "delhi": "DEL", "new delhi": "DEL", "bombay": "BOM", "new york": "NYC", "wien": "VIE",
    "milano": "MIL",
    **dict.fromkeys(("lago di como", "bellagio", "varenna", "menaggio", "como"), "XCO"),
    **dict.fromkeys(
        ("swiss alps", "jungfrau", "lauterbrunnen", "grindelwald", "wengen", "murren"), "XIN"
    ),
}  # fmt: skip
@dataclass(frozen=True)
class PlaceAnswer:
    """The place a name means, or what to ask the traveler instead."""

    code: str | None = None
    problem: str | None = None


def prepared_names() -> dict[str, str]:
    """Names, in folded spelling, that mean a prepared city or Delhi."""
    listed = listed_regions()
    named = {world.fold(region.city_name): code for code, region in listed.items()}
    return named | {
        name: code for name, code in _ALSO_CALLED.items() if code in listed or code == "DEL"
    }


def _which_town(name: str, codes: list[str]) -> PlaceAnswer:
    towns = [place_name(code) for code in codes[:3]]
    examples = f", for example {', '.join(towns[:-1])} or {towns[-1]}" if len(towns) > 1 else ""
    return PlaceAnswer(
        problem=f"{name} is too large for one trip. Say which town to stay in{examples}"
    )


def what_place(text: str) -> PlaceAnswer:
    """Any place on earth by its name or code. A name that means nothing is never guessed."""
    asked = " ".join(text.split())
    name = asked.partition(",")[0].strip()
    wanted = world.fold(name)
    if code := prepared_names().get(wanted):
        return PlaceAnswer(code)
    if prepared_cities_excluded() and (
        world.excluded_name(name)
        or wanted in _ALSO_CALLED
        or name in prepared_regions()
        or name in CITY_OF_AIRPORT
    ):
        return PlaceAnswer(
            problem=f"{name} is one of the ten prepared cities, which are left out while testing"
        )
    try:
        code = normalize_place_code(name) if name == name.upper() else ""
    except ValueError:
        code = ""
    if code and (region := get_region(CITY_OF_AIRPORT.get(code, code))) is not None:
        number = world.town_of_airport(code) if is_airport_code(code) else None
        own = world.code_of_town(number) if number is not None else None
        return PlaceAnswer(own if own and region.on_request else region.iata)

    if "," not in asked and (country := world.country_named(name)):
        town = world.town_called(f"{name}, {name}", main_name_only=True)
        if town is not None:  # Luxembourg and Monaco are towns too
            return PlaceAnswer(town[0])
        return _which_town(world.country_name(country), world.known_towns(country=country))

    town = world.town_called(asked)
    regions = world.regions_called(asked)
    # Bali is a town in India too. What a name means is the place the most people write about.
    if regions and (town is None or regions[0][1] > town[1]):
        best = regions[0][0]
        if best.whole_region:
            return _which_town(best.city_name, world.known_towns(around=best))
        return PlaceAnswer(best.iata)
    return PlaceAnswer(town[0]) if town is not None else PlaceAnswer()


def search_places(text: str, limit: int = 8) -> list[str]:
    """Codes to offer while a traveler types a name, likeliest first."""
    asked = " ".join(text.split())
    if len(world.fold(asked)) < 2:
        return []
    if "," not in asked and (country := world.country_named(asked)):
        towns = world.find_places(f"{asked}, {asked}", limit=1)
        largest = world.known_towns(country=country, limit=limit)
        return list(dict.fromkeys([*towns, *largest]))[:limit]
    codes = [code for name, code in prepared_names().items() if name.startswith(world.fold(asked))]
    towns = world.find_places(asked, limit=limit)
    exact = world.town_called(asked)
    for region, fame in world.regions_called(asked):
        offered = (
            world.known_towns(around=region, limit=5) if region.whole_region else [region.iata]
        )
        if exact is None or fame > exact[1]:
            codes.extend(offered)
        else:
            towns[1:1] = offered[:1]
    return list(dict.fromkeys([*codes, *towns]))[:limit]


def home_country_of(code: str) -> Literal["IN", "AE", "US"] | None:
    """The country a trip starts in, when it is one whose cards we know."""
    region = get_region(code)
    countries: dict[str, Literal["IN", "AE", "US"]] = {"IN": "IN", "AE": "AE", "US": "US"}
    return countries.get(region.country_code) if region is not None else None


def flight_airports(code: str) -> tuple[list[str], list[str]]:
    """(airports that serve a place, large ones farther away to try when those have no flights)."""
    if is_airport_code(code) and world.airport_exists(code):
        return [code], []
    region = get_region(code)
    if region is None:
        return [], []
    near = world.airports_near(region.centroid_lat, region.centroid_lon)
    if code in CITY_OF_AIRPORT.values():
        own = [airport for airport, city in CITY_OF_AIRPORT.items() if city == code]
        near = [*own, *(airport for airport in near if airport not in own)][:5]
    farther = world.farther_airports(
        region.centroid_lat, region.centroid_lon, region.country_code, near
    )
    return near, farther


def main_airport(code: str) -> str:
    """One airport for a place, where only one can be named, such as an award chart."""
    near, _ = ([], []) if is_airport_code(code) else flight_airports(code)
    return near[0] if near else code


def place_name(code: str) -> str:
    """A place as a traveler knows it. A map id is never shown."""
    if code == "DEL":
        return "Delhi"
    region = get_region(code)
    return region.city_name if region is not None else code


def hotel_search_name(code: str) -> str:
    """What to ask a hotel site for. Many towns share a name, so the country goes with it."""
    region = get_region(code)
    if region is None:
        return code
    if not region.on_request or not region.country_name:
        return region.city_name
    return f"{region.city_name}, {region.country_name}"


def far_landing_note(quote: FlightQuote, destination: str) -> str | None:
    """Said when the flight lands well away from where the traveler is going."""
    region = get_region(destination)
    if region is None:
        return None
    near, _ = flight_airports(destination)
    landed = [segment.destination for segment in quote.segments]
    if any(airport in near for airport in landed):
        airport = next(airport for airport in landed if airport in near)
    else:
        _, farther = flight_airports(destination)
        airport = next((airport for airport in landed if airport in farther), "")
    far = world.airport_distance_km(region, airport)
    if far is None or far < 100:
        return None
    city = world.airport_city(airport)
    return (
        f"This flight lands in {city} ({airport}), about {far} km from {region.city_name}. "
        f"Getting from there to {region.city_name} is not planned or priced."
    )
