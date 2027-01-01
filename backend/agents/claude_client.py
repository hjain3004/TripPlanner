"""Anthropic Messages REST client conforming to agents.llm.LLMClient.

Design: docs/superpowers/specs/2026-11-11-runtime-llm-design.md sections 5, 7, 8.
Zero-spend: uses an injected httpx.Client(transport=...) for offline/mock testing.
Never talks to a paid API during development.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Literal, Protocol, TypeVar

import httpx
from pydantic import BaseModel

from agents.llm import (
    LLMBudgetExceeded,
    LLMCallError,
    LLMInvalidResponse,
    LLMProviderUnavailable,
    LLMRefusal,
    LLMSchemaEnforcementFailed,
    LLMSchemaRejected,
    LLMTimeoutError,
    LLMTruncated,
)
from agents.llm_budget import (
    LLMSpendLedger,
    UsageCounts,
    input_token_upper_bound,
    price_for,
    reservation_micro_usd,
    settled_micro_usd,
)
from agents.llm_wire import (
    PlannerTurn,
    from_wire,
    to_wire_schema,
)
from core.trip_models import DraftItinerary

T = TypeVar("T", bound=BaseModel)


class DispatchGate(Protocol):
    def acquire(self, timeout_s: float) -> bool: ...
    def release(self) -> None: ...


_CONFIRMED_UNBILLED_STATUSES = frozenset({400, 401, 402, 403, 404, 413, 429, 529})


def _parse_usage_counts(raw: Any) -> UsageCounts | None:
    if not isinstance(raw, dict):
        return None
    in_tok = raw.get("input_tokens")
    out_tok = raw.get("output_tokens")
    cache_create = raw.get("cache_creation_input_tokens", 0)
    cache_read = raw.get("cache_read_input_tokens", 0)
    values = (in_tok, out_tok, cache_create, cache_read)
    if not all(isinstance(v, int) and not isinstance(v, bool) and v >= 0 for v in values):
        return None
    assert isinstance(in_tok, int) and isinstance(out_tok, int)
    assert isinstance(cache_create, int) and isinstance(cache_read, int)
    return UsageCounts(
        input_tokens=in_tok,
        output_tokens=out_tok,
        cache_creation_input_tokens=cache_create,
        cache_read_input_tokens=cache_read,
    )


def _settled_cost_for_response(
    data: dict[str, Any], default_model: str
) -> tuple[UsageCounts, int] | None:
    usage_data = data.get("usage")
    top_usage = _parse_usage_counts(usage_data)
    if top_usage is None:
        return None
    assert isinstance(usage_data, dict)
    iterations = usage_data.get("iterations")
    if iterations is not None:
        if not isinstance(iterations, list) or not iterations:
            return None
        total = 0
        for entry in iterations:
            if not isinstance(entry, dict):
                return None
            entry_model = entry.get("model")
            if not isinstance(entry_model, str) or not entry_model:
                return None
            entry_usage = _parse_usage_counts(entry)
            if entry_usage is None:
                return None
            try:
                entry_price = price_for(entry_model)
            except LLMBudgetExceeded:
                return None
            total += settled_micro_usd(entry_price, entry_usage)
        return top_usage, total

    resp_model = data.get("model")
    if resp_model is None:
        effective_model = default_model
    elif isinstance(resp_model, str) and resp_model:
        effective_model = resp_model
    else:
        return None
    try:
        resp_price = price_for(effective_model)
    except LLMBudgetExceeded:
        return None
    return top_usage, settled_micro_usd(resp_price, top_usage)


EXPLAINER_RESERVE_S = 30.0
MIN_REPAIR_TIMEOUT_S = 45.0
MIN_EXPLAINER_TIMEOUT_S = 15.0


@dataclass(frozen=True)
class AnthropicNodeSettings:
    max_tokens: int
    effort: Literal["low", "medium", "high"] = "medium"
    thinking: Literal["off", "adaptive"] = "off"
    timeout_s: int | None = None


class PlanBudget:
    """Shared per-job budget bounding provider call count and absolute wall-clock time."""

    def __init__(
        self,
        *,
        max_calls: int = 6,
        deadline: float | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.max_calls = max_calls
        self.clock = clock or time.monotonic
        self.deadline = deadline if deadline is not None else (self.clock() + 180.0)
        self.calls_made = 0
        self._lock = threading.Lock()

    def remaining_seconds(self) -> float:
        return max(0.0, self.deadline - self.clock())

    def record_attempt(self) -> None:
        with self._lock:
            if self.calls_made >= self.max_calls:
                msg = (
                    f"Plan call ceiling reached ({self.max_calls}); refusing further provider calls"
                )
                raise LLMBudgetExceeded(msg, scope="call_ceiling")
            self.calls_made += 1


class AnthropicMessagesClient:
    """Satisfies agents.llm.LLMClient for the Anthropic Messages API."""

    def __init__(
        self,
        *,
        model: str,
        ledger: LLMSpendLedger,
        gate: DispatchGate,
        plan_id: str | None = None,
        run_id: str | None = None,
        user_id: str | None = None,
        role: str = "pipeline",
        node_settings: Mapping[str, AnthropicNodeSettings] | None = None,
        node_models: Mapping[str, str] | None = None,
        api_key: str | None = None,
        base_url: str = "https://api.anthropic.com",
        http_client: httpx.Client | None = None,
        deadline: float | None = None,
        clock: Callable[[], float] = time.monotonic,
        budget: PlanBudget | None = None,
        max_calls: int | None = None,
        refusal_fallback_model: str | None = None,
    ) -> None:
        self.model = model
        self.ledger = ledger
        self.gate = gate
        self.plan_id = plan_id
        self.run_id = run_id or plan_id
        self.user_id = user_id
        self.role = role
        self.node_settings = dict(node_settings or {})
        self.node_models = dict(node_models or {})
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self._http_client = http_client
        self.clock = clock
        effective_max_calls = (
            max_calls
            if max_calls is not None
            else int(os.environ.get("TRIPWISE_LLM_MAX_CALLS", "6"))
        )
        self.budget = budget or PlanBudget(
            max_calls=effective_max_calls,
            deadline=deadline,
            clock=clock,
        )
        if refusal_fallback_model and refusal_fallback_model.startswith("claude-haiku-"):
            raise ValueError(
                "Haiku models are not supported as a server-side refusal fallback by Anthropic"
            )
        self.refusal_fallback_model = refusal_fallback_model

    def _get_client(self, timeout_s: float) -> httpx.Client:
        if self._http_client is not None:
            return self._http_client
        return httpx.Client(timeout=timeout_s)

    def _remaining_deadline(self) -> float:
        return self.budget.remaining_seconds()

    def _redact_detail(self, detail: str) -> str:
        redacted = detail
        if self.api_key:
            redacted = redacted.replace(self.api_key, "[REDACTED]")
        redacted = re.sub(r"(?i)bearer\s+[A-Za-z0-9._~+/=-]+", "Bearer [REDACTED]", redacted)
        redacted = re.sub(r"sk-[A-Za-z0-9._~+/=-]+", "[REDACTED]", redacted)
        redacted = re.sub(
            r"(?i)anthropic-api-key\s*[:=]\s*\S+", "anthropic-api-key: [REDACTED]", redacted
        )
        return redacted[:500]

    def model_for(self, node: str) -> str:
        if node in self.node_models:
            return self.node_models[node]
        if node == "planner_repair" and "planner" in self.node_models:
            return self.node_models["planner"]
        return self.model

    def _format_thinking(
        self, model: str, settings: AnthropicNodeSettings | None
    ) -> dict[str, Any] | None:
        if settings is not None and settings.thinking == "adaptive":
            return {"type": "adaptive"}
        # Only 5.5 Sonnet supports between_tools and only 5.5 Haiku supports disabled;
        # 5.6 models (and Opus 5.5) use always-on adaptive thinking and reject both with HTTP 400.
        if model.startswith("claude-sonnet-5-5"):
            return {"type": "between_tools"}
        if model.startswith("claude-haiku-5-5"):
            return {"type": "disabled"}
        return None

    def _effective_timeout_for(
        self, node: str, configured_timeout_s: int, remaining_s: float
    ) -> float | None:
        if node == "planner_repair":
            available_s = remaining_s - EXPLAINER_RESERVE_S
            if available_s < MIN_REPAIR_TIMEOUT_S:
                return None
            return min(float(configured_timeout_s), available_s)
        if node == "explainer":
            if remaining_s < MIN_EXPLAINER_TIMEOUT_S:
                return None
            return min(float(configured_timeout_s), remaining_s)
        if remaining_s < configured_timeout_s:
            return None
        return float(configured_timeout_s)

    def complete_json(
        self,
        *,
        node: str,
        system: str,
        user: str,
        schema: type[T],
        temperature: float = 0.0,
        max_tokens: int = 2048,
        timeout_s: int = 20,
        tools: list[dict[str, Any]] | None = None,
    ) -> T | Any:
        settings = self.node_settings.get(node)
        effective_model = self.model_for(node)
        # The configured size is a floor: a long trip's day plan may ask for more.
        effective_max_tokens = max(settings.max_tokens, max_tokens) if settings else max_tokens
        effective_effort = settings.effort if settings is not None else "medium"
        effective_timeout_s = (
            settings.timeout_s
            if settings is not None and settings.timeout_s is not None
            else timeout_s
        )

        use_envelope = tools is not None or (
            node in ("planner", "planner_repair") and issubclass(schema, DraftItinerary)
        )
        target_schema: type[BaseModel] = PlannerTurn if use_envelope else schema

        wire_schema = to_wire_schema(target_schema)
        wire_json = json.dumps(wire_schema, sort_keys=True, separators=(",", ":"))
        input_upper = input_token_upper_bound(system=system, user=user, wire_schema_json=wire_json)
        model_price = price_for(effective_model)
        reserve_amount = reservation_micro_usd(
            model_price, input_upper=input_upper, max_tokens=effective_max_tokens
        )
        allow_retry = not getattr(schema, "no_transport_retry", False)
        fallback_model = self.refusal_fallback_model if allow_retry else None
        if fallback_model:
            fb_price = price_for(fallback_model)
            reserve_amount += reservation_micro_usd(
                fb_price, input_upper=input_upper, max_tokens=effective_max_tokens
            )

        headers: dict[str, str] = {
            "x-api-key": self.api_key or "",
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        if fallback_model:
            headers["anthropic-beta"] = "server-side-fallback-2026-07-01"

        payload: dict[str, Any] = {
            "model": effective_model,
            "max_tokens": effective_max_tokens,
            "system": system,
            "messages": [{"role": "user", "content": user}],
            "output_config": {
                "effort": effective_effort,
                "format": {
                    "type": "json_schema",
                    "schema": wire_schema,
                },
            },
        }
        thinking_conf = self._format_thinking(effective_model, settings)
        if thinking_conf is not None:
            payload["thinking"] = thinking_conf
        if fallback_model:
            payload["fallbacks"] = [{"model": fallback_model}]

        # Retry loop: at most 1 retry (max 2 attempts)
        for attempt in range(2):
            rem = self._remaining_deadline()
            call_timeout_s = self._effective_timeout_for(node, effective_timeout_s, rem)
            if call_timeout_s is None:
                raise LLMTimeoutError("deadline exceeded before dispatch")

            # 1. Acquire gate FIRST
            acquired = self.gate.acquire(timeout_s=min(rem, 5.0))
            if not acquired:
                raise LLMProviderUnavailable("overloaded", reason="gate_timeout")

            gate_held = True
            sleep_s: float | None = None
            try:
                # Re-check deadline once gate acquired
                rem = self._remaining_deadline()
                call_timeout_s = self._effective_timeout_for(node, effective_timeout_s, rem)
                if call_timeout_s is None:
                    raise LLMTimeoutError("deadline exceeded after gate acquisition")

                # Count every actual attempt against plan-wide call ceiling
                self.budget.record_attempt()

                # 2. Reserve in ledger immediately before dispatch
                reservation_id = self.ledger.reserve(
                    plan_id=self.plan_id,
                    run_id=self.run_id,
                    role=self.role,
                    user_id=self.user_id,
                    node=node,
                    model=effective_model,
                    amount_micro_usd=reserve_amount,
                )

                rem = self._remaining_deadline()
                call_timeout_s = self._effective_timeout_for(node, effective_timeout_s, rem)
                if call_timeout_s is None:
                    self.ledger.release(reservation_id)
                    raise LLMTimeoutError("deadline exceeded before dispatch")
                client = self._get_client(call_timeout_s)
                try:
                    response = client.post(
                        f"{self.base_url}/v1/messages",
                        headers=headers,
                        json=payload,
                        timeout=call_timeout_s,
                    )
                except (httpx.TimeoutException, httpx.NetworkError) as exc:
                    self.ledger.mark_uncertain(reservation_id)
                    if isinstance(exc, httpx.TimeoutException):
                        raise LLMTimeoutError(f"{node} timed out") from None
                    raise LLMProviderUnavailable(
                        f"{node} connection error", reason="network_error"
                    ) from None

                status = response.status_code
                if status == 200:
                    try:
                        data = response.json()
                    except (ValueError, json.JSONDecodeError):
                        self.ledger.mark_uncertain(reservation_id)
                        raise LLMInvalidResponse(
                            f"invalid JSON response body from {node}"
                        ) from None
                    if not isinstance(data, dict):
                        self.ledger.mark_uncertain(reservation_id)
                        raise LLMInvalidResponse(f"invalid JSON response body from {node}")

                    billing = _settled_cost_for_response(data, effective_model)
                    if billing is None:
                        self.ledger.mark_uncertain(reservation_id)
                        raise LLMInvalidResponse(
                            f"missing or malformed usage in {node} response from provider"
                        )
                    usage, settled_cost = billing
                    self.ledger.settle(reservation_id, usage, settled_cost)

                    stop_reason = data.get("stop_reason")
                    if stop_reason == "refusal":
                        raise LLMRefusal("model declined request")
                    if stop_reason == "max_tokens":
                        raise LLMTruncated("model reached max_tokens limit")
                    if stop_reason == "schema_enforcement_failed":
                        raise LLMSchemaEnforcementFailed(
                            f"{node} response failed schema enforcement"
                        )

                    content_blocks = data.get("content", [])
                    raw_text = ""
                    for block in content_blocks:
                        if isinstance(block, dict) and block.get("type") == "text":
                            raw_text = block.get("text", "")
                            break
                    try:
                        parsed_json = json.loads(raw_text)
                    except json.JSONDecodeError as exc:
                        raise LLMInvalidResponse(f"invalid JSON from {node}: {exc}") from exc

                    if use_envelope:
                        turn = PlannerTurn.model_validate(parsed_json)
                        if turn.kind == "itinerary":
                            assert turn.itinerary is not None
                            return turn.itinerary
                        if turn.kind == "search":
                            assert turn.search_intent is not None
                            return turn.search_intent
                        raise LLMInvalidResponse("unexpected planner turn kind")

                    folded = from_wire(parsed_json, schema)
                    return schema.model_validate(folded)

                # HTTP error handling: release only when unbilled is confirmed.
                if status in _CONFIRMED_UNBILLED_STATUSES:
                    self.ledger.release(reservation_id)
                else:
                    self.ledger.mark_uncertain(reservation_id)
                error_body = self._redact_detail(response.text)
                try:
                    error_json = response.json()
                except Exception:
                    error_json = {}

                error_detail = error_json.get("error", {})
                error_code = (
                    error_detail.get("details", {}).get("error_code")
                    if isinstance(error_detail, dict)
                    else None
                )
                raw_msg = (
                    error_detail.get("message", "")
                    if isinstance(error_detail, dict)
                    else error_body
                )
                error_msg = self._redact_detail(raw_msg)

                if status == 429:
                    if error_code == "enforced_spend_limit_reached" or "spend_limit" in error_msg:
                        self.ledger.open_breaker(
                            "provider_spend_cap", "enforced_spend_limit_reached"
                        )
                        raise LLMBudgetExceeded(
                            "provider spend cap reached", scope="provider_spend_cap"
                        )

                    retry_after_str = response.headers.get("retry-after")
                    retry_after = (
                        float(retry_after_str)
                        if retry_after_str and retry_after_str.isdigit()
                        else 2.0
                    )
                    rem = self._remaining_deadline()
                    if (
                        allow_retry
                        and attempt == 0
                        and self._effective_timeout_for(
                            node, effective_timeout_s, rem - retry_after
                        )
                        is not None
                    ):
                        sleep_s = retry_after
                    else:
                        raise LLMProviderUnavailable("rate limit exceeded", reason="rate_limited")

                elif status == 400:
                    if "specified" in error_msg and "API usage limits" in error_msg:
                        self.ledger.open_breaker(
                            "workspace_spend_limit", "specified API usage limits"
                        )
                        raise LLMBudgetExceeded(
                            "workspace spend limit reached", scope="workspace_spend_limit"
                        )
                    if "Schema is too complex" in error_msg:
                        raise LLMSchemaRejected("Schema is too complex")
                    raise LLMCallError(f"HTTP 400 from {node}: {error_msg}")

                elif status in (401, 402, 403):
                    self.ledger.open_breaker(
                        "provider_auth_or_billing", f"HTTP {status}: {error_msg}"
                    )
                    raise LLMProviderUnavailable(
                        "provider auth or billing error", reason="auth_or_billing"
                    )

                elif status == 404:
                    raise LLMProviderUnavailable(
                        f"model {effective_model} not found: {error_msg}",
                        reason="model_not_found",
                    )

                elif status in (500, 502, 503, 504, 529):
                    rem = self._remaining_deadline()
                    if (
                        allow_retry
                        and attempt == 0
                        and self._effective_timeout_for(node, effective_timeout_s, rem - 2.0)
                        is not None
                    ):
                        sleep_s = 2.0
                    else:
                        raise LLMProviderUnavailable(
                            f"provider server error {status}: {error_msg}", reason="server_error"
                        )

                else:
                    raise LLMCallError(f"HTTP {status} from {node}: {error_body}")
            finally:
                if gate_held:
                    self.gate.release()
                    gate_held = False

            if sleep_s is not None:
                time.sleep(sleep_s)
                continue

        raise LLMProviderUnavailable("max retries exceeded", reason="retries_exhausted")
