"""Award seats seen earlier, on a signed-in confirmed trip. Invented rows, no provider calls."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from core.loyalty.catalog_loader import load_bank_transfer_rates
from evals.test_gateway_pipeline_wiring import _fixture_factories, _itinerary, _seeded_kb, _spec
from gateway.travel.adapters.seats_aero.adapter import SeatsAeroAdapter
from gateway.travel.errors import TravelGatewayError
from gateway.travel.live_orchestrator import GatewayProviderFactories
from gateway.travel.mcp_readonly import McpCallBudget, RawMcpToolResponse

NOW = datetime(2026, 12, 1, tzinfo=UTC)
CASH_FLAGS = ("TRIPWISE_KIWI_LIVE_ENABLED", "TRIPWISE_TRIVAGO_LIVE_ENABLED")
AWARD_FLAG = "TRIPWISE_SEATS_AERO_LIVE_ENABLED"


def _row(ref: str, program: str, miles: int, **over: Any) -> dict[str, Any]:
    return {
        "flight_ref": ref,
        "origin": "DEL",
        "destination": "SIN",
        "cabin": "economy",
        "departs_at": "2026-12-27 09:00",
        "stops": 1,
        "miles_price": miles,
        "mileage_program": program,
        "operating_carriers": ["AI"],
        "taxes": "$20.00 USD",
        "minutes_old": 120,
        "remaining_seats": 3,
        **over,
    }


ROWS = [
    _row("inventedA", "united", 41000),
    _row("inventedB", "aeroplan", 33000, stops=0),
    _row("inventedC", "singapore", 36000, taxes=None),
    _row("inventedD", "united", 9000, departs_at="2026-12-28 09:00"),
    _row("inventedE", "united", 8000, cabin="business"),
]


class _Transport:
    def __init__(self, rows: list[dict[str, Any]] | None = None, fail: str | None = None) -> None:
        self.rows, self.fail = rows, fail
        self.details: str | None = None
        self.calls: list[dict[str, Any]] = []

    async def call_tool(self, tool_name: str, arguments: dict[str, Any]) -> RawMcpToolResponse:
        self.calls.append(arguments)
        if self.fail == "hangs":
            await asyncio.sleep(60)
        if self.fail is not None:
            raise TravelGatewayError(self.fail, "simulated")  # type: ignore[arg-type]
        if tool_name == "get_flight_details" and self.details is not None:
            return RawMcpToolResponse(
                provider_id="seats_aero", tool_name=tool_name, text_blocks=[self.details]
            )
        return RawMcpToolResponse(
            provider_id="seats_aero",
            tool_name=tool_name,
            text_blocks=["\n".join(json.dumps(row) for row in self.rows or [])],
        )


def _plan(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    transport: _Transport,
    *,
    flags: tuple[str, ...] = ("TRIPWISE_GATEWAY_LIVE_ENABLED", *CASH_FLAGS, AWARD_FLAG),
    now: datetime = NOW,
    balances: dict[str, int] | None = None,
) -> tuple[TestClient, dict[str, Any], dict[str, Any]]:
    """Interview, confirm and finish one real job with saved-answer transports."""
    import api.confirmed_planning as planning_api
    import api.main as api_main
    import evals.a4_support as support
    from core.models import UserWallet

    tmp_path.mkdir(parents=True, exist_ok=True)
    for name in flags:
        monkeypatch.setenv(name, "1")
    for name in {"TRIPWISE_GATEWAY_LIVE_ENABLED", *CASH_FLAGS, AWARD_FLAG} - set(flags):
        monkeypatch.delenv(name, raising=False)
    kb = _seeded_kb(tmp_path, with_live_award_edges=True)
    cash = _fixture_factories(tmp_path)
    factories = GatewayProviderFactories(
        kiwi=cash.kiwi,
        trivago=cash.trivago,
        seats_aero=lambda pid, clock, enabled, _db: SeatsAeroAdapter(
            transport=transport,
            budget=McpCallBudget(tmp_path / "awards.sqlite", provider_id="seats_aero"),
            plan_id=pid,
            now=clock,
            live_enabled=enabled,
        ),
    )
    builder = _REAL_BUILDER or planning_api.build_travel_service

    def replay(
        kb: object, *, plan_id: str, now: object, country: str = "IN", user_id: str | None = None
    ) -> object:
        return builder(
            kb,
            plan_id=plan_id,
            now=lambda: instant,
            country=country,
            user_id=user_id,
            gateway_factories=factories,
            gateway_budget_db_path=tmp_path / "budget.sqlite",
        )

    instant = now
    monkeypatch.setattr(planning_api, "build_travel_service", replay)
    monkeypatch.setattr(api_main, "get_kb", lambda: kb)
    monkeypatch.setattr(
        support, "_spec", lambda wallet: _spec().model_copy(update={"wallet": wallet})
    )
    monkeypatch.setattr(support, "_itinerary", _itinerary)
    answers = [dict(row) for row in support.INTERVIEW_PAYLOADS]
    answers[0].update(start_date="2026-12-27", end_date="2026-12-30", travelers=1)
    answers[1]["adults"] = 1
    answers[2]["budget_minor"] = 50_000_000
    answers[3].update(max_stops=None, cabin="economy")
    answers[6]["interests"] = ["nature", "food"]
    monkeypatch.setattr(support, "INTERVIEW_PAYLOADS", answers)
    kit = support.PlanningKit(monkeypatch, tmp_path)
    client, _ = support.signed_in_client(tmp_path)
    # Enough points to reach these programs, so transfer advice could change if it were wired.
    added = client.post(
        "/account/wallet",
        headers=support.csrf(client),
        json={
            "card_id": "hdfc-infinia",
            "nickname": "Main",
            "points_balances": balances or {"voyager-prime": 900_000},
        },
    )
    assert added.status_code == 201, added.text
    wallet = UserWallet(**client.get("/account/wallet/projection").json())
    session, job = support.finished_plan(client, kit, wallet=wallet)
    return client, session, job["report"]


def _builder() -> Any:
    import api.confirmed_planning as planning_api

    return planning_api.build_travel_service


_REAL_BUILDER = _builder()

# Different on every run, or the note itself.
_VOLATILE = {"trace_id"}


def _without_award_note(report: dict[str, Any]) -> dict[str, Any]:
    clean = {key: value for key, value in report.items() if key not in _VOLATILE}
    inventory = dict(clean["travel_inventory"])
    inventory.pop("award_sightings", None)
    inventory["diagnostics"] = [
        row for row in inventory["diagnostics"] if row["provider_id"] != "seats_aero"
    ]
    inventory["limitations"] = [
        row for row in inventory["limitations"] if not row.startswith(("Award seats", "No award"))
    ]
    clean["travel_inventory"] = inventory
    return clean


def test_seen_award_seats_reach_the_plan_without_touching_money_or_transfer_advice(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    off = _Transport(ROWS)
    _, _, plain = _plan(
        monkeypatch, tmp_path / "off", off, flags=("TRIPWISE_GATEWAY_LIVE_ENABLED", *CASH_FLAGS)
    )
    transport = _Transport(ROWS)
    _, _, report = _plan(monkeypatch, tmp_path / "on", transport)

    # One search, then one question about the waits of the cheapest award that changes planes.
    assert off.calls == [] and len(transport.calls) == 2
    assert transport.calls[1] == {"flight_ref": "inventedC", "seats": 1}
    assert "award_sightings" not in plain["travel_inventory"]
    rows = report["travel_inventory"]["award_sightings"]
    # Cheapest first; the other date and the other cabin are left out.
    assert [(row["program_id"], row["points_total"]) for row in rows] == [
        ("aeroplan", 33000),
        ("singapore", 36000),
        ("united", 41000),
    ]
    first = rows[0]
    assert first["seats_seen"] == 3 and first["stops"] == 0 and first["cabin"] == "economy"
    assert first["status"] == "cached" and first["needs_verification"] is True
    seen = datetime.fromisoformat(first["last_seen_at"])
    assert seen == NOW - timedelta(minutes=120)
    # Taxes the source left out stay unknown rather than reading as free.
    assert rows[1]["fees_minor"] is None and rows[0]["fees_minor"] == 2000
    assert report["travel_inventory"]["reference_only_awards"] is True
    assert plain["transfer_advice"] is not None
    # Budget, card strategy and transfer advice are exactly those of a plan with no award search.
    assert _without_award_note(report) == _without_award_note(plain)


@pytest.mark.parametrize(
    "extra_env",
    [
        {},
        {
            "TRIPWISE_GATEWAY_LIVE_ENABLED": "1",
            AWARD_FLAG: "1",
            "TRIPWISE_GATEWAY_KILL_SWITCH": "1",
        },
        {
            "TRIPWISE_GATEWAY_LIVE_ENABLED": "1",
            AWARD_FLAG: "1",
            "TRIPWISE_SEATS_AERO_KILL_SWITCH": "1",
        },
    ],
)
def test_switched_off_never_searches_and_adds_nothing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, extra_env: dict[str, str]
) -> None:
    from gateway.travel.product import TravelInventorySummary

    for name, value in extra_env.items():
        monkeypatch.setenv(name, value)
    transport = _Transport(ROWS)
    _, _, report = _plan(monkeypatch, tmp_path, transport, flags=tuple(extra_env))

    assert transport.calls == []
    text = json.dumps(report["travel_inventory"])
    assert "award_" not in text.replace("reference_only_awards", "")
    assert report["travel_inventory"]["limitations"] == [
        "Award guidance remains seed-backed reference only; verify availability before transfer."
    ]
    # The new field leaves no trace in the serialized form while empty.
    assert "award_sightings" not in TravelInventorySummary().model_dump_json()


@pytest.mark.parametrize(
    ("transport", "calls", "says"),
    [
        (_Transport(fail="rate_limited"), 1, "could not be checked"),
        (_Transport(fail="hangs"), 1, "could not be checked"),
        (_Transport([]), 2, "No award seats were seen"),
    ],
)
def test_a_failed_or_empty_award_search_leaves_the_cash_plan_alone(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, transport: _Transport, calls: int, says: str
) -> None:
    transport.calls.clear()
    monkeypatch.setattr("gateway.travel.service.AWARD_WAIT_S", 0.2)
    _, _, plain = _plan(
        monkeypatch,
        tmp_path / "off",
        _Transport(),
        flags=("TRIPWISE_GATEWAY_LIVE_ENABLED", *CASH_FLAGS),
    )
    _, _, report = _plan(monkeypatch, tmp_path / "on", transport)

    assert len(transport.calls) == calls
    assert "award_sightings" not in report["travel_inventory"]
    assert any(says in note for note in report["travel_inventory"]["limitations"])
    assert "simulated" not in json.dumps(report)
    assert _without_award_note(report) == _without_award_note(plain)


def test_a_trip_beyond_sixty_days_is_not_searched(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    transport = _Transport(ROWS)
    early = datetime(2026, 10, 1, tzinfo=UTC)
    _, _, report = _plan(monkeypatch, tmp_path, transport, now=early)

    assert transport.calls == []
    assert report["travel_inventory"]["flight"] is not None
    assert any("next 60 days" in note for note in report["travel_inventory"]["limitations"])


def test_saving_reopening_and_editing_keep_the_award_note_without_searching_again(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import evals.a4_support as support

    transport = _Transport(ROWS)
    client, session, report = _plan(monkeypatch, tmp_path, transport)
    seen = report["travel_inventory"]["award_sightings"]
    edited = client.post(
        f"/planning/sessions/{session['id']}/recompute",
        headers=support.csrf(client),
        json={
            "expected_inventory_revision": report["travel_inventory"]["inventory_revision"],
            "edit": {"op": "remove_item", "poi_id": "sg-hawker-maxwell", "day_index": 0},
        },
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["travel_inventory"]["award_sightings"] == seen
    saved = client.post(
        "/account/trips",
        headers=support.csrf(client),
        json={"session_id": session["id"], "client_event_id": "award-note-trip"},
    )
    assert saved.status_code == 201, saved.text
    reopened = client.get(f"/account/trips/{saved.json()['trip']['id']}/revisions/1")
    assert reopened.status_code == 200, reopened.text
    assert reopened.json()["report"]["travel_inventory"]["award_sightings"] == seen
    assert len(transport.calls) == 2


def test_a_refreshed_report_drops_seats_seen_for_another_date() -> None:
    from types import SimpleNamespace

    from agents.post_plan_execution import _keep_award_note
    from gateway.travel.contracts import FlightSearchRequest, TravelerMix
    from gateway.travel.product import AwardSeatSighting, TravelInventorySummary

    row = AwardSeatSighting(
        sighting_id="s",
        provider_id="seats_aero",
        program_id="united",
        program_name="United",
        origin="DEL",
        destination="SIN",
        depart_date=date(2026, 12, 27),
        cabin="economy",
        travelers=1,
        points_total=9000,
        last_seen_at=NOW,
        retrieved_at=NOW,
        status="cached",
    )
    before: Any = SimpleNamespace(travel_inventory=TravelInventorySummary(award_sightings=[row]))
    same = FlightSearchRequest(
        origin="DEL",
        destination="SIN",
        depart_date=date(2026, 12, 27),
        return_date=date(2026, 12, 30),
        travelers=TravelerMix(adults=1),
        cabin="economy",
        currency="INR",
    )
    moved = same.model_copy(update={"depart_date": date(2026, 12, 28)})

    assert _keep_award_note(before, TravelInventorySummary(), same).award_sightings == [row]
    dropped = _keep_award_note(before, TravelInventorySummary(), moved)
    assert dropped.award_sightings == []
    assert dropped.limitations == ["Award seats were not checked again after your change."]


def test_nearby_days_with_seats_are_named_when_the_day_has_none(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    rows = [
        _row(f"ref-{day}", "united", 41000, departs_at=f"{day} 09:00")
        for day in ("2026-12-29", "2027-01-02", "2026-12-24", "2026-12-26")
    ]
    transport = _Transport(rows)
    _, _, report = _plan(monkeypatch, tmp_path, transport)
    assert "award_sightings" not in report["travel_inventory"]
    (note,) = [n for n in report["travel_inventory"]["limitations"] if n.startswith("No award")]
    assert "24 December, 26 December, 29 December" in note
    assert len(transport.calls) == 2


def test_a_long_wait_between_flights_is_shown_on_that_award_only(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    transport = _Transport(ROWS)
    transport.details = json.dumps(
        {
            "flight": {"flight_ref": "inventedC"},
            "segments": [
                {
                    "origin": "DEL",
                    "destination": "BOM",
                    "departs_at": "2026-12-27 09:00",
                    "arrives_at": "2026-12-27 11:00",
                },
                {
                    "origin": "BOM",
                    "destination": "SIN",
                    "departs_at": "2026-12-27 16:20",
                    "arrives_at": "2026-12-28 00:30",
                },
            ],
        }
    )
    _, _, report = _plan(monkeypatch, tmp_path, transport)
    waits = {
        row["program_id"]: (row.get("long_layover_airport"), row.get("long_layover_minutes"))
        for row in report["travel_inventory"]["award_sightings"]
    }
    assert waits == {
        "aeroplan": (None, None),
        "singapore": ("BOM", 320),
        "united": (None, None),
    }


def _tied(ref: str, **over: Any) -> dict[str, Any]:
    return _row(ref, "aeroplan", 40000, **over)


def test_among_equal_points_the_easier_flight_comes_first_and_is_named(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    long_ones = [
        _tied(f"long{n}", flights=f"AI1{n}, SQ2{n}", duration_minutes=1200 + n) for n in range(8)
    ]
    nonstop = _tied(
        "nonstop",
        stops=0,
        flights="AI2115",
        departs_at="2026-12-27 03:40",
        arrives_at="2026-12-27 12:10",
        duration_minutes=360,
    )
    quick = _tied("quick", flights="AI2355, SQ709", duration_minutes=515)
    unknown = _tied("unknown", stops=None)
    transport = _Transport([*long_ones, unknown, quick, nonstop])
    transport.details = "not json"
    _, _, report = _plan(monkeypatch, tmp_path, transport)

    rows = report["travel_inventory"]["award_sightings"]
    assert [row.get("total_minutes") for row in rows] == [360, 515, 1200, 1201, 1202, 1203]
    assert rows[0]["flight_numbers"] == "AI2115"
    assert rows[0]["departs_local"] == "2026-12-27T03:40"
    assert rows[0]["arrives_local"] == "2026-12-27T12:10"
    # The one question about waits goes to the easiest connection, not a random one.
    assert transport.calls[1]["flight_ref"] == "quick"


def test_flight_details_the_source_left_out_or_garbled_stay_out(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    garbled = _row(
        "garbled", "lifemiles", 29000, stops=0, arrives_at="soon", duration_minutes="long"
    )
    _, _, report = _plan(monkeypatch, tmp_path, _Transport([garbled]))
    (row,) = report["travel_inventory"]["award_sightings"]
    assert row["program_name"] == "LifeMiles"
    assert row["departs_local"] == "2026-12-27T09:00"
    assert not {"flight_numbers", "arrives_local", "total_minutes"} & set(row)


def _atlas_rates_that_end(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """The shipped list, with Atlas at the 1 to 2 rate Axis ended on 31 December 2026."""
    shipped = load_bank_transfer_rates()
    others = [edge for edge in shipped.transfer_edges if edge.from_id != "axis-atlas"]
    ending = [
        edge.model_copy(
            update={
                "id": f"ended-{edge.id}",
                "ratio_from": 1,
                "ratio_to": 2,
                "first_day": None,
                "last_day": date(2026, 12, 31),
            }
        )
        for edge in shipped.transfer_edges
        if edge.from_id == "axis-atlas"
        and edge.to_id in {"krisflyer", "aeroplan", "united-mileageplus"}
    ]
    path = tmp_path / "bank_transfer_rates.yaml"
    path.write_text(
        shipped.model_copy(update={"transfer_edges": [*others, *ending]}).model_dump_json(),
        encoding="utf-8",
    )
    monkeypatch.setattr("core.loyalty.catalog_loader.BANK_RATES_PATH", path)


def test_each_seat_says_which_of_the_travelers_points_can_reach_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from gateway.travel import product
    from gateway.travel.product import TravelInventorySummary, refresh_inventory_freshness

    # Reading a finished plan drops rates that have ended by the real clock. Read it on the
    # day it was planned, so this does not start failing once 31 December 2026 has passed.
    monkeypatch.setattr(
        product,
        "refresh_inventory_freshness",
        lambda inventory, *, now=None: refresh_inventory_freshness(inventory, now=NOW),
    )
    _atlas_rates_that_end(monkeypatch, tmp_path)
    held = {"hdfc-infinia": 36_000, "axis-atlas": 10_000}
    _, _, report = _plan(monkeypatch, tmp_path, _Transport(ROWS), balances=held)
    rows = {row["program_id"]: row for row in report["travel_inventory"]["award_sightings"]}
    # The source calls KrisFlyer "singapore". The Atlas rate is 1 to 2 and has a last day.
    assert rows["singapore"]["program_name"] == "KrisFlyer"
    infinia, atlas = rows["singapore"]["point_routes"]
    assert (infinia["source_id"], infinia["points_needed"], infinia["enough"]) == (
        "hdfc-infinia",
        36_000,
        True,
    )
    assert (atlas["source_id"], atlas["points_needed"], atlas["enough"]) == (
        "axis-atlas",
        18_000,
        False,
    )
    assert atlas["rate_last_day"] == "2026-12-31"
    assert all(mark["needs_verification"] for r in (infinia, atlas) for mark in r["provenance"])
    # Two Infinia points make one mile with these, and one Atlas mile makes two.
    for program, atlas_needs, infinia_needs in (
        ("united", 20_500, 82_000),
        ("aeroplan", 16_500, 66_000),
    ):
        routes = rows[program]["point_routes"]
        assert {route["source_id"]: route["points_needed"] for route in routes} == {
            "axis-atlas": atlas_needs,
            "hdfc-infinia": infinia_needs,
        }
    # Reopened after the rate ended, the old rate is gone and the other one stays.
    later = refresh_inventory_freshness(
        TravelInventorySummary.model_validate(report["travel_inventory"]),
        now=datetime(2027, 1, 1, 12, tzinfo=UTC),
    )
    (kept,) = [row for row in later.award_sightings if row.program_id == "singapore"]
    assert [route.source_id for route in kept.point_routes or []] == ["hdfc-infinia"]


def test_a_seat_the_traveler_can_reach_is_not_pushed_out_by_cheaper_ones(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Infinia points cannot move to Alaska.
    cheap = [_row(f"cheap{n}", "alaska", 20_000 + n, stops=0) for n in range(8)]
    rows = [*cheap, _row("reach", "singapore", 50_000, stops=0)]
    _, _, report = _plan(monkeypatch, tmp_path, _Transport(rows), balances={"hdfc-infinia": 60_000})
    shown = report["travel_inventory"]["award_sightings"]
    assert len(shown) == 6
    assert [row["points_total"] for row in shown[:3]] == [50_000, 20_000, 20_001]
