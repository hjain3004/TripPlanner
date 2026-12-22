from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, Field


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
    centroid_lat: float | None = None
    centroid_lon: float | None = None


def load_manifest(path: Path) -> CatalogManifest:
    with open(path, encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    return CatalogManifest.model_validate(raw)
