"""An expired unsaved planning session cannot be used through workspace endpoints."""
from datetime import timedelta
from pathlib import Path

import pytest

import api.post_plan as post_plan
from api.main import app
from evals.a4_support import csrf
from evals.test_cp4_execution_paths import _plan_and_workspace


def test_expired_workspace_reads_do_not_bypass_session_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    try:
        client, _store, session = _plan_and_workspace(tmp_path, monkeypatch)
        now = post_plan.now_utc()
        monkeypatch.setattr(post_plan, "now_utc", lambda: now + timedelta(days=60))
        for suffix in ("hotel-selection", "flight-selection"):
            response = client.get(f"/planning/sessions/{session['id']}/{suffix}")
            assert response.status_code == 410, (suffix, response.status_code, response.text)
        response = client.post(
            f"/planning/sessions/{session['id']}/workspace/revisions",
            headers=csrf(client),
            json={"client_event_id": "expired-save", "expected_workspace_version": 1},
        )
        assert response.status_code == 410
        response = client.post(
            f"/planning/sessions/{session['id']}/actions",
            headers=csrf(client),
            json={"client_event_id": "expired-action", "expected_session_version": 1,
                  "expected_workspace_version": 1, "text": "make the day lighter"},
        )
        assert response.status_code == 410
        assert client.get("/planning/sessions").status_code == 200
    finally:
        app.dependency_overrides.clear()
