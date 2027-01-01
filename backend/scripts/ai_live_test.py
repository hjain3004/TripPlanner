"""Owner-run live test tool (and zero-cost rehearsal) for card explanations, planning, and intake.

Usage:
    python -m scripts.ai_live_test [--catalog-root PATH]        # rehearsal (mock transport, no key)
    python -m scripts.ai_live_test --live [--catalog-root PATH] # requires owner confirmation + key

Hard limits enforced in code:
- Lifetime, monthly, and daily spend caps <= 2,000,000 micro-USD ($2.00).
- Per-call cap <= 250,000 micro-USD ($0.25).
- At most 20 calls total (5 explanations, 10 day plans, 5 free-text intake calls).
- One attempt per call (PlanBudget(max_calls=1)): no retries and no planner repairs.
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import re
import statistics
import tempfile
import time
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

import httpx
import yaml

from agents.claude_client import AnthropicMessagesClient, AnthropicNodeSettings, PlanBudget
from agents.estimator import price_in_home
from agents.explainer_brief import (
    CardStory,
    ExplainerBrief,
    StoryRejected,
    build_explainer_brief,
    render_story,
)
from agents.intake import run_intake
from agents.kernel import run_kernel
from agents.llm import LLMBudgetExceeded, LLMCallError
from agents.llm_budget import (
    FRAMING_TOKENS,
    LLMSpendLedger,
    SpendCaps,
    price_for,
    reservation_micro_usd,
)
from agents.llm_factory import ThreadingDispatchGate
from agents.models import EstimatorResult, TripSpec
from agents.no_model import check_without_model, plan_without_model
from agents.planner import run_brief_planner
from agents.planner_brief import build_planner_brief
from agents.retrieval import default_catalog_root, retrieve_candidates
from core.currency import minor_units_per_major
from core.db import DB_PATH, KnowledgeBase, load_seeded_kb
from core.models import Channel, CostedTrip, SpendCategory, SpendLineItem
from gateway.catalog.activate import active_catalog_path
from gateway.catalog.regions import get_region

EXPLANATION_TRIP_IDS: tuple[str, ...] = (
    "sin-solo-culture-02",
    "vie-veg-food-13",
    "vie-luxury-points-15",
    "par-solo-culture-27",
    "par-luxury-points-30",
)

PLAN_AND_INTAKE_TRIP_IDS: tuple[str, ...] = (
    "sin-solo-culture-02",
    "bom-family-06",
    "vie-luxury-points-15",
    "lon-veg-food-23",
    "par-luxury-points-30",
)

MAX_TOTAL_MICRO_USD = 2_000_000
MAX_PER_CALL_MICRO_USD = 250_000
MAX_CALLS_PER_RUN = 20
# Each call uses its own plan_id; ignore TRIPWISE_LLM_PAID_PLANS_PER_USER_PER_DAY so repeat runs
# of 20 calls are not halted at call 6 while the $2, $0.25, and 20-call limits still apply.
FIXED_PAID_PLANS_PER_DAY = 1_000

EXPLANATION_MODEL = "claude-haiku-5-5"
PLANNER_MODEL = "claude-sonnet-5-6"
INTAKE_MODEL = "claude-haiku-5-5"

EXPLANATION_MAX_TOKENS = 4096
PLANNER_MAX_TOKENS = 8000
INTAKE_MAX_TOKENS = 2048

_TICKET_RE = re.compile(r"^([A-Z]{3})\s+(\d+(?:\.\d{1,2})?)\b")
_BACKEND_ROOT = Path(__file__).resolve().parents[1]
_GOLDEN_TRIPS_PATH = _BACKEND_ROOT / "evals" / "golden_trips.yaml"
_PLACE_FACTS_PATH = _BACKEND_ROOT / "evals" / "place_facts.yaml"
_BOOKING_DATE = date(2026, 12, 31)


def _positive_env_int(env: Mapping[str, str], name: str, ceiling: int) -> int:
    raw = env.get(name, "").strip()
    if raw.isdigit() and int(raw) > 0:
        return min(int(raw), ceiling)
    return ceiling


def effective_caps(env: Mapping[str, str]) -> SpendCaps:
    """Hard $2 total and $0.25 per-call caps; lower env caps win, higher ones are clamped."""
    return SpendCaps(
        per_plan_micro_usd=_positive_env_int(
            env, "TRIPWISE_LLM_CAP_PER_PLAN_MICRO_USD", MAX_PER_CALL_MICRO_USD
        ),
        per_day_micro_usd=_positive_env_int(
            env, "TRIPWISE_LLM_CAP_PER_DAY_MICRO_USD", MAX_TOTAL_MICRO_USD
        ),
        per_month_micro_usd=_positive_env_int(
            env, "TRIPWISE_LLM_CAP_PER_MONTH_MICRO_USD", MAX_TOTAL_MICRO_USD
        ),
        lifetime_micro_usd=_positive_env_int(
            env, "TRIPWISE_LLM_CAP_LIFETIME_MICRO_USD", MAX_TOTAL_MICRO_USD
        ),
        paid_plans_per_user_per_day=FIXED_PAID_PLANS_PER_DAY,
    )


def load_golden_trips() -> list[dict[str, Any]]:
    raw = yaml.safe_load(_GOLDEN_TRIPS_PATH.read_text(encoding="utf-8"))
    trips = raw.get("trips", []) if isinstance(raw, dict) else raw
    return [dict(item) for item in trips]


def _trip_map() -> dict[str, dict[str, Any]]:
    return {str(t["id"]): t for t in load_golden_trips()}


def validate_selected_trips(trip_ids: Sequence[str]) -> list[dict[str, Any]]:
    by_id = _trip_map()
    selected: list[dict[str, Any]] = []
    for trip_id in trip_ids:
        entry = by_id.get(trip_id)
        if entry is None:
            raise ValueError(f"Unknown golden trip id: {trip_id}")
        if entry.get("split") == "held_out":
            raise ValueError(f"Refusing held_out trip in live test: {trip_id}")
        selected.append(entry)
    return selected


def _load_ticket_prices() -> dict[str, tuple[str, int]]:
    raw = yaml.safe_load(_PLACE_FACTS_PATH.read_text(encoding="utf-8"))
    rows = raw.get("places", []) if isinstance(raw, dict) else raw
    prices: dict[str, tuple[str, int]] = {}
    for row in rows:
        tp = row.get("ticket_price")
        if not isinstance(tp, dict) or tp.get("status") != "found":
            continue
        value = str(tp.get("value") or "").strip()
        if not value or value.lower().startswith("free"):
            continue
        match = _TICKET_RE.match(value)
        if match is None:
            continue
        currency = match.group(1)
        amount = Decimal(match.group(2))
        minor = int(amount * minor_units_per_major(currency))
        if minor > 0:
            prices[str(row["poi_id"])] = (currency, minor)
    return prices


def _resolve_catalog(city: str, catalog_root: Path) -> Path:
    region = get_region(city)
    if region is None:
        raise FileNotFoundError(f"No registered region for city {city}")
    path = active_catalog_path(catalog_root, region.catalog_id)
    if path is None or not path.exists():
        raise FileNotFoundError(f"Missing catalog for {city} under {catalog_root}")
    return path


def _verify_all_catalogs(trips: Sequence[dict[str, Any]], catalog_root: Path) -> None:
    seen_cities: set[str] = set()
    for trip in trips:
        city = str(trip["spec"]["destination_city"])
        if city in seen_cities:
            continue
        seen_cities.add(city)
        _resolve_catalog(city, catalog_root)


def _spec_from_entry(entry: dict[str, Any]) -> TripSpec:
    return TripSpec.model_validate(entry["spec"])


def _estimate_from_place_facts(
    spec: TripSpec,
    itinerary: Any,
    kb: KnowledgeBase,
    ticket_prices: Mapping[str, tuple[str, int]],
) -> EstimatorResult:
    home_ccy = "INR"
    lines: list[SpendLineItem] = []
    seen: set[str] = set()
    for day in itinerary.days:
        for item in day.items:
            poi_id = str(item.poi_id)
            if poi_id in seen or poi_id not in ticket_prices:
                continue
            seen.add(poi_id)
            src_ccy, src_minor = ticket_prices[poi_id]
            unit_home = price_in_home(src_minor, src_ccy, home_ccy, kb)
            lines.append(
                SpendLineItem(
                    id=f"poi:{poi_id}",
                    label=item.name or poi_id,
                    category=SpendCategory.ATTRACTIONS,
                    amount_minor=unit_home * spec.travelers,
                    currency=home_ccy,
                    available_channels=[Channel.POS_ABROAD, Channel.OTA_GENERIC],
                )
            )
    costed = CostedTrip(
        id=f"{spec.origin_city}-{spec.destination_city}-{spec.start_date.isoformat()}",
        origin=spec.origin_city,
        destination=spec.destination_city,
        home_currency=home_ccy,
        booking_date=_BOOKING_DATE,
        trip_start_date=spec.start_date,
        lines=lines,
    )
    return EstimatorResult(
        costed_trip=costed,
        flight=None,
        hotel=None,
        assumptions=["Ticket prices from evals/place_facts.yaml; no flight or hotel price used."],
    )


def build_explanation_case(trip_id: str, catalog_root: Path) -> ExplainerBrief | None:
    """Build the anonymous ExplainerBrief for one explanation trip using real ticket prices."""
    entry = validate_selected_trips([trip_id])[0]
    spec = _spec_from_entry(entry)
    kb = load_seeded_kb(DB_PATH)
    catalog_path = _resolve_catalog(spec.destination_city, catalog_root)
    retrieval = retrieve_candidates(spec, kb, catalog=catalog_path)
    itinerary = plan_without_model(spec, retrieval).itinerary
    estimate = _estimate_from_place_facts(spec, itinerary, kb, _load_ticket_prices())
    kernel = run_kernel(spec, estimate, kb, booking_date=_BOOKING_DATE)
    return build_explainer_brief(kernel, kb)


def _worst_case_cost_micro_usd(catalog_root: Path) -> int:
    kb = load_seeded_kb(DB_PATH)
    total = 0
    for trip_id in EXPLANATION_TRIP_IDS:
        brief = build_explanation_case(trip_id, catalog_root)
        assert brief is not None
        input_upper = len((brief.system + brief.user_prompt).encode("utf-8")) + FRAMING_TOKENS
        total += reservation_micro_usd(
            price_for(EXPLANATION_MODEL),
            input_upper=input_upper,
            max_tokens=EXPLANATION_MAX_TOKENS,
        )
    for trip_id in PLAN_AND_INTAKE_TRIP_IDS:
        entry = validate_selected_trips([trip_id])[0]
        spec = _spec_from_entry(entry)
        retrieval = retrieve_candidates(
            spec, kb, catalog=_resolve_catalog(spec.destination_city, catalog_root)
        )
        p_brief = build_planner_brief(spec, retrieval)
        plan_in = len((p_brief.system + p_brief.user_prompt).encode("utf-8")) + FRAMING_TOKENS
        plan_res = reservation_micro_usd(
            price_for(PLANNER_MODEL),
            input_upper=plan_in,
            max_tokens=PLANNER_MAX_TOKENS,
        )
        total += plan_res * 2  # low + medium
        intake_in = len(str(entry["raw_request"]).encode("utf-8")) + FRAMING_TOKENS + 4096
        total += reservation_micro_usd(
            price_for(INTAKE_MODEL),
            input_upper=intake_in,
            max_tokens=INTAKE_MAX_TOKENS,
        )
    return total


def compute_verdict(
    records: Sequence[Mapping[str, Any]],
    *,
    stopped_reason: str | None = None,
) -> Literal["Go", "Stop", "Owner to decide", "Incomplete"]:
    """Apply the plan's Go / Stop / Owner to decide rules.

    A run that stopped early is never reported as ``Go``.
    """
    planners = [r for r in records if r.get("kind") == "planner"]
    explanations = [r for r in records if r.get("kind") == "explanation"]

    unusable = sum(1 for r in planners if not r.get("usable"))
    if unusable > 1:
        return "Stop"

    exp_costs = [int(r.get("cost_micro_usd", 0)) for r in explanations]
    med_exp_cost = int(statistics.median(exp_costs)) if exp_costs else 0

    best_combined_cost: int | None = None
    has_go_effort = False
    for effort in ("low", "medium"):
        group = [r for r in planners if r.get("effort") == effort]
        if not group:
            continue
        passed_count = sum(1 for r in group if r.get("passed"))
        med_time = float(statistics.median(float(r.get("seconds", 0.0)) for r in group))
        med_plan_cost = int(statistics.median(int(r.get("cost_micro_usd", 0)) for r in group))
        combined_cost = med_plan_cost + med_exp_cost
        if best_combined_cost is None or combined_cost < best_combined_cost:
            best_combined_cost = combined_cost
        if passed_count >= 4 and med_time < 60.0 and combined_cost < 80_000:
            has_go_effort = True

    if best_combined_cost is not None and best_combined_cost > 150_000:
        return "Stop"
    if stopped_reason is not None:
        return "Incomplete"
    if has_go_effort:
        return "Go"
    return "Owner to decide"


def _scrub(text: str, secret: str | None) -> str:
    if not secret:
        return text
    return text.replace(secret, "[REDACTED]")


def _format_usd(micro_usd: int) -> str:
    return f"${micro_usd / 1_000_000:.4f}"


def _write_outputs(
    out_dir: Path,
    *,
    mode: str,
    records: Sequence[Mapping[str, Any]],
    verdict: str,
    stopped_reason: str | None,
    secret: str | None,
) -> None:
    out_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    payload = {
        "mode": mode,
        "verdict": verdict,
        "stopped_reason": stopped_reason,
        "no_flight_or_hotel_prices": True,
        "records": list(records),
    }
    safe_json = _scrub(json.dumps(payload, indent=2, default=str), secret)
    (out_dir / "replies.json").write_text(safe_json + "\n", encoding="utf-8")

    lines = [
        f"# AI live test report ({mode})",
        "",
        f"- **Verdict:** {verdict}",
        "- **Note:** Ticket prices from `evals/place_facts.yaml`; no flight or hotel price used.",
        f"- **Calls recorded:** {len(records)} / {MAX_CALLS_PER_RUN}",
    ]
    if stopped_reason:
        lines.append(f"- **Run incomplete (stopped early):** {stopped_reason}")
    lines.extend(["", "## Calls", ""])
    lines.append(
        "| # | Kind | Trip | Model | Effort | Seconds | Stop | Cost "
        "| Usable | Passed | Failed checks |"
    )
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|")
    for idx, rec in enumerate(records, start=1):
        failed = ", ".join(rec.get("failed_checks", [])) or "-"
        stop = rec.get("stop_reason") or "-"
        lines.append(
            f"| {idx} | {rec['kind']} | {rec['trip_id']} | {rec['model']} | {rec['effort']} "
            f"| {rec['seconds']:.2f} | {stop} | {_format_usd(int(rec['cost_micro_usd']))} "
            f"| {rec['usable']} | {rec['passed']} | {failed} |"
        )
    explanations = [r for r in records if r.get("kind") == "explanation" and r.get("rendered_text")]
    if explanations:
        lines.extend(["", "## Filled-in explanations", ""])
        for rec in explanations:
            lines.append(f"### {rec['trip_id']}")
            lines.append(str(rec["rendered_text"]))
            lines.append("")
    safe_md = _scrub("\n".join(lines).rstrip() + "\n", secret)
    (out_dir / "report.md").write_text(safe_md, encoding="utf-8")


def _rehearsal_transport(request: httpx.Request) -> httpx.Response:
    body = json.loads(request.content.decode("utf-8"))
    model = str(body.get("model", EXPLANATION_MODEL))
    user_text = ""
    messages = body.get("messages", [])
    if messages and isinstance(messages[0], dict):
        user_text = str(messages[0].get("content", ""))

    if model == PLANNER_MODEL:
        m_days = re.search(r"length:\s*(\d+)\s*days", user_text)
        n_days = int(m_days.group(1)) if m_days else 3
        place_ids = re.findall(r"^(P\d+)\s*\|", user_text, flags=re.M)
        area_ids = re.findall(r"^(A\d+)\s*\|", user_text, flags=re.M)
        hotel_area = area_ids[0] if area_ids else "A1"
        days = []
        for idx in range(n_days):
            pid = place_ids[idx] if idx < len(place_ids) else (place_ids[0] if place_ids else "P1")
            days.append({"day": idx + 1, "stops": [{"place": pid, "slot": "morning"}]})
        text = json.dumps({"hotel_area": hotel_area, "days": days})
    elif "<payments>" in user_text:
        payments = []
        for row in user_text.splitlines():
            if not row.startswith("L") or " | " not in row:
                continue
            fields = row.split(" | ")
            if len(fields) != 9:
                continue
            result, allowed = fields[4], fields[8]
            note = "Use {{card}}."
            if result == "gain":
                note += " It gives back about {{gain}}."
            elif result == "extra cost":
                note += " Its fees come to about {{extra_cost}} more than its rewards."
            if "runner_up_card" in allowed:
                note += " {{runner_up_card}} would be another option."
            payments.append({"payment": fields[0], "text": note})
        text = json.dumps(
            {
                "overview": "Estimated total after rewards is {{cost_after_rewards}}.",
                "payments": payments,
            }
        )
    else:
        text = json.dumps(
            {
                "home_country": "IN",
                "origin_city": "DEL",
                "destination_city": "SIN",
                "start_date": "2027-03-15",
                "end_date": "2027-03-20",
                "travelers": 1,
                "style": "balanced",
                "interests": [],
                "wallet": {"card_ids": [], "points_balances": {}},
                "unresolved": ["missing travel dates"],
            }
        )

    return httpx.Response(
        200,
        json={
            "id": "msg_rehearsal",
            "model": model,
            "stop_reason": "end_turn",
            "usage": {"input_tokens": 200, "output_tokens": 80},
            "content": [{"type": "text", "text": text}],
        },
    )


class _MetaCaptureTransport(httpx.BaseTransport):
    """Wrap an httpx transport to record HTTP status, stop_reason, numeric usage, and raw reply.

    Decompresses gzip bodies cleanly so both capture and httpx.Client read valid decoded JSON.
    Never records request or response headers or API keys.
    """

    def __init__(self, inner: httpx.BaseTransport) -> None:
        self._inner = inner
        self.last_status: int | None = None
        self.last_stop_reason: str | None = None
        self.last_usage: dict[str, int] = {}
        self.last_raw_text: str | None = None

    def reset(self) -> None:
        self.last_status = None
        self.last_stop_reason = None
        self.last_usage = {}
        self.last_raw_text = None

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        response = self._inner.handle_request(request)
        self.last_status = response.status_code
        raw = response.read()
        encoding = response.headers.get("content-encoding", "").strip().lower()
        decoded_bytes = raw
        if encoding == "gzip":
            try:
                decoded_bytes = gzip.decompress(raw)
            except OSError:
                decoded_bytes = raw
        decoded_text = decoded_bytes.decode("utf-8", errors="replace")
        self.last_raw_text = decoded_text
        try:
            body = json.loads(decoded_text)
        except Exception:
            body = None
        if isinstance(body, dict):
            sr = body.get("stop_reason")
            self.last_stop_reason = str(sr) if sr is not None else None
            usage = body.get("usage")
            if isinstance(usage, dict):
                self.last_usage = {
                    k: v
                    for k, v in usage.items()
                    if isinstance(v, int) and not isinstance(v, bool)
                }
            content = body.get("content")
            if isinstance(content, list):
                text_parts = [
                    str(block.get("text", ""))
                    for block in content
                    if isinstance(block, dict) and block.get("type") == "text"
                ]
                if text_parts:
                    self.last_raw_text = "".join(text_parts)
        if encoding == "gzip" and decoded_bytes is not raw:
            clean_headers = [
                (k, v)
                for k, v in response.headers.raw
                if k.lower() not in (b"content-encoding", b"content-length")
            ]
            return httpx.Response(
                status_code=response.status_code,
                headers=clean_headers,
                content=decoded_bytes,
                extensions=response.extensions,
                request=request,
            )
        return response


def _ledger_cost_for_plan(ledger: LLMSpendLedger, plan_id: str) -> int:
    return ledger.plan_committed_micro_usd(plan_id)


def _build_client(
    *,
    model: str,
    node: str,
    effort: Literal["low", "medium", "high"],
    max_tokens: int,
    thinking: Literal["off", "adaptive"],
    ledger: LLMSpendLedger,
    plan_id: str,
    api_key: str,
    http_client: httpx.Client | None,
    base_url: str = "https://api.anthropic.com",
) -> AnthropicMessagesClient:
    return AnthropicMessagesClient(
        model=model,
        ledger=ledger,
        gate=ThreadingDispatchGate(1),
        plan_id=plan_id,
        user_id="owner-live-test",
        api_key=api_key,
        base_url=base_url,
        http_client=http_client,
        node_models={node: model},
        node_settings={
            node: AnthropicNodeSettings(
                max_tokens=max_tokens,
                effort=effort,
                thinking=thinking,
                timeout_s=120,
            )
        },
        budget=PlanBudget(max_calls=1, deadline=time.monotonic() + 150.0),
    )


def _run_suite(
    *,
    mode: Literal["rehearsal", "live"],
    catalog_root: Path,
    env: Mapping[str, str],
    http_client: httpx.Client | None,
    base_url: str = "https://api.anthropic.com",
) -> int:
    exp_trips = validate_selected_trips(EXPLANATION_TRIP_IDS)
    plan_trips = validate_selected_trips(PLAN_AND_INTAKE_TRIP_IDS)
    _verify_all_catalogs([*exp_trips, *plan_trips], catalog_root)

    caps = effective_caps(env)
    home_str = env.get("HOME", "").strip()
    home = Path(home_str) if home_str else Path.home()
    root_dir = home / ".tripwise" / "ai-live-test"
    root_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        os.chmod(root_dir, 0o700)
    except OSError:
        pass
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    out_dir = root_dir / stamp
    rehearsal_tmp: tempfile.TemporaryDirectory[str] | None = None
    if mode == "live":
        ledger = LLMSpendLedger(root_dir / "llm_spend.sqlite3", caps)
        api_key = env.get("ANTHROPIC_API_KEY", "").strip()
        secret: str | None = api_key
    else:
        rehearsal_tmp = tempfile.TemporaryDirectory(prefix="tripwise-rehearsal-")
        ledger = LLMSpendLedger(Path(rehearsal_tmp.name) / "llm_spend.sqlite3", caps)
        api_key = "rehearsal-no-key"
        secret = None

    worst_case = _worst_case_cost_micro_usd(catalog_root)
    if mode == "rehearsal":
        print(
            f"AI live test rehearsal (mock transport, no key, no network)\n"
            f"Calls planned: {MAX_CALLS_PER_RUN} "
            f"(5 explanations, 10 day plans, 5 free-text intake)\n"
            f"Explanation trips: {', '.join(EXPLANATION_TRIP_IDS)}\n"
            f"Plan & intake trips: {', '.join(PLAN_AND_INTAKE_TRIP_IDS)}\n"
            f"Most the live test could cost (worst-case reservations): {_format_usd(worst_case)}\n"
            f"Caps enforced: {_format_usd(caps.lifetime_micro_usd)} total, "
            f"{_format_usd(caps.per_plan_micro_usd)} per call\n"
            f"Prices: ticket prices from evals/place_facts.yaml; no flight or hotel price used."
        )

    kb = load_seeded_kb(DB_PATH)
    ticket_prices = _load_ticket_prices()
    records: list[dict[str, Any]] = []
    stopped_reason: str | None = None
    last_failure_sig: str | None = None
    consecutive_same = 0
    call_num = 0
    inner_client = (
        http_client
        if mode == "live" and http_client is not None
        else httpx.Client(transport=httpx.MockTransport(_rehearsal_transport))
        if mode == "rehearsal"
        else httpx.Client()
    )
    capture = _MetaCaptureTransport(inner_client._transport)
    transport = httpx.Client(transport=capture)

    def _check_stop(sig: str | None, *, hard_reason: str | None = None) -> bool:
        nonlocal stopped_reason, last_failure_sig, consecutive_same
        if hard_reason is not None:
            stopped_reason = hard_reason
            return True
        if sig is None:
            last_failure_sig = None
            consecutive_same = 0
            return False
        if sig == last_failure_sig:
            consecutive_same += 1
        else:
            last_failure_sig = sig
            consecutive_same = 1
        if consecutive_same >= 2:
            stopped_reason = f"Two consecutive calls failed for the same reason: {sig}"
            return True
        return False

    try:
        # 1. Five card explanation calls (Haiku 5.5, low)
        for entry in exp_trips:
            if call_num >= MAX_CALLS_PER_RUN:
                break
            call_num += 1
            trip_id = str(entry["id"])
            plan_id = f"live-exp-{stamp}-{call_num}"
            spec = _spec_from_entry(entry)
            retrieval = retrieve_candidates(
                spec, kb, catalog=_resolve_catalog(spec.destination_city, catalog_root)
            )
            itinerary = plan_without_model(spec, retrieval).itinerary
            estimate = _estimate_from_place_facts(spec, itinerary, kb, ticket_prices)
            kernel = run_kernel(spec, estimate, kb, booking_date=_BOOKING_DATE)
            brief = build_explainer_brief(kernel, kb)
            if brief is None:
                continue
            cli = _build_client(
                model=EXPLANATION_MODEL,
                node="explainer",
                effort="low",
                max_tokens=EXPLANATION_MAX_TOKENS,
                thinking="off",
                ledger=ledger,
                plan_id=plan_id,
                api_key=api_key,
                http_client=transport,
                base_url=base_url,
            )
            t0 = time.monotonic()
            capture.reset()
            usable = False
            passed = False
            failed_checks: list[str] = []
            rendered_text = ""
            fail_sig: str | None = None
            hard: str | None = None
            try:
                story = cli.complete_json(
                    node="explainer",
                    system=brief.system,
                    user=brief.user_prompt,
                    schema=CardStory,
                    temperature=0.3,
                    max_tokens=EXPLANATION_MAX_TOKENS,
                    timeout_s=120,
                )
                rendered = render_story(story, brief)
                usable = True
                passed = True
                rendered_text = f"**Overview:** {rendered.overview}\n\n" + "\n".join(
                    f"- `{lid}`: {text}" for lid, text in rendered.reasons.items()
                )
            except StoryRejected as exc:
                failed_checks.append(f"story_rejected:{exc.reason}")
                fail_sig = f"story_rejected:{exc.reason}"
            except LLMBudgetExceeded as exc:
                failed_checks.append(f"budget:{exc.scope}")
                hard = f"Spending limit reached ({exc.scope})"
            except LLMCallError as exc:
                failed_checks.append(f"llm_error:{type(exc).__name__}")
                fail_sig = type(exc).__name__
                if capture.last_status in (401, 403):
                    hard = f"Provider rejected credentials (HTTP {capture.last_status})"
            except Exception as exc:
                failed_checks.append(f"error:{type(exc).__name__}")
                fail_sig = type(exc).__name__
            elapsed = time.monotonic() - t0
            cost = _ledger_cost_for_plan(ledger, plan_id)
            raw_reply = (
                _scrub(capture.last_raw_text, secret) if capture.last_raw_text is not None else None
            )
            records.append(
                {
                    "kind": "explanation",
                    "trip_id": trip_id,
                    "model": EXPLANATION_MODEL,
                    "effort": "low",
                    "seconds": elapsed,
                    "stop_reason": capture.last_stop_reason,
                    "usage": dict(capture.last_usage),
                    "raw_reply": raw_reply,
                    "cost_micro_usd": cost,
                    "usable": usable,
                    "passed": passed,
                    "failed_checks": failed_checks,
                    "rendered_text": rendered_text,
                }
            )
            _write_outputs(
                out_dir,
                mode=mode,
                records=records,
                verdict=compute_verdict(records, stopped_reason=hard),
                stopped_reason=hard,
                secret=secret,
            )
            if _check_stop(fail_sig, hard_reason=hard):
                break

        # 2. Ten day-plan calls (Sonnet 5.6: 5 low, then 5 medium)
        if stopped_reason is None:
            for effort in ("low", "medium"):
                if stopped_reason is not None:
                    break
                for entry in plan_trips:
                    if call_num >= MAX_CALLS_PER_RUN:
                        break
                    call_num += 1
                    trip_id = str(entry["id"])
                    plan_id = f"live-plan-{stamp}-{call_num}"
                    spec = _spec_from_entry(entry)
                    retrieval = retrieve_candidates(
                        spec, kb, catalog=_resolve_catalog(spec.destination_city, catalog_root)
                    )
                    cli = _build_client(
                        model=PLANNER_MODEL,
                        node="planner",
                        effort=effort,
                        max_tokens=PLANNER_MAX_TOKENS,
                        thinking="adaptive",
                        ledger=ledger,
                        plan_id=plan_id,
                        api_key=api_key,
                        http_client=transport,
                        base_url=base_url,
                    )
                    t0 = time.monotonic()
                    capture.reset()
                    usable = False
                    passed = False
                    failed_checks = []
                    fail_sig = None
                    hard = None
                    skip_record = False
                    try:
                        res = run_brief_planner(spec, retrieval, cli)
                        if res.first_failure == "LLMBudgetExceeded":
                            hard = (
                                "Spending or call limit reached "
                                f"({res.first_failure_detail or 'LLMBudgetExceeded'})"
                            )
                            skip_record = True
                        elif capture.last_status in (401, 403):
                            failed_checks.append(f"auth:HTTP {capture.last_status}")
                            hard = f"Provider rejected credentials (HTTP {capture.last_status})"
                        else:
                            usable = not res.used_fallback
                            if usable:
                                checks = check_without_model(
                                    spec, res.itinerary, None, retrieval, strict=True
                                )
                                passed = checks.verdict.passed
                                for issue in checks.verdict.blocking_issues:
                                    failed_checks.append(f"{issue.kind}:{issue.message}")
                            else:
                                # Do not run check_without_model on our own rule-based fallback.
                                failure = res.first_failure or "fallback_used"
                                failed_checks.append(failure)
                                failed_checks.extend(res.first_failed_checks)
                                fail_sig = f"planner:{failure}"
                    except LLMBudgetExceeded as exc:
                        hard = f"Spending limit reached ({exc.scope})"
                        skip_record = True
                    except LLMCallError as exc:
                        failed_checks.append(f"llm_error:{type(exc).__name__}")
                        fail_sig = type(exc).__name__
                        if capture.last_status in (401, 403):
                            hard = f"Provider rejected credentials (HTTP {capture.last_status})"
                    except Exception as exc:
                        failed_checks.append(f"error:{type(exc).__name__}")
                        fail_sig = type(exc).__name__
                    if not skip_record:
                        elapsed = time.monotonic() - t0
                        cost = _ledger_cost_for_plan(ledger, plan_id)
                        raw_reply = (
                            _scrub(capture.last_raw_text, secret)
                            if capture.last_raw_text is not None
                            else None
                        )
                        records.append(
                            {
                                "kind": "planner",
                                "trip_id": trip_id,
                                "model": PLANNER_MODEL,
                                "effort": effort,
                                "seconds": elapsed,
                                "stop_reason": capture.last_stop_reason,
                                "usage": dict(capture.last_usage),
                                "raw_reply": raw_reply,
                                "cost_micro_usd": cost,
                                "usable": usable,
                                "passed": passed,
                                "failed_checks": failed_checks,
                            }
                        )
                    _write_outputs(
                        out_dir,
                        mode=mode,
                        records=records,
                        verdict=compute_verdict(records, stopped_reason=hard),
                        stopped_reason=hard,
                        secret=secret,
                    )
                    if _check_stop(fail_sig, hard_reason=hard):
                        break

        # 3. Five free-text intake calls (Haiku 5.5, low)
        if stopped_reason is None:
            for entry in plan_trips:
                if call_num >= MAX_CALLS_PER_RUN:
                    break
                call_num += 1
                trip_id = str(entry["id"])
                plan_id = f"live-intake-{stamp}-{call_num}"
                spec = _spec_from_entry(entry)
                cli = _build_client(
                    model=INTAKE_MODEL,
                    node="intake",
                    effort="low",
                    max_tokens=INTAKE_MAX_TOKENS,
                    thinking="off",
                    ledger=ledger,
                    plan_id=plan_id,
                    api_key=api_key,
                    http_client=transport,
                    base_url=base_url,
                )
                t0 = time.monotonic()
                capture.reset()
                usable = False
                passed = False
                failed_checks = []
                fail_sig = None
                hard = None
                try:
                    intake = run_intake(
                        str(entry["raw_request"]),
                        kb,
                        cli,
                        today=_BOOKING_DATE,
                    )
                    if capture.last_status in (401, 403):
                        failed_checks.append(f"auth:HTTP {capture.last_status}")
                        hard = f"Provider rejected credentials (HTTP {capture.last_status})"
                    elif intake.runtime_error is not None:
                        failed_checks.append(f"runtime_error:{intake.runtime_error_code}")
                        fail_sig = f"intake:{intake.runtime_error_code}"
                        if intake.runtime_error_code == "LLM_BUDGET_EXHAUSTED":
                            hard = (
                                "Spending limit or call ceiling reached "
                                f"({intake.runtime_error_code})"
                            )
                    else:
                        usable = True
                        if intake.trip_spec is not None:
                            city_ok = intake.trip_spec.destination_city == spec.destination_city
                            pax_ok = intake.trip_spec.travelers == spec.travelers
                            passed = city_ok and pax_ok
                            if not city_ok:
                                failed_checks.append("wrong_city")
                            if not pax_ok:
                                failed_checks.append("wrong_travelers")
                        else:
                            # These prompts have no dates; asking for dates is a valid answer.
                            asked_dates = any("date" in u.lower() for u in intake.unresolved)
                            passed = asked_dates
                            if not asked_dates:
                                failed_checks.append("unresolved_without_dates")
                except LLMBudgetExceeded as exc:
                    failed_checks.append(f"budget:{exc.scope}")
                    hard = f"Spending limit reached ({exc.scope})"
                except LLMCallError as exc:
                    failed_checks.append(f"llm_error:{type(exc).__name__}")
                    fail_sig = type(exc).__name__
                    if capture.last_status in (401, 403):
                        hard = f"Provider rejected credentials (HTTP {capture.last_status})"
                except Exception as exc:
                    failed_checks.append(f"error:{type(exc).__name__}")
                    fail_sig = type(exc).__name__
                elapsed = time.monotonic() - t0
                cost = _ledger_cost_for_plan(ledger, plan_id)
                raw_reply = (
                    _scrub(capture.last_raw_text, secret)
                    if capture.last_raw_text is not None
                    else None
                )
                records.append(
                    {
                        "kind": "intake",
                        "trip_id": trip_id,
                        "model": INTAKE_MODEL,
                        "effort": "low",
                        "seconds": elapsed,
                        "stop_reason": capture.last_stop_reason,
                        "usage": dict(capture.last_usage),
                        "raw_reply": raw_reply,
                        "cost_micro_usd": cost,
                        "usable": usable,
                        "passed": passed,
                        "failed_checks": failed_checks,
                    }
                )
                _write_outputs(
                    out_dir,
                    mode=mode,
                    records=records,
                    verdict=compute_verdict(records, stopped_reason=hard),
                    stopped_reason=hard,
                    secret=secret,
                )
                if _check_stop(fail_sig, hard_reason=hard):
                    break
    finally:
        transport.close()
        if http_client is None:
            inner_client.close()
        if rehearsal_tmp is not None:
            rehearsal_tmp.cleanup()

    verdict = compute_verdict(records, stopped_reason=stopped_reason)
    _write_outputs(
        out_dir,
        mode=mode,
        records=records,
        verdict=verdict,
        stopped_reason=stopped_reason,
        secret=secret,
    )
    print(f"Verdict: {verdict}")
    if stopped_reason:
        print(f"Run incomplete (stopped early): {stopped_reason}")
    for rec in records:
        if rec.get("kind") == "explanation" and rec.get("rendered_text"):
            print(f"\n[{rec['trip_id']}]\n{rec['rendered_text']}")
    print(f"\nSaved report.md and replies.json to {out_dir}")
    if stopped_reason is not None:
        return 1
    return 0


def main(
    argv: Sequence[str] | None = None,
    *,
    env: Mapping[str, str] | None = None,
    http_client: httpx.Client | None = None,
    base_url: str = "https://api.anthropic.com",
) -> int:
    parser = argparse.ArgumentParser(prog="scripts.ai_live_test")
    parser.add_argument(
        "--live", action="store_true", help="Send real Claude API calls (owner only)."
    )
    parser.add_argument(
        "--catalog-root",
        type=Path,
        default=default_catalog_root(),
        help="Folder containing regional active_*-core.json catalogs.",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)
    source_env = os.environ if env is None else env

    if args.live:
        if source_env.get("TRIPWISE_AI_LIVE_TEST_CONFIRMED", "").strip() != "1":
            print("Refused: set TRIPWISE_AI_LIVE_TEST_CONFIRMED=1 to run --live.")
            return 2
        if not source_env.get("ANTHROPIC_API_KEY", "").strip():
            print("Refused: ANTHROPIC_API_KEY is missing.")
            return 2
        if source_env.get("TRIPWISE_LLM_KILL_SWITCH", "").strip() == "1":
            print("Refused: TRIPWISE_LLM_KILL_SWITCH=1 is set.")
            return 2
        mode: Literal["rehearsal", "live"] = "live"
    else:
        mode = "rehearsal"

    try:
        return _run_suite(
            mode=mode,
            catalog_root=args.catalog_root,
            env=source_env,
            http_client=http_client,
            base_url=base_url,
        )
    except (FileNotFoundError, ValueError) as exc:
        print(f"Refused: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
