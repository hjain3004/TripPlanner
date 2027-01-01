"""Offline tests for the owner-run live test tool and durable spend ledger path."""

from __future__ import annotations

import gzip
import http.server
import json
import os
import stat
import subprocess
import threading
from pathlib import Path
from typing import Any

import httpx
import pytest

from agents.llm_budget import LLMSpendLedger, UsageCounts, spend_ledger_path
from scripts import ai_live_test

FAKE_KEY = "synthetic-test-key-000000"


def _vienna_catalog_root() -> Path | None:
    candidate = Path(
        "/Users/himanshu_jain/TripPlanner/.worktrees/journey-openings/backend/catalogs"
    )
    if (candidate / "active_vie-core.json").exists():
        return candidate
    return None


def _mock_reply(model: str, text: str = "{}", *, status: int = 200) -> httpx.Response:
    if status != 200:
        return httpx.Response(status, json={"error": {"message": f"http {status}"}})
    return httpx.Response(
        200,
        json={
            "id": "msg_test",
            "model": model,
            "stop_reason": "end_turn",
            "usage": {"input_tokens": 120, "output_tokens": 45},
            "content": [{"type": "text", "text": text}],
        },
    )


def _catalog_root_or_skip() -> Path:
    root = _vienna_catalog_root()
    if root is None:
        pytest.skip(
            "regional catalog artifacts (backend/catalogs/active_*-core.json) are not provisioned"
        )
    return root


def _base_env(tmp_path: Path, **extra: str) -> dict[str, str]:
    env = {"HOME": str(tmp_path)}
    env.update(extra)
    return env


def test_spend_record_is_not_in_tmp(tmp_path: Path) -> None:
    home = tmp_path / "home"
    path = spend_ledger_path({"HOME": str(home)})
    assert path == home / ".tripwise" / "llm_spend.sqlite3"
    # On Linux CI pytest's tmp_path itself lives under /tmp, so check the default path
    # stays under HOME/.tripwise rather than switching to a temp directory.
    assert path.relative_to(home) == Path(".tripwise/llm_spend.sqlite3")
    assert path.parent.is_dir()
    mode = stat.S_IMODE(path.parent.stat().st_mode)
    assert mode == 0o700

    custom = tmp_path / "data"
    custom_path = spend_ledger_path({"HOME": str(home), "TRIPWISE_DATA_DIR": str(custom)})
    assert custom_path == custom / "llm_spend.sqlite3"
    assert custom.is_dir()


