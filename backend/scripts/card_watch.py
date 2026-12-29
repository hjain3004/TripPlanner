"""Run the card-page watch with the operator's own signed-in ``firecrawl`` program.

    python -m scripts.card_watch --config ~/tripwise-ingestion-data/card-watch/config.yaml

This is the one place that starts that program. ``ingestion/`` itself may not start programs, so
the connection is made here and handed in.
"""

from __future__ import annotations

import argparse
import asyncio
import fcntl
import json
import subprocess
import sys
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from ingestion.card_watch import WatchConfig, run_watch
from ingestion.config_loaders import read_structured
from ingestion.contracts import FetchFailureKind
from ingestion.firecrawl_transport import FirecrawlScrapeRequest, FirecrawlTransportError

BUSY_EXIT_CODE = 75


def fetch_robots(domain: str) -> str:
    """A site's robots.txt through the system's curl, which knows this Mac's certificates."""
    done = subprocess.run(  # noqa: S603 - fixed program and options, no shell
        ["/usr/bin/curl", "-sSfL", "--proto", "=https", "--proto-redir", "=https"]
        + ["--max-time", "30", "--max-filesize", "1000000"]
        + ["-A", "Mozilla/5.0 (compatible; Tripwise-FinancialIngestion/1.0)"]
        + [f"https://{domain}/robots.txt"],
        capture_output=True,
        check=False,
    )
    if done.returncode != 0:
        raise OSError(f"curl exit {done.returncode}")
    return done.stdout.decode("utf-8", errors="replace")


class FirecrawlCli:
    """The operator's own signed-in ``firecrawl`` program, so no key is read, stored or passed on.

    The program cannot switch document parsing off per request, so this transport serves only HTML
    page requests; the acquisition policy already refuses PDF targets on this route.
    """

    def __init__(self, *, executable: Path) -> None:
        self._executable = executable

    async def scrape(self, scrape_request: FirecrawlScrapeRequest) -> Mapping[str, Any]:
        if scrape_request.json_extraction is not None or scrape_request.url.lower().endswith(
            ".pdf"
        ):
            raise FirecrawlTransportError(
                FetchFailureKind.POLICY_BLOCKED, "the firecrawl program fetches HTML pages only"
            )
        page = await self._run(
            # A second format is what makes the program print the page's metadata as well.
            ["scrape", scrape_request.url, "--format", "rawHtml,links", "--json"]
            + ["--proxy", scrape_request.proxy, "--max-age", str(scrape_request.max_age_ms)],
            timeout_seconds=scrape_request.timeout_seconds,
            max_bytes=scrape_request.max_response_bytes,
        )
        page.pop("links", None)
        return {"success": True, "data": page}

    async def list_links(self, url: str, *, timeout_seconds: float = 120) -> tuple[str, ...]:
        """One-credit site listing: the page addresses Firecrawl knows for ``url``."""
        answer = await self._run(
            ["map", url, "--search", "credit card", "--limit", "1000", "--json"],
            timeout_seconds=timeout_seconds,
            max_bytes=20_000_000,
        )
        data = answer.get("data", answer)
        links = data.get("links", []) if isinstance(data, dict) else []
        found = (item.get("url") if isinstance(item, dict) else item for item in links)
        return tuple(item for item in found if isinstance(item, str))

    async def _run(
        self, arguments: list[str], *, timeout_seconds: float, max_bytes: int
    ) -> dict[str, Any]:
        with tempfile.TemporaryDirectory(prefix="tripwise-firecrawl-") as scratch:
            out = Path(scratch) / "answer.json"
            process = await asyncio.create_subprocess_exec(
                str(self._executable),
                *arguments,
                "-o",
                str(out),
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
                cwd=scratch,
            )
            try:
                code = await asyncio.wait_for(process.wait(), timeout_seconds + 15)
            except TimeoutError as error:
                process.kill()
                await process.wait()
                raise FirecrawlTransportError(
                    FetchFailureKind.TIMEOUT, "the firecrawl program timed out", retryable=True
                ) from error
            if code != 0 or not out.exists():
                raise FirecrawlTransportError(
                    FetchFailureKind.UNEXPECTED_FAILURE, f"the firecrawl program failed ({code})"
                )
            if out.stat().st_size > max_bytes:
                raise FirecrawlTransportError(
                    FetchFailureKind.INVALID_RESPONSE, "Firecrawl response exceeds byte bound"
                )
            try:
                answer = json.loads(out.read_bytes())
            except (UnicodeDecodeError, json.JSONDecodeError) as error:
                raise FirecrawlTransportError(
                    FetchFailureKind.INVALID_RESPONSE, "Firecrawl returned malformed JSON"
                ) from error
        if not isinstance(answer, dict):
            raise FirecrawlTransportError(
                FetchFailureKind.INVALID_RESPONSE, "Firecrawl returned a non-object response"
            )
        return answer


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m scripts.card_watch")
    parser.add_argument("--config", required=True)
    args = parser.parse_args(argv)
    try:
        config = WatchConfig.model_validate(read_structured(Path(args.config).expanduser()))
        config.data_dir.mkdir(parents=True, exist_ok=True)
        with (config.data_dir / "card-watch.lock").open("w") as lock:
            try:
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                print("busy: another run is still going", file=sys.stderr)
                return BUSY_EXIT_CODE
            summary = run_watch(
                config,
                source=FirecrawlCli(executable=config.firecrawl_cli),
                fetch_robots=fetch_robots,
            )
    except ValueError as error:
        print(f"refused: {error}", file=sys.stderr)
        return 2
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
