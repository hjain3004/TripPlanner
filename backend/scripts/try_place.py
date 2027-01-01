"""Plan a real trip to any place, through the same API the app uses, and print what came back.

    make try-place PLACE="Timbuktu"
    python -m scripts.try_place Kyoto Cusco --from Delhi

Live flight and hotel prices, real sights, no AI model and no cost. The ten cities that were
prepared by hand are refused: they would say nothing about the rest of the world.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from datetime import date, timedelta
from typing import Any

from gateway.catalog.regions import NO_PREPARED_CITIES

LONGEST_WAIT_S = 240
LIVE = (
    "TRIPWISE_GATEWAY_LIVE_ENABLED",
    "TRIPWISE_KIWI_LIVE_ENABLED",
    "TRIPWISE_TRIVAGO_LIVE_ENABLED",
)


def _price(quote: dict[str, Any]) -> str:
    return f"{quote['source_amount_minor'] / 100:,.0f} {quote['source_currency']}"


def _title(quote: dict[str, Any]) -> str:
    legs = quote.get("flight_segments") or []
    if quote["domain"] == "flight" and legs:
        return " - ".join([legs[0]["origin"], *(leg["destination"] for leg in legs)])
    return quote.get("property_name") or quote["provider_id"]


def _describe(report: dict[str, Any]) -> list[str]:
    lines: list[str] = []
    for day in report["itinerary"]["days"]:
        stops = [item["name"] or item["poi_id"] for item in day["items"]]
        lines.append(f"  {day['date']}  {', '.join(stops)}")
    found = report.get("travel_inventory") or {}
    for kind in ("flight", "hotel"):
        chosen = found.get(kind)
        name = f"{_title(chosen)}, {_price(chosen)}" if chosen else "none"
        others = sum(1 for quote in found.get("alternatives", []) if quote["domain"] == kind)
        lines.append(f"  {kind}: {name} ({others} others to choose from)")
    lines += [f"  note: {note}" for note in [*report["assumptions"], *report["caveats"]]]
    return lines


def plan(place: str, origin: str, start: date, nights: int) -> tuple[bool, list[str]]:
    from fastapi.testclient import TestClient

    from api.main import app

    request = f"{origin} to {place}, {start} to {start + timedelta(days=nights)}, 2 travelers"
    with TestClient(app) as client:
        created = client.post("/plan", json={"raw_request": request})
        if created.status_code != 202:
            return False, [f"  refused: {created.text}"]
        address = f"/plan/{created.json()['job_id']}"
        until = time.monotonic() + LONGEST_WAIT_S
        while time.monotonic() < until:
            job = client.get(address).json()
            if job["status"] not in {"queued", "running"}:
                break
            time.sleep(0.3)
    if job["report"] is None:
        return False, [f"  {job['status']}: {job['unresolved'] or job['error']}"]
    return True, _describe(job["report"])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("places", nargs="+", help="any town, island or region")
    parser.add_argument("--from", dest="origin", default="Delhi")
    parser.add_argument("--start", type=date.fromisoformat, default=None)
    parser.add_argument("--nights", type=int, default=4)
    args = parser.parse_args(argv)
    os.environ[NO_PREPARED_CITIES] = "1"
    os.environ["TRIPWISE_LLM_PROVIDER"] = "deterministic"
    for switch in LIVE:
        os.environ.setdefault(switch, "1")
    start = args.start or date.today() + timedelta(days=60)
    worked = True
    for place in args.places:
        began = time.monotonic()
        good, lines = plan(place, args.origin, start, args.nights)
        worked = worked and good
        print(f"{args.origin} to {place}: {time.monotonic() - began:.0f} seconds")
        print("\n".join(lines) + "\n")
    return 0 if worked else 1


if __name__ == "__main__":
    sys.exit(main())
