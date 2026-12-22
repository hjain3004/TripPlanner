"""Download the raw place extracts the regional catalogs are built from.

Developer tool, run by a person (normally through `make catalogs`). The application, its tests
and the request path never import it. It reads Overture Maps' free public bucket over HTTPS,
anonymously, and downloads only the parquet row groups and columns that cover the bounding box
in each manifest: about 280 MB for all six regions, instead of the whole 12 GB theme.

    python scripts/fetch_overture.py                       # every region, pinned release
    python scripts/fetch_overture.py --region SIN PAR
    python scripts/fetch_overture.py --release 2026-12-16.0 --repin

Needs `pyarrow`, which is only in the optional `catalog-build` extra.

The output (`<source_id>_<release>.zip`) is byte-reproducible: rows are sorted by id, JSON is
canonical, and the archive is stored uncompressed with a fixed timestamp, so its SHA-256 does
not depend on the machine or zlib version. It must equal the checksum in the manifest.

Overture deletes a release from the bucket about two months after publishing it. When the pinned
one is gone, `--release NEW --repin` downloads another and rewrites release and checksum in the
manifests: review that diff and the rebuilt catalogs before committing it. An extract that was
kept (backend/raw_overture/) keeps working for ever.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import struct
import sys
import zipfile
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

import httpx
import yaml

BUCKET = "https://overturemaps-us-west-2.s3.us-west-2.amazonaws.com/"
BACKEND = Path(__file__).resolve().parent.parent / "backend"
MANIFESTS = BACKEND / "gateway" / "catalog" / "fixtures"
RAW_DIR = BACKEND / "raw_overture"
REGIONS = ("SIN", "BOM", "DXB", "NYC", "LON", "PAR")
COLUMNS = [
    "id",
    "geometry",
    "confidence",
    "names.primary",
    "addresses",
    "operating_status",
    "taxonomy",
    "sources",
]
# Top-level taxonomy groups a traveler could visit. Other named places are kept as a name and a
# point only: the build counts how often the places around a sight mention it.
VISITABLE = {
    "food_and_drink",
    "arts_and_entertainment",
    "cultural_and_historic",
    "geographic_entities",
    "sports_and_recreation",
}
S3 = "{http://s3.amazonaws.com/doc/2006-03-01/}"


class RemoteFile(io.RawIOBase):
    """Just enough of a file for pyarrow to read a parquet object with range requests."""

    def __init__(self, client: httpx.Client, key: str, size: int) -> None:
        self._client, self._url, self._size, self._pos = client, BUCKET + key, size, 0

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self._pos

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        base = {io.SEEK_SET: 0, io.SEEK_CUR: self._pos, io.SEEK_END: self._size}[whence]
        self._pos = base + offset
        return self._pos

    def read(self, size: int = -1) -> bytes:
        end = self._size if size < 0 else min(self._pos + size, self._size)
        if end <= self._pos:
            return b""
        headers = {"Range": f"bytes={self._pos}-{end - 1}"}
        for attempt in range(4):
            try:
                response = self._client.get(self._url, headers=headers)
                response.raise_for_status()
                if response.status_code != 206 or len(response.content) != end - self._pos:
                    raise httpx.TransportError("incomplete range response")
                break
            except (httpx.TransportError, httpx.HTTPStatusError):
                if attempt == 3:
                    raise
        self._pos = end
        return response.content


def _list(client: httpx.Client, prefix: str, **params: str) -> ElementTree.Element:
    response = client.get(BUCKET, params={"list-type": "2", "prefix": prefix, **params})
    response.raise_for_status()
    return ElementTree.fromstring(response.content)


def published_releases(client: httpx.Client) -> list[str]:
    root = _list(client, "release/", delimiter="/")
    return sorted(p.text.split("/")[1] for p in root.iter(f"{S3}Prefix") if p.text != "release/")


def place_files(client: httpx.Client, release: str) -> list[tuple[str, int]]:
    root = _list(client, f"release/{release}/theme=places/type=place/")
    return sorted(
        (item.findtext(f"{S3}Key", ""), int(item.findtext(f"{S3}Size", "0")))
        for item in root.iter(f"{S3}Contents")
    )


def _slim(row: dict[str, Any], lon: float, lat: float) -> str | None:
    """One canonical JSON line with the fields the catalog build uses, or None if unnamed."""
    name = (row["names"] or {}).get("primary")
    if not name:
        return None
    slim: dict[str, Any] = {
        "id": row["id"],
        "names": {"primary": name},
        "geometry": {"lat": round(lat, 6), "lon": round(lon, 6)},
    }
    hierarchy = (row["taxonomy"] or {}).get("hierarchy") or []
    if hierarchy and hierarchy[0] in VISITABLE:
        slim["taxonomy"] = hierarchy
        slim["confidence"] = round(row["confidence"] or 0.0, 3)
        address = (row["addresses"] or [None])[0] or {}
        slim["country"] = address.get("country")
        slim["region"] = address.get("region")
        slim["operating_status"] = row["operating_status"]
        slim["sources"] = sorted(
            {(s["dataset"] or "", s["license"] or "") for s in row["sources"] or []}
        )
    return json.dumps(slim, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _read_file(
    client: httpx.Client, key: str, size: int, boxes: dict[str, dict[str, float]]
) -> dict[str, list[tuple[str, str]]]:
    import pyarrow.parquet as pq

    parquet = pq.ParquetFile(RemoteFile(client, key, size), pre_buffer=True)
    meta = parquet.metadata
    column = {meta.schema.column(i).path: i for i in range(meta.num_columns)}
    found: dict[str, list[tuple[str, str]]] = {region: [] for region in boxes}
    for group in range(meta.num_row_groups):
        stats = {
            edge: meta.row_group(group).column(column[f"bbox.{edge}"]).statistics
            for edge in ("xmin", "xmax", "ymin", "ymax")
        }
        wanted = {
            region: box
            for region, box in boxes.items()
            if stats["xmin"].min <= box["max_lon"]
            and stats["xmax"].max >= box["min_lon"]
            and stats["ymin"].min <= box["max_lat"]
            and stats["ymax"].max >= box["min_lat"]
        }
        if not wanted:
            continue
        points = parquet.read_row_group(group, columns=["geometry"]).column("geometry")
        inside: list[tuple[int, str, float, float]] = []
        for index, wkb in enumerate(points.to_pylist()):
            order = "<" if wkb[0] == 1 else ">"
            lon, lat = struct.unpack(order + "dd", wkb[5:21])
            for region, box in wanted.items():
                if (
                    box["min_lon"] <= lon <= box["max_lon"]
                    and box["min_lat"] <= lat <= box["max_lat"]
                ):
                    inside.append((index, region, lon, lat))
        if not inside:
            continue
        columns = [name for name in COLUMNS if name != "geometry"]
        table = parquet.read_row_group(group, columns=columns).take([i[0] for i in inside])
        for row, (_, region, lon, lat) in zip(table.to_pylist(), inside, strict=True):
            line = _slim(row, lon, lat)
            if line is not None:
                found[region].append((row["id"], line))
    return found


def write_extract(rows: Iterable[tuple[str, str]], path: Path) -> str:
    """Write (id, JSON line) rows as the canonical archive and return its SHA-256."""
    body = "[" + ",\n".join(line for _, line in sorted(rows)) + "]"
    entry = zipfile.ZipInfo("places.json", date_time=(1980, 1, 1, 0, 0, 0))
    entry.create_system = 3
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".partial")
    with zipfile.ZipFile(partial, "w", compression=zipfile.ZIP_STORED) as archive:
        archive.writestr(entry, body.encode("utf-8"))
    partial.replace(path)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def repin(manifest: Path, release: str, checksum: str) -> None:
    """Point a manifest at another release, leaving everything else in the file as it was."""
    text = manifest.read_text(encoding="utf-8")
    text = re.sub(r"(overturemaps-us-west-2/release/)[^/\s]+", rf"\g<1>{release}", text)
    text = re.sub(r"(?m)^(  source_release: ).*$", rf"\g<1>{release}", text)
    text = re.sub(r"(?m)^(  checksum: ).*$", rf"\g<1>{checksum}", text)
    text = re.sub(r"(?m)^(catalog_release: ).*$", rf"\g<1>{release}", text)
    manifest.write_text(text, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--region", nargs="+", default=REGIONS, choices=REGIONS)
    parser.add_argument("--out", type=Path, default=RAW_DIR)
    parser.add_argument("--release", help="use this release instead of the pinned one")
    parser.add_argument(
        "--repin", action="store_true", help="write the release and new checksums to the manifests"
    )
    args = parser.parse_args()
    if args.release and not args.repin:
        parser.error("--release needs --repin: a build only accepts the pinned release")

    pending: dict[str, dict[str, dict[str, float]]] = {}
    sources: dict[str, dict[str, Any]] = {}
    for region in args.region:
        manifest = yaml.safe_load((MANIFESTS / f"manifest_{region.lower()}.yaml").read_text())
        (source,) = manifest["sources"]
        release = args.release or str(source["source_release"])
        target = args.out / f"{source['source_id']}_{release}.zip"
        sources[region] = {**source, "target": target}
        if (
            not args.repin
            and target.exists()
            and hashlib.sha256(target.read_bytes()).hexdigest() == source["checksum"]
        ):
            print(f"{region}: {target.name} already here and verified")
            continue
        pending.setdefault(release, {})[region] = manifest["bbox"]

    failed = False
    with httpx.Client(timeout=120) as client:
        for release, boxes in pending.items():
            files = place_files(client, release)
            if not files:
                print(
                    f"Overture release {release} is no longer published. Available: "
                    f"{', '.join(published_releases(client))}. Restore a kept extract into "
                    f"{args.out}, or choose a release with --release RELEASE --repin.",
                    file=sys.stderr,
                )
                return 1
            print(f"reading {', '.join(boxes)} from Overture {release} ...", flush=True)
            rows: dict[str, list[tuple[str, str]]] = {region: [] for region in boxes}
            with ThreadPoolExecutor(4) as pool:
                for part in pool.map(lambda f: _read_file(client, *f, boxes), files):
                    for region, found in part.items():
                        rows[region].extend(found)
            for region, found in rows.items():
                source = sources[region]
                checksum = write_extract(found, source["target"])
                size = source["target"].stat().st_size / 1e6
                print(f"{region}: {len(found):,} places, {size:.0f} MB, sha256 {checksum}")
                if args.repin:
                    repin(MANIFESTS / f"manifest_{region.lower()}.yaml", release, checksum)
                elif checksum != source["checksum"]:
                    source["target"].unlink()
                    print(f"{region}: does not match the pinned checksum", file=sys.stderr)
                    failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