def test_rehearsal_needs_no_key_and_no_network(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _catalog_root_or_skip()
    code = ai_live_test.main(
        ["--catalog-root", str(root)],
        env=_base_env(tmp_path),
    )
    assert code == 0
    out = capsys.readouterr().out
    assert "rehearsal" in out.lower()
    assert "20" in out
    assert "$" in out
    assert "no flight or hotel" in out.lower()


def test_live_refuses_without_the_confirmation(tmp_path: Path) -> None:
    root = _catalog_root_or_skip()
    called = 0

    def transport(req: httpx.Request) -> httpx.Response:
        nonlocal called
        called += 1
        return _mock_reply("claude-haiku-5-5")

    client = httpx.Client(transport=httpx.MockTransport(transport))
    # Missing confirmation
    code = ai_live_test.main(
        ["--live", "--catalog-root", str(root)],
        env=_base_env(tmp_path, ANTHROPIC_API_KEY=FAKE_KEY),
        http_client=client,
    )
    assert code != 0
    assert called == 0

    # Missing key
    code = ai_live_test.main(
        ["--live", "--catalog-root", str(root)],
        env=_base_env(tmp_path, TRIPWISE_AI_LIVE_TEST_CONFIRMED="1"),
        http_client=client,
    )
    assert code != 0
    assert called == 0

    # Kill switch enabled
    code = ai_live_test.main(
        ["--live", "--catalog-root", str(root)],
        env=_base_env(
            tmp_path,
            TRIPWISE_AI_LIVE_TEST_CONFIRMED="1",
            ANTHROPIC_API_KEY=FAKE_KEY,
            TRIPWISE_LLM_KILL_SWITCH="1",
        ),
        http_client=client,
    )
    assert code != 0
    assert called == 0


def test_never_more_than_twenty_requests(tmp_path: Path) -> None:
    root = _catalog_root_or_skip()
    requests: list[httpx.Request] = []

    def bad_transport(req: httpx.Request) -> httpx.Response:
        requests.append(req)
        return _mock_reply("claude-haiku-5-5", text="not json at all")

    client = httpx.Client(transport=httpx.MockTransport(bad_transport))
    ai_live_test.main(
        ["--live", "--catalog-root", str(root)],
        env=_base_env(
            tmp_path,
            TRIPWISE_AI_LIVE_TEST_CONFIRMED="1",
            ANTHROPIC_API_KEY=FAKE_KEY,
        ),
        http_client=client,
    )
    assert len(requests) <= 20
    assert len(requests) >= 1


def test_limits_cannot_be_raised_by_settings() -> None:
    raised = ai_live_test.effective_caps(
        {
            "TRIPWISE_LLM_CAP_LIFETIME_MICRO_USD": "999999999",
            "TRIPWISE_LLM_CAP_PER_MONTH_MICRO_USD": "999999999",
            "TRIPWISE_LLM_CAP_PER_DAY_MICRO_USD": "999999999",
            "TRIPWISE_LLM_CAP_PER_PLAN_MICRO_USD": "999999999",
            "TRIPWISE_LLM_PAID_PLANS_PER_USER_PER_DAY": "999",
        }
    )
    assert raised.lifetime_micro_usd == 2_000_000
    assert raised.per_month_micro_usd == 2_000_000
    assert raised.per_day_micro_usd == 2_000_000
    assert raised.per_plan_micro_usd == 250_000

    lowered = ai_live_test.effective_caps(
        {
            "TRIPWISE_LLM_CAP_LIFETIME_MICRO_USD": "500000",
            "TRIPWISE_LLM_CAP_PER_PLAN_MICRO_USD": "100000",
        }
    )
    assert lowered.lifetime_micro_usd == 500_000
    assert lowered.per_plan_micro_usd == 100_000


def test_a_second_run_counts_the_first(tmp_path: Path) -> None:
    root = _catalog_root_or_skip()
    ledger_dir = tmp_path / ".tripwise" / "ai-live-test"
    ledger_dir.mkdir(parents=True, mode=0o700)
    caps = ai_live_test.effective_caps({})
    ledger = LLMSpendLedger(ledger_dir / "llm_spend.sqlite3", caps)
    for i in range(8):
        rid = ledger.reserve(
            plan_id=f"prior-run-{i}",
            user_id="owner",
            node="planner",
            model="claude-sonnet-5-6",
            amount_micro_usd=249_950,
        )
        ledger.settle(rid, UsageCounts(input_tokens=10, output_tokens=10), 249_950)

    requests: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        requests.append(req)
        return _mock_reply("claude-haiku-5-5")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    code = ai_live_test.main(
        ["--live", "--catalog-root", str(root)],
        env=_base_env(
            tmp_path,
            TRIPWISE_AI_LIVE_TEST_CONFIRMED="1",
            ANTHROPIC_API_KEY=FAKE_KEY,
        ),
        http_client=client,
    )
    assert code != 0
    assert requests == []


def test_a_missing_catalog_stops_before_any_request(tmp_path: Path) -> None:
    empty = tmp_path / "no_catalogs"
    empty.mkdir()
    requests: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        requests.append(req)
        return _mock_reply("claude-haiku-5-5")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    code = ai_live_test.main(
        ["--live", "--catalog-root", str(empty)],
        env=_base_env(
            tmp_path,
            TRIPWISE_AI_LIVE_TEST_CONFIRMED="1",
            ANTHROPIC_API_KEY=FAKE_KEY,
        ),
        http_client=client,
    )
    assert code != 0
    assert requests == []


def test_held_out_trips_are_refused(tmp_path: Path) -> None:
    held_out = next(
        t["id"]
        for t in ai_live_test.load_golden_trips()
        if t.get("split") == "held_out"
    )
    with pytest.raises(ValueError, match="held_out"):
        ai_live_test.validate_selected_trips([held_out])


def test_every_explanation_trip_has_a_priced_line() -> None:
    root = _catalog_root_or_skip()
    for trip_id in ai_live_test.EXPLANATION_TRIP_IDS:
        brief = ai_live_test.build_explanation_case(trip_id, root)
        assert brief is not None, f"{trip_id} produced no priced line to explain"
        assert brief.payments


def test_a_refused_key_stops_the_run(tmp_path: Path) -> None:
    root = _catalog_root_or_skip()
    requests: list[httpx.Request] = []

    def auth_fail(req: httpx.Request) -> httpx.Response:
        requests.append(req)
        return _mock_reply("claude-haiku-5-5", status=401)

    client = httpx.Client(transport=httpx.MockTransport(auth_fail))
    code = ai_live_test.main(
        ["--live", "--catalog-root", str(root)],
        env=_base_env(
            tmp_path,
            TRIPWISE_AI_LIVE_TEST_CONFIRMED="1",
            ANTHROPIC_API_KEY=FAKE_KEY,
        ),
        http_client=client,
    )
    assert code != 0
    assert len(requests) == 1


def test_reports_never_hold_the_key(tmp_path: Path) -> None:
    root = _catalog_root_or_skip()

    def auth_fail(req: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": {"message": f"bad key {FAKE_KEY}"}})

    client = httpx.Client(transport=httpx.MockTransport(auth_fail))
    ai_live_test.main(
        ["--live", "--catalog-root", str(root)],
        env=_base_env(
            tmp_path,
            TRIPWISE_AI_LIVE_TEST_CONFIRMED="1",
            ANTHROPIC_API_KEY=FAKE_KEY,
        ),
        http_client=client,
    )
    out_root = tmp_path / ".tripwise" / "ai-live-test"
    files = list(out_root.rglob("report.md")) + list(out_root.rglob("replies.json"))
    assert len(files) == 2
    for file in files:
        content = file.read_text()
        assert FAKE_KEY not in content
        assert "x-api-key" not in content.lower()
        assert "authorization" not in content.lower()


def _record(
    kind: str,
    *,
    effort: str = "low",
    usable: bool = True,
    passed: bool = True,
    seconds: float = 20.0,
    cost_micro_usd: int = 30_000,
) -> dict[str, Any]:
    return {
        "kind": kind,
        "effort": effort,
        "usable": usable,
        "passed": passed,
        "seconds": seconds,
        "cost_micro_usd": cost_micro_usd,
    }


def test_the_verdict() -> None:
    go_records = [
        *[_record("explanation", cost_micro_usd=5_000) for _ in range(5)],
        *[_record("planner", effort="low", seconds=25.0, cost_micro_usd=40_000) for _ in range(4)],
        _record("planner", effort="low", passed=False, seconds=30.0, cost_micro_usd=40_000),
        *[
            _record("planner", effort="medium", seconds=40.0, cost_micro_usd=50_000)
            for _ in range(5)
        ],
    ]
    assert ai_live_test.compute_verdict(go_records) == "Go"

    stop_unusable = [
        *[_record("explanation", cost_micro_usd=5_000) for _ in range(5)],
        *[_record("planner", effort="low", usable=False, passed=False) for _ in range(2)],
        *[_record("planner", effort="low", usable=True, passed=True) for _ in range(3)],
        *[_record("planner", effort="medium", usable=True, passed=True) for _ in range(5)],
    ]
    assert ai_live_test.compute_verdict(stop_unusable) == "Stop"

    stop_cost = [
        *[_record("explanation", cost_micro_usd=10_000) for _ in range(5)],
        *[_record("planner", effort="low", cost_micro_usd=160_000) for _ in range(5)],
        *[_record("planner", effort="medium", cost_micro_usd=160_000) for _ in range(5)],
    ]
    assert ai_live_test.compute_verdict(stop_cost) == "Stop"

    undecided = [
        *[_record("explanation", cost_micro_usd=5_000) for _ in range(5)],
        *[
            _record("planner", effort="low", passed=True, seconds=70.0, cost_micro_usd=90_000)
            for _ in range(5)
        ],
        *[
            _record("planner", effort="medium", passed=False, seconds=70.0, cost_micro_usd=90_000)
            for _ in range(5)
        ],
    ]
    assert ai_live_test.compute_verdict(undecided) == "Owner to decide"


# --- Follow-up regressions -------------------------------------------------- #


def test_paid_plans_per_user_per_day_env_does_not_stop_run(tmp_path: Path) -> None:
    root = _catalog_root_or_skip()
    caps = ai_live_test.effective_caps({"TRIPWISE_LLM_PAID_PLANS_PER_USER_PER_DAY": "5"})
    assert caps.paid_plans_per_user_per_day >= 100

    code = ai_live_test.main(
        ["--catalog-root", str(root)],
        env=_base_env(tmp_path, TRIPWISE_LLM_PAID_PLANS_PER_USER_PER_DAY="5"),
    )
    assert code == 0
    replies_files = list((tmp_path / ".tripwise" / "ai-live-test").rglob("replies.json"))
    assert len(replies_files) == 1
    data = json.loads(replies_files[0].read_text())
    assert len(data["records"]) == 20


def test_all_three_call_kinds_record_stop_reason_usage_and_raw_reply(tmp_path: Path) -> None:
    root = _catalog_root_or_skip()
    code = ai_live_test.main(
        ["--catalog-root", str(root)],
        env=_base_env(tmp_path),
    )
    assert code == 0
    replies_file = next((tmp_path / ".tripwise" / "ai-live-test").rglob("replies.json"))
    records = json.loads(replies_file.read_text())["records"]
    assert len(records) == 20
    for rec in records:
        assert rec["stop_reason"] == "end_turn", rec
        assert rec["usage"].get("input_tokens") == 200, rec
        assert rec["usage"].get("output_tokens") == 80, rec
        assert isinstance(rec.get("raw_reply"), str) and rec["raw_reply"], rec


def test_rejected_reply_raw_text_is_saved_in_replies_json(tmp_path: Path) -> None:
    root = _catalog_root_or_skip()
    bad_text = '{"overview": "Spend 999 rupees", "payments": []}'

    def reject_transport(req: httpx.Request) -> httpx.Response:
        return _mock_reply("claude-haiku-5-5", text=bad_text)

    client = httpx.Client(transport=httpx.MockTransport(reject_transport))
    ai_live_test.main(
        ["--live", "--catalog-root", str(root)],
        env=_base_env(
            tmp_path,
            TRIPWISE_AI_LIVE_TEST_CONFIRMED="1",
            ANTHROPIC_API_KEY=FAKE_KEY,
        ),
        http_client=client,
    )
    replies_file = next((tmp_path / ".tripwise" / "ai-live-test").rglob("replies.json"))
    data = json.loads(replies_file.read_text())
    assert data["records"]
    assert data["records"][0]["raw_reply"] == bad_text
    assert FAKE_KEY not in replies_file.read_text()


def test_planner_records_first_failure_and_skips_checking_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _catalog_root_or_skip()
    from agents.llm import LLMTruncated
    from agents.planner import BriefPlannerResult

    check_called = 0
    real_check = ai_live_test.check_without_model

    def spy_check(*args: Any, **kwargs: Any) -> Any:
        nonlocal check_called
        check_called += 1
        return real_check(*args, **kwargs)

    monkeypatch.setattr(ai_live_test, "check_without_model", spy_check)

    def trunc_transport(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content.decode("utf-8"))
        if body.get("model") == ai_live_test.PLANNER_MODEL:
            return httpx.Response(
                200,
                json={
                    "id": "msg_trunc",
                    "model": ai_live_test.PLANNER_MODEL,
                    "stop_reason": "max_tokens",
                    "usage": {"input_tokens": 200, "output_tokens": 8000},
                    "content": [{"type": "text", "text": '{"hotel_area": "A1"'}],
                },
            )
        return ai_live_test._rehearsal_transport(req)

    # Also test BriefPlannerResult directly for LLMTruncated
    assert "first_failure" in BriefPlannerResult.model_fields
    client = httpx.Client(transport=httpx.MockTransport(trunc_transport))
    code = ai_live_test.main(
        ["--live", "--catalog-root", str(root)],
        env=_base_env(
            tmp_path,
            TRIPWISE_AI_LIVE_TEST_CONFIRMED="1",
            ANTHROPIC_API_KEY=FAKE_KEY,
        ),
        http_client=client,
    )
    assert code != 0
    assert LLMTruncated.__name__ == "LLMTruncated"
    replies_file = next((tmp_path / ".tripwise" / "ai-live-test").rglob("replies.json"))
    data = json.loads(replies_file.read_text())
    planner_recs = [r for r in data["records"] if r["kind"] == "planner"]
    assert planner_recs
    assert "LLMTruncated" in planner_recs[0]["failed_checks"][0]
    assert check_called == 0


def test_budget_limit_on_first_planner_call_stops_without_counting_in_verdict(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = _catalog_root_or_skip()
    # Enough for 5 Haiku explanations (< ~$0.015 total), NOT enough for the first Sonnet planner.
    code = ai_live_test.main(
        ["--live", "--catalog-root", str(root)],
        env=_base_env(
            tmp_path,
            TRIPWISE_AI_LIVE_TEST_CONFIRMED="1",
            ANTHROPIC_API_KEY=FAKE_KEY,
            TRIPWISE_LLM_CAP_PER_DAY_MICRO_USD="50000",
            TRIPWISE_LLM_CAP_PER_PLAN_MICRO_USD="20000",
        ),
        http_client=httpx.Client(transport=httpx.MockTransport(ai_live_test._rehearsal_transport)),
    )
    assert code != 0
    out = capsys.readouterr().out
    assert "Verdict: Go" not in out
    assert "incomplete" in out.lower()
    replies_file = next((tmp_path / ".tripwise" / "ai-live-test").rglob("replies.json"))
    data = json.loads(replies_file.read_text())
    assert not any(r["kind"] == "planner" for r in data["records"])
    assert data["stopped_reason"]


def test_stopped_run_never_prints_go_and_says_incomplete() -> None:
    go_records = [
        *[_record("explanation", cost_micro_usd=5_000) for _ in range(5)],
        *[_record("planner", effort="low", seconds=25.0, cost_micro_usd=40_000) for _ in range(5)],
    ]
    verdict = ai_live_test.compute_verdict(go_records, stopped_reason="Spending limit reached")
    assert verdict != "Go"
    assert "incomplete" in verdict.lower()


@pytest.mark.parametrize("status", [401, 403])
@pytest.mark.parametrize("target", ["explanation", "planner", "intake"])
def test_401_and_403_stop_from_http_status_for_all_three_call_kinds(
    tmp_path: Path, status: int, target: str
) -> None:
    root = _catalog_root_or_skip()
    requests: list[httpx.Request] = []
    seen_target = False

    def transport(req: httpx.Request) -> httpx.Response:
        nonlocal seen_target
        requests.append(req)
        body = json.loads(req.content.decode("utf-8"))
        user_text = str(body.get("messages", [{}])[0].get("content", ""))
        if "<payments>" in user_text:
            kind = "explanation"
        elif body.get("model") == ai_live_test.PLANNER_MODEL:
            kind = "planner"
        else:
            kind = "intake"
        if kind == target:
            seen_target = True
            return httpx.Response(status, json={"error": {"message": "nope"}})
        return ai_live_test._rehearsal_transport(req)

    code = ai_live_test.main(
        ["--live", "--catalog-root", str(root)],
        env=_base_env(
            tmp_path,
            TRIPWISE_AI_LIVE_TEST_CONFIRMED="1",
            ANTHROPIC_API_KEY=FAKE_KEY,
        ),
        http_client=httpx.Client(transport=httpx.MockTransport(transport)),
    )
    assert seen_target
    assert code != 0
    replies_file = next((tmp_path / ".tripwise" / "ai-live-test").rglob("replies.json"))
    data = json.loads(replies_file.read_text())
    assert f"HTTP {status}" in (data["stopped_reason"] or "")
    # Stop on the VERY first auth error (never wait for two in a row).
    expected_calls = {"explanation": 1, "planner": 6, "intake": 16}[target]
    assert len(requests) == expected_calls


def test_makefile_passes_catalog_root_to_both_targets() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    for target in ("ai-test-rehearsal", "ai-test-live"):
        proc = subprocess.run(
            ["make", "-n", target, "CATALOG_ROOT=/tmp/example-catalogs"],
            cwd=repo_root,
            check=True,
            capture_output=True,
            text=True,
        )
        assert "--catalog-root /tmp/example-catalogs" in proc.stdout or (
            '--catalog-root "/tmp/example-catalogs"' in proc.stdout
        ), proc.stdout


def test_spend_ledger_path_does_not_chmod_custom_data_dir(tmp_path: Path) -> None:
    custom = tmp_path / "shared_data"
    custom.mkdir(mode=0o755)
    os.chmod(custom, 0o755)
    before = stat.S_IMODE(custom.stat().st_mode)
    assert before == 0o755
    path = spend_ledger_path({"TRIPWISE_DATA_DIR": str(custom)})
    assert path == custom / "llm_spend.sqlite3"
    assert stat.S_IMODE(custom.stat().st_mode) == 0o755


def test_live_path_against_local_http_server_with_gzip(tmp_path: Path) -> None:
    root = _catalog_root_or_skip()
    captured_requests = 0

    class GzipAnthropicHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def do_POST(self) -> None:  # noqa: N802
            nonlocal captured_requests
            captured_requests += 1
            length = int(self.headers.get("Content-Length", "0"))
            raw_req = self.rfile.read(length)
            req = httpx.Request("POST", f"http://127.0.0.1{self.path}", content=raw_req)
            resp = ai_live_test._rehearsal_transport(req)
            compressed = gzip.compress(resp.content)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Length", str(len(compressed)))
            self.end_headers()
            self.wfile.write(compressed)

    server = http.server.HTTPServer(("127.0.0.1", 0), GzipAnthropicHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        code = ai_live_test.main(
            ["--live", "--catalog-root", str(root)],
            env=_base_env(
                tmp_path,
                TRIPWISE_AI_LIVE_TEST_CONFIRMED="1",
                ANTHROPIC_API_KEY=FAKE_KEY,
            ),
            base_url=f"http://127.0.0.1:{port}",
        )
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)

    assert code == 0
    assert captured_requests == 20
    replies_file = next((tmp_path / ".tripwise" / "ai-live-test").rglob("replies.json"))
    records = json.loads(replies_file.read_text())["records"]
    assert len(records) == 20
    for rec in records:
        assert rec["stop_reason"] == "end_turn", rec
        assert rec["usage"].get("input_tokens") == 200, rec
        assert rec["usage"].get("output_tokens") == 80, rec
        assert isinstance(rec.get("raw_reply"), str) and rec["raw_reply"], rec
