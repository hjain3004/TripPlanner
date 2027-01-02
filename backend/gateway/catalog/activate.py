import json
import os
import time
from pathlib import Path

from pydantic import BaseModel

from gateway.catalog.quality import QualityReport
from gateway.places.contracts import CompactClaim, Place, PlaceClaim


class PinnedSource(BaseModel):
    attribution_text: str
    licence_id: str
    checksum: str
    id: str
    format: str
    release: str
    url: str


class CatalogArtifact(BaseModel):
    catalog_id: str
    catalog_release: str
    sources: list[PinnedSource]
    places: list[Place]
    claims: list[CompactClaim] | list[PlaceClaim]
    contradictions: list[list[str]]  # wait, tuple is coerced to list by JSON
    quality: QualityReport


class ActivationRefused(Exception):
    pass


MAX_ACTIVE_CATALOGS = 200
MAX_ACTIVE_CATALOGS_ENV = "TRIPWISE_MAX_ACTIVE_CATALOGS"
MAX_ACTIVE_CATALOGS_BYTES = 500 * 1024 * 1024
MAX_ACTIVE_CATALOGS_BYTES_ENV = "TRIPWISE_MAX_ACTIVE_CATALOGS_BYTES"


def max_active_catalogs() -> int:
    raw = os.environ.get(MAX_ACTIVE_CATALOGS_ENV, "").strip()
    return int(raw) if raw.isascii() and raw.isdigit() else MAX_ACTIVE_CATALOGS


def max_active_catalogs_bytes() -> int:
    raw = os.environ.get(MAX_ACTIVE_CATALOGS_BYTES_ENV, "").strip()
    return int(raw) if raw.isascii() and raw.isdigit() else MAX_ACTIVE_CATALOGS_BYTES


def _active_catalog_files(catalog_root: Path) -> list[Path]:
    if not catalog_root.exists():
        return []
    return [
        p
        for p in sorted(catalog_root.glob("active_*.json"))
        if not p.name.endswith(".summary.json") and p.is_file()
    ]


def _catalog_id_from_path(path: Path) -> str:
    return path.name.removeprefix("active_").removesuffix(".json")


def evict_for_capacity(
    catalog_id: str,
    catalog_root: Path,
    *,
    payload_bytes: int = 0,
    max_catalogs: int | None = None,
    max_total_bytes: int | None = None,
) -> tuple[bool, str | None]:
    """Evict least-recently-used active catalogs so ``catalog_id`` fits within configured caps.

    Returns ``(False, reason)`` without deleting anything when ``catalog_id`` alone cannot fit.
    """
    count_limit = max_active_catalogs() if max_catalogs is None else max_catalogs
    byte_limit = max_active_catalogs_bytes() if max_total_bytes is None else max_total_bytes

    if count_limit <= 0:
        return False, f"active catalog count limit reached ({count_limit})"
    if payload_bytes > byte_limit:
        return False, f"active catalog size limit reached ({byte_limit} bytes)"

    target = catalog_root / f"active_{catalog_id}.json"
    candidates: list[tuple[int, str, int, Path]] = []
    for path in _active_catalog_files(catalog_root):
        if path == target:
            continue
        try:
            st = path.stat()
        except FileNotFoundError:
            continue
        candidates.append((st.st_atime_ns, path.name, st.st_size, path))

    candidates.sort(key=lambda item: (item[0], item[1]))
    total_count = len(candidates) + 1
    total_bytes = sum(item[2] for item in candidates) + payload_bytes

    idx = 0
    while (total_count > count_limit or total_bytes > byte_limit) and idx < len(candidates):
        _, _, size, victim = candidates[idx]
        idx += 1
        victim_id = _catalog_id_from_path(victim)
        victim.unlink(missing_ok=True)
        _summary_path(catalog_root, victim_id).unlink(missing_ok=True)
        total_count -= 1
        total_bytes -= size

    if total_count > count_limit:
        return False, f"active catalog count limit reached ({count_limit})"
    if total_bytes > byte_limit:
        return False, f"active catalog size limit reached ({byte_limit} bytes)"
    return True, None


