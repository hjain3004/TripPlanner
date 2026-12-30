"""Download the terms PDFs that the saved card pages link to. Free, slow and private.

    python -m scripts.card_documents --config WATCH.yaml --policies POLICIES.yaml --home DIR

Only sites with a recorded permission for ``tnc_pdf`` in ``POLICIES.yaml`` are contacted, each with
the pause its record asks for. See ``ingestion/card_documents.py``.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

import yaml

from ingestion.card_documents import Document, Download, choose, collect
from ingestion.card_watch import WatchConfig, saved_pages
from ingestion.config_loaders import read_structured
from ingestion.contracts import SourcePolicyRecord
from ingestion.reading_pack import private_output

USER_AGENT = "Mozilla/5.0 (compatible; Tripwise-FinancialIngestion/1.0)"


def fetch(url: str, max_bytes: int) -> Download:
    """One plain request through the system's curl, under the project's own name."""
    with tempfile.TemporaryDirectory(prefix="tripwise-terms-") as scratch:
        body = Path(scratch) / "body"
        done = subprocess.run(  # noqa: S603 - fixed program and options, no shell
            ["/usr/bin/curl", "-sSL", "--globoff", "--max-redirs", "3"]
            + ["--proto", "=https", "--proto-redir", "=https", "--max-time", "90"]
            + ["--max-filesize", str(max_bytes), "-A", USER_AGENT, "-o", str(body)]
            + ["-w", "%{http_code} %{url_effective}", "--", url],
            capture_output=True,
            check=False,
        )
        code, _, final_url = done.stdout.decode("utf-8", errors="replace").partition(" ")
        whole = done.returncode == 0 and body.exists() and body.stat().st_size <= max_bytes
        status = int(code) if code.isdigit() else 0
        if status == 200 and not whole:
            status = 0  # too large, or cut off
        return Download(status, final_url, body.read_bytes() if whole else b"")


def allowed_sites(policies: Path) -> dict[str, int]:
    records = map(SourcePolicyRecord.model_validate, yaml.safe_load(policies.read_text("utf-8")))
    return {
        record.domain: record.minimum_delay_seconds
        for record in records
        if "tnc_pdf" in record.allowed_page_classes
        and record.automated_access_permitted
        and not record.manual_only
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m scripts.card_documents")
    for name in ("--config", "--policies", "--home"):
        parser.add_argument(name, type=Path, required=True)
    parser.add_argument("--list", action="store_true", help="show the choice; fetch nothing")
    args = parser.parse_args(argv)
    try:
        home = private_output(str(args.home))
        config = WatchConfig.model_validate(read_structured(args.config.expanduser()))
        sites = allowed_sites(args.policies.expanduser())
        wanted: dict[str, list[Document]] = {}
        for bank, pages in saved_pages(config).items():
            wanted[bank] = [d for d in choose(pages) if urlsplit(d.url).hostname in sites]
        if args.list:
            print(json.dumps({b: [d.url for d in docs] for b, docs in wanted.items()}, indent=2))
            return 0
        done = collect(
            wanted,
            home=home,
            fetch=fetch,
            now=lambda: datetime.now(UTC),
            pause=max(sites.values(), default=30),
        )
    except (ValueError, OSError) as error:
        print(f"refused: {error}", file=sys.stderr)
        return 2
    print(json.dumps(done.__dict__, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
