"""A change asked for in words does what it says when it is applied."""

from __future__ import annotations

from pathlib import Path

import pytest

from evals.test_cp4_execution_paths import (
    _clear_overrides,  # noqa: F401 - autouse fixture
    _plan_and_workspace,
    _propose_and_approve,
    _session,
    _workspace,
    csrf,
)


def _stops(workspace: dict[str, object]) -> list[list[str]]:
    report = workspace["report"]
    return [[i["poi_id"] for i in d["items"]] for d in report["itinerary"]["days"]]  # type: ignore[index]


def test_a_more_relaxed_day_has_fewer_stops_and_leaves_other_days_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _store, session = _plan_and_workspace(tmp_path, monkeypatch)
    sid = str(session["id"])
    before = _workspace(client, sid)
    asked = client.post(  # type: ignore[attr-defined]
        f"/planning/sessions/{sid}/actions",
        headers=csrf(client),  # type: ignore[arg-type]
        json={
            "client_event_id": "ask",
            "expected_session_version": _session(client, sid)["version"],
            "expected_workspace_version": before["version"],
            "text": "Make day 1 more relaxed",
        },
    )
    assert asked.status_code == 200, asked.text
    assert _stops(_workspace(client, sid)) == _stops(before)  # asking changes nothing

    _propose_and_approve(client, sid, asked.json()["action"], event="relax")
    after = _stops(_workspace(client, sid))
    assert 0 < len(after[0]) < len(_stops(before)[0])
    assert after[1:] == _stops(before)[1:]
