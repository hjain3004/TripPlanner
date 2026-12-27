from pathlib import Path

import yaml
from pydantic import BaseModel

DEFAULT_REGIONS_PATH = Path(__file__).parent / "fixtures" / "regions.yaml"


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

    @property
    def label(self) -> str:
        return self.city_name if self.own_code else f"{self.city_name} ({self.iata})"


def load_regions(path: Path) -> dict[str, Region]:
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return {r["iata"]: Region.model_validate(r) for r in data.get("regions", [])}

# Global singleton for loaded regions
_REGIONS: dict[str, Region] | None = None

def get_region(iata: str) -> Region | None:
    global _REGIONS
    if _REGIONS is None:
        _REGIONS = load_regions(DEFAULT_REGIONS_PATH)
    return _REGIONS.get(iata)