def catalog_capacity_available(
    catalog_id: str,
    catalog_root: Path,
    *,
    payload_bytes: int = 0,
    max_catalogs: int | None = None,
    max_total_bytes: int | None = None,
) -> tuple[bool, str | None]:
    """Check whether storing ``active_<catalog_id>.json`` fits within count and byte caps."""
    count_limit = max_active_catalogs() if max_catalogs is None else max_catalogs
    byte_limit = max_active_catalogs_bytes() if max_total_bytes is None else max_total_bytes

    files = _active_catalog_files(catalog_root)
    target = catalog_root / f"active_{catalog_id}.json"
    replacing = target.is_file()
    new_count = len(files) if replacing else len(files) + 1
    existing_bytes = sum(p.stat().st_size for p in files)
    old_size = target.stat().st_size if replacing else 0
    new_bytes = existing_bytes - old_size + payload_bytes

    if new_count > count_limit:
        return False, f"active catalog count limit reached ({count_limit})"
    if new_bytes > byte_limit:
        return False, f"active catalog size limit reached ({byte_limit} bytes)"
    return True, None


class CatalogSummary(BaseModel):
    catalog_id: str
    catalog_release: str
    place_count: int
    quality_passed: bool


def canonical_json(artifact: CatalogArtifact) -> str:
    return json.dumps(
        artifact.model_dump(mode="json", exclude_none=True),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )


def _summary_path(catalog_root: Path, catalog_id: str) -> Path:
    return catalog_root / f"active_{catalog_id}.summary.json"


def activate(
    artifact: CatalogArtifact,
    catalog_root: Path,
    *,
    max_catalogs: int | None = None,
    max_total_bytes: int | None = None,
) -> Path:
    if not artifact.quality.passed:
        raise ActivationRefused(
            f"quality gate failed, refusing activation: {artifact.quality.failures}"
        )
    payload = canonical_json(artifact).encode("utf-8")
    allowed, reason = evict_for_capacity(
        artifact.catalog_id,
        catalog_root,
        payload_bytes=len(payload),
        max_catalogs=max_catalogs,
        max_total_bytes=max_total_bytes,
    )
    if not allowed:
        raise ActivationRefused(reason or "active catalog limit reached")
    catalog_root.mkdir(parents=True, exist_ok=True)
    target = catalog_root / f"active_{artifact.catalog_id}.json"
    tmp = catalog_root / f"active_{artifact.catalog_id}.json.tmp"
    tmp.write_bytes(payload)
    os.replace(tmp, target)  # atomic within a filesystem

    # A small sidecar so callers who only need counts (RegionCapability) don't
    # have to parse the full catalog - which can run tens of megabytes - just
    # to read len(places).
    summary = CatalogSummary(
        catalog_id=artifact.catalog_id,
        catalog_release=artifact.catalog_release,
        place_count=len(artifact.places),
        quality_passed=artifact.quality.passed,
    )
    summary_target = _summary_path(catalog_root, artifact.catalog_id)
    summary_tmp = catalog_root / f"active_{artifact.catalog_id}.summary.json.tmp"
    summary_tmp.write_text(summary.model_dump_json(), encoding="utf-8")
    os.replace(summary_tmp, summary_target)

    return target


def active_catalog_path(catalog_root: Path, catalog_id: str) -> Path | None:
    p = catalog_root / f"active_{catalog_id}.json"
    if p.exists():
        try:
            st = p.stat()
            os.utime(p, ns=(time.time_ns(), st.st_mtime_ns))
        except OSError:
            pass
        return p
    return None


def active_catalog_summary(catalog_root: Path, catalog_id: str) -> CatalogSummary | None:
    p = _summary_path(catalog_root, catalog_id)
    if not p.exists():
        return None
    return CatalogSummary.model_validate_json(p.read_text(encoding="utf-8"))


def list_active_catalogs(catalog_root: Path) -> list[CatalogSummary]:
    if not catalog_root.exists():
        return []
    return [
        CatalogSummary.model_validate_json(p.read_text(encoding="utf-8"))
        for p in sorted(catalog_root.glob("active_*.summary.json"))
    ]
