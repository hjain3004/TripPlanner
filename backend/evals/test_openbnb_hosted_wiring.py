"""Read-only authorization checks for hosted rental wiring."""

from api.runtime_config import flagged_live_providers
from gateway.travel.adapters.openbnb.registry import openbnb_allowed


def test_only_explicit_account_is_allowed_and_kill_switch_wins():
    env = {"TRIPWISE_OPENBNB_ENABLED": "1", "TRIPWISE_OPENBNB_USER_IDS": "alice,bob"}
    assert openbnb_allowed("alice", env)
    assert not openbnb_allowed("mallory", env)
    assert not openbnb_allowed(None, env)
    assert not openbnb_allowed("alice", {**env, "TRIPWISE_OPENBNB_KILL_SWITCH": "1"})
    assert not openbnb_allowed("alice", {**env, "TRIPWISE_OPENBNB_USER_IDS": ""})


def test_production_live_guard_recognizes_openbnb():
    assert "openbnb" in flagged_live_providers({"TRIPWISE_OPENBNB_ENABLED": "1"})
    assert "openbnb" not in flagged_live_providers(
        {"TRIPWISE_OPENBNB_ENABLED": "1", "TRIPWISE_OPENBNB_KILL_SWITCH": "1"}
    )


def test_allowed_local_account_builds_without_explicit_data_dir(monkeypatch, tmp_path):
    from datetime import UTC, datetime

    import api.confirmed_planning as module
    from evals.test_gateway_pipeline_wiring import _seeded_kb
    from gateway.travel.adapters.openbnb.hosted_oauth import OpenBnBTokenStore

    monkeypatch.setenv("TRIPWISE_GATEWAY_LIVE_ENABLED", "1")
    monkeypatch.setenv("TRIPWISE_OPENBNB_ENABLED", "1")
    monkeypatch.setenv("TRIPWISE_OPENBNB_USER_IDS", "alice")
    monkeypatch.delenv("TRIPWISE_DATA_DIR", raising=False)
    monkeypatch.setattr(module, "__file__", str(tmp_path / "api" / "confirmed_planning.py"))
    monkeypatch.setattr(OpenBnBTokenStore, "load", lambda self: object())
    service = module.build_travel_service(
        _seeded_kb(tmp_path / "seed"), plan_id="a", user_id="alice", now=lambda: datetime.now(UTC)
    )
    assert "openbnb" in service.adapters
    adapter = service.adapters["openbnb"]
    assert adapter._budget._calls_per_plan == 1  # type: ignore[attr-defined]
    assert adapter._budget._total_ceiling == 100  # type: ignore[attr-defined]


def test_ledger_initialization_failure_still_builds_sample_service(monkeypatch, tmp_path):
    from datetime import UTC, datetime

    import api.confirmed_planning as module
    from evals.test_gateway_pipeline_wiring import _seeded_kb
    from gateway.travel.adapters.openbnb.budget import OpenBnBCallBudget
    from gateway.travel.adapters.openbnb.hosted_oauth import OpenBnBTokenStore

    monkeypatch.setenv("TRIPWISE_GATEWAY_LIVE_ENABLED", "1")
    monkeypatch.setenv("TRIPWISE_OPENBNB_ENABLED", "1")
    monkeypatch.setenv("TRIPWISE_OPENBNB_USER_IDS", "alice")
    monkeypatch.setenv("TRIPWISE_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(OpenBnBTokenStore, "load", lambda self: object())

    def fail(*args, **kwargs):
        raise OSError("simulated ledger failure")

    monkeypatch.setattr(OpenBnBCallBudget, "__init__", fail)
    service = module.build_travel_service(
        _seeded_kb(tmp_path / "seed"), plan_id="a", user_id="alice", now=lambda: datetime.now(UTC)
    )
    assert "openbnb" not in service.adapters and "sample_travel_adapter" in service.adapters
