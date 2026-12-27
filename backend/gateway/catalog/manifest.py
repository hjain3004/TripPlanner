from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, Field, model_validator


class PinnedSource(BaseModel):
    source_id: str
    source_url: str
    licence_id: str
    source_release: str
    checksum: str = Field(min_length=64, max_length=64)
    max_bytes: int = Field(gt=0)
    geographic_scope: str
    allowed_purpose: str
    attribution_text: str


class BoundingBox(BaseModel):
    min_lon: float
    min_lat: float
    max_lon: float
    max_lat: float


class NotSuggested(BaseModel):
    """A place the extract gets wrong: closed, pinned in the wrong spot, or not a sight.

    It stays searchable but is not suggested. `name` covers every entry whose name contains it;
    `id` covers one entry, for when other copies of the same place are right.
    """

    name: str | None = None
    id: str | None = None
    reason: str
    source_url: str | None = None

    @model_validator(mode="after")
    def _one_way_to_find_it(self) -> NotSuggested:
        if (self.name is None) == (self.id is None):
            raise ValueError("give either a name or an id")
        return self


class Landmark(BaseModel):
    """A sight a first visit is built around, tied to the entry that has it in the right spot.

    The extract may file it under an odd name or rank it below its own gift shop. `name` is the
    name of that entry and only says which one is meant; the build does not read it.
    """

    id: str
    name: str


class Town(BaseModel):
    """A town or quarter that places near it are listed under."""

    name: str
    lat: float
    lon: float
    radius_km: float = 3.0


class CatalogManifest(BaseModel):
    catalog_id: str
    catalog_release: str
    sources: list[PinnedSource] = Field(min_length=1)
    bbox: BoundingBox | None = None
    max_places: int | None = None
    # How the city and its country are written inside place names ("Louvre, Paris France").
    city_words: list[str] = Field(default_factory=list)
    # Nearby places inside the bounding box or often mistaken for the city ("Sharjah" for Dubai).
    # A place naming one of them stays searchable but is not suggested.
    neighbour_words: list[str] = Field(default_factory=list)
    not_suggested: list[NotSuggested] = Field(default_factory=list)
    # Suggested before everything else, the first one first.
    landmarks: list[Landmark] = Field(default_factory=list)
    # For a region of several towns, or a quarter the place names do not reveal. The nearest wins.
    towns: list[Town] = Field(default_factory=list)
    # Kinds of place this region cannot be expected to have, such as food courts in a valley.
    may_lack: list[str] = Field(default_factory=list)
    centroid_lat: float | None = None
    centroid_lon: float | None = None


def load_manifest(path: Path) -> CatalogManifest:
    with open(path, encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    return CatalogManifest.model_validate(raw)
