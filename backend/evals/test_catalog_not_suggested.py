"""Places listed as closed or misplaced stay out of plans; the right copy stays in."""

from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from agents.models import PlaceSearchRequest
from agents.search import search_catalog_places
from core.db import DB_PATH, load_kb, seed_database
from gateway.catalog.manifest import NotSuggested, Town
from gateway.catalog.prominence import score_places
from gateway.places.adapters.snapshot import SnapshotPlaceAdapter
from gateway.places.contracts import PlaceCandidate, PlaceClaim


def _row(place_id: str, name: str, lat: float) -> dict[str, object]:
    return {
        "id": place_id,
        "names": {"primary": name},
        "geometry": {"lat": lat, "lon": 103.8},
        "taxonomy": ["arts_and_entertainment", "zoo"],
        "confidence": 0.95,
    }


def test_wrong_copies_and_closed_places_are_not_suggested() -> None:
    rows = [
        _row("right", "Riverside Zoo", 1.40),
        _row("misplaced", "Riverside Zoo", 1.30),
        _row("closed", "The Old Aquarium, Main Hall", 1.35),
    ]
    categories = {f"overture:{row['id']}": "attraction" for row in rows}
    wrong = [
        NotSuggested(id="misplaced", reason="wrong pin"),
        NotSuggested(name="Old Aquarium", reason="closed"),
    ]
    everything = score_places(rows, categories, frozenset())
    assert everything["overture:misplaced"].prominence and everything["overture:closed"].prominence
    kept = score_places(rows, categories, frozenset(), not_suggested=wrong)
    assert {key for key, signal in kept.items() if signal.prominence} == {"overture:right"}


def test_an_entry_names_exactly_one_thing() -> None:
    with pytest.raises(ValidationError):
        NotSuggested(reason="which place?")


def _candidate(number: int, prominence: int | None) -> PlaceCandidate:
    now = datetime(2026, 11, 18, tzinfo=UTC)
    facts = {
        "name": f"Place {number}",
        "category": "museum",
        "coordinates": {"lat": 51.5 + number / 1000, "lon": -0.12},
    }
    claims = [
        PlaceClaim(
            place_id=f"pl_{number}",
            field=field,
            value=value,
            source_id="test",
            source_url="",
            retrieved_at=now,
            last_verified=now,
            verified_by="test",
            confidence=1.0,
            needs_verification=True,
            licence_id="test",
        )
        for field, value in facts.items()
    ]
    return PlaceCandidate(
        place_id=f"pl_{number}", status="live", claims=claims, prominence=prominence
    )


@pytest.mark.parametrize("scores", [[5, 9, None, 7, 7, 7, 1, 9], [None] * 8])
def test_opening_a_city_shows_the_same_places_as_the_full_ranking(
    scores: list[int | None], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    if not DB_PATH.exists():
        seed_database()
    kb = load_kb(DB_PATH)
    places = [_candidate(number, score) for number, score in enumerate(scores)]
    snapshot = tmp_path / "list.json"
    snapshot.touch()
    monkeypatch.setattr("agents.search.active_catalog_path", lambda *_, **__: snapshot)
    monkeypatch.setattr(SnapshotPlaceAdapter, "_load", lambda _: places)

    def ids(limit: int) -> list[str]:
        request = PlaceSearchRequest(destination="LON", limit=limit)
        return [place.poi_id for place in search_catalog_places(request, kb).results]

    everything = ids(50)
    assert len(everything) == len(places)
    assert ids(4) == everything[:4]


def test_landmarks_come_first_and_must_exist() -> None:
    rows = [_row("famous", "City Museum", 1.30), _row("other", "Riverside Zoo", 1.40)]
    categories = {f"overture:{row['id']}": "museum" for row in rows}
    ranked = score_places(rows, categories, frozenset(), landmarks=["other", "famous"])
    scores = [ranked[f"overture:{key}"].prominence for key in ("other", "famous")]
    plain = score_places(rows, categories, frozenset())
    assert scores[0] > scores[1] > max(signal.prominence for signal in plain.values())
    with pytest.raises(ValueError, match="gone"):
        score_places(rows, categories, frozenset(), landmarks=["gone"])


def test_places_are_listed_under_the_nearest_town_in_reach() -> None:
    rows = [_row("near", "Villa Museum", 1.301), _row("far", "Hill Museum", 1.50)]
    towns = [
        Town(name="Lakeside", lat=1.300, lon=103.8),
        Town(name="Next Village", lat=1.315, lon=103.8),
    ]
    categories = {f"overture:{row['id']}": "museum" for row in rows}
    signals = score_places(rows, categories, frozenset(), towns=towns)
    assert signals["overture:near"].area == "Lakeside"
    assert signals["overture:far"].area is None


def test_every_place_with_a_list_can_be_chosen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Also the places without an airport code, whose code is never shown."""
    from agents import retrieval
    from api.plan_options import plan_options
    from gateway.catalog.regions import DEFAULT_REGIONS_PATH, load_regions

    regions = load_regions(DEFAULT_REGIONS_PATH)
    for region in regions.values():
        (tmp_path / f"active_{region.catalog_id}.summary.json").write_text(
            f'{{"catalog_id":"{region.catalog_id}","catalog_release":"r",'
            '"place_count":9,"quality_passed":true}'
        )
    monkeypatch.setattr(retrieval, "default_catalog_root", lambda: tmp_path)
    kb = load_kb()
    options = plan_options(kb)
    assert {place.code for place in options.destinations if place.available} == set(regions)
    assert not any("(X" in label for label in retrieval.destinations_with_places(kb))
