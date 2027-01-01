"""Factory and process-wide dispatch limiter for LLM clients.

Design: docs/superpowers/specs/2026-11-11-runtime-llm-design.md sections 5, 7.3.
"""

from __future__ import annotations

import os
import threading
from collections.abc import Mapping
from typing import Literal

import httpx

from agents.claude_client import (
    AnthropicMessagesClient,
    AnthropicNodeSettings,
    DispatchGate,
    PlanBudget,
)
from agents.config import AnthropicNodeConfig, load_agent_config
from agents.llm import (
    HostedFreeTier,
    LLMClient,
    LLMNotConfigured,
    LLMProviderUnavailable,
    LLMSignInRequired,
    RefusalLLMClient,
    ScriptedLLMClient,
)
from agents.llm_budget import (
    NODE_MODEL_ENV_VARS,
    LLMSpendLedger,
    SpendCaps,
    price_for,
    spend_ledger_path,
)
from agents.no_model import DeterministicLLMClient

LLMProvider = Literal[
    "deterministic", "scripted", "replay", "openai_compatible", "anthropic"
]
# Planning by fixed rules, with no model and no network. `scripted` is the older name for running
# without a model; from the environment it never had any scripts, so every plan failed. Tests that
# script responses build ``ScriptedLLMClient`` themselves.
NO_MODEL_PROVIDERS = frozenset({"deterministic", "scripted"})
LLMRole = Literal["pipeline", "interview", "post_plan"]


DEFAULT_MAX_CONCURRENT_DISPATCH = 16


class ThreadingDispatchGate:
    """One process-wide BoundedSemaphore gating all concurrent model dispatches."""

    def __init__(self, max_concurrent: int = 2) -> None:
        self._semaphore = threading.BoundedSemaphore(max(1, max_concurrent))
        self._max_concurrent = max(1, max_concurrent)

    def acquire(self, timeout_s: float) -> bool:
        return self._semaphore.acquire(timeout=max(0.0, timeout_s))

    def release(self) -> None:
        try:
            self._semaphore.release()
        except ValueError:
            pass  # Avoid crash if release is called more times than acquire


_GLOBAL_GATE: ThreadingDispatchGate | None = None
_GATE_LOCK = threading.Lock()


def get_dispatch_gate(max_concurrent: int = 2) -> ThreadingDispatchGate:
    global _GLOBAL_GATE
    with _GATE_LOCK:
        if _GLOBAL_GATE is None:
            _GLOBAL_GATE = ThreadingDispatchGate(max_concurrent)
        return _GLOBAL_GATE


def reset_dispatch_gate() -> None:
    global _GLOBAL_GATE
    with _GATE_LOCK:
        _GLOBAL_GATE = None


def two_call_planner_enabled(env: Mapping[str, str] = os.environ) -> bool:
    """One planner call and code checks, no search loop or AI critic. Off unless set to on."""
    return env.get("TRIPWISE_TWO_CALL_PLANNER", "").strip().lower() == "on"


def build_no_cost_client() -> LLMClient:
    """The client for planning without a model: no network, no credential, no cost."""
    return DeterministicLLMClient()


def build_llm_client(
    role: LLMRole = "pipeline",
    *,
    plan_id: str | None = None,
    run_id: str | None = None,
    user_id: str | None = None,
    env: Mapping[str, str] = os.environ,
    gate: DispatchGate | None = None,
    ledger: LLMSpendLedger | None = None,
    http_client: httpx.Client | None = None,
    budget: PlanBudget | None = None,
    deadline: float | None = None,
) -> LLMClient:
    """Single factory building the configured LLM client.

    Never crashes on startup if nothing is configured: returns a client that fails
    with a typed error at call time.
    """
    provider = env.get("TRIPWISE_LLM_PROVIDER", "").strip().lower() or "openai_compatible"
    # Checked before the kill switch, which stops model calls: this mode makes none.
    if provider in NO_MODEL_PROVIDERS:
        return build_no_cost_client()

    if env.get("TRIPWISE_LLM_KILL_SWITCH", "").strip() == "1":
        return RefusalLLMClient(
            LLMProviderUnavailable("LLM kill switch is active", reason="kill_switch")
        )

    # Model calls in flight at once in this process. 16 keeps up with its share of 50 plans
    # running site-wide; Anthropic's own per-minute limits still apply on top.
    max_concurrent_str = env.get(
        "TRIPWISE_LLM_MAX_CONCURRENT_DISPATCH", str(DEFAULT_MAX_CONCURRENT_DISPATCH)
    ).strip()
    max_concurrent = (
        int(max_concurrent_str)
        if max_concurrent_str.isdigit() and int(max_concurrent_str) > 0
        else DEFAULT_MAX_CONCURRENT_DISPATCH
    )
    dispatch_gate = gate or get_dispatch_gate(max_concurrent)

    if provider == "replay":
        return ScriptedLLMClient({})

    if provider == "anthropic":
        # Claude plans the trip, runs the interview and reads changes asked for in words,
        # all under the same spending caps.
        if role not in ("pipeline", "interview", "post_plan"):
            return RefusalLLMClient(
                LLMProviderUnavailable(
                    f"Anthropic provider is not enabled for role {role!r}", reason="role_disabled"
                )
            )

        # Enforce explicit no-overage confirmation guard (§6.1)
        if env.get("TRIPWISE_ANTHROPIC_PREPAID_NO_OVERAGE_CONFIRMED", "").strip() != "1":
            return RefusalLLMClient(
                LLMNotConfigured(
                    "TRIPWISE_ANTHROPIC_PREPAID_NO_OVERAGE_CONFIRMED=1 is required "
                    "(operator attestation that provider workspace spend limit is set)"
                )
            )

        # A paid model needs a user to charge the per-user cap to; there is no setting around it.
        if user_id is None:
            return RefusalLLMClient(
                LLMSignInRequired(
                    "Sign-in required for planning; paid model dispatch is reserved for users"
                )
            )

        caps = SpendCaps.from_env(env)
        db_path = spend_ledger_path(env)
        spend_ledger = ledger or LLMSpendLedger(db_path, caps)

        model = env.get("TRIPWISE_ANTHROPIC_MODEL", "claude-sonnet-5-5").strip()
        price_for(model)
        node_models: dict[str, str] = {}
        for node_name, env_var in NODE_MODEL_ENV_VARS.items():
            override = env.get(env_var, "").strip()
            if override:
                price_for(override)
                node_models[node_name] = override
        api_key = env.get("ANTHROPIC_API_KEY", "").strip()
        refusal_fallback = env.get("TRIPWISE_ANTHROPIC_REFUSAL_FALLBACK_MODEL", "").strip() or None
        if refusal_fallback is not None:
            if refusal_fallback.startswith("claude-haiku-"):
                raise ValueError(
                    "Haiku models are not supported as a server-side refusal fallback by Anthropic"
                )
            price_for(refusal_fallback)

        node_settings: dict[str, AnthropicNodeSettings] = {}
        cfg = load_agent_config()
        raw_anthropic = getattr(cfg, "anthropic", None)
        if raw_anthropic is not None:
            if not isinstance(raw_anthropic, dict):
                raise ValueError("anthropic config section must be a mapping")
            for node_name, node_val in raw_anthropic.items():
                if isinstance(node_val, AnthropicNodeSettings):
                    node_settings[node_name] = node_val
                elif isinstance(node_val, AnthropicNodeConfig):
                    node_settings[node_name] = AnthropicNodeSettings(
                        max_tokens=node_val.max_tokens,
                        effort=node_val.effort,
                        thinking=node_val.thinking,
                        timeout_s=node_val.timeout_s,
                    )
                elif isinstance(node_val, dict):
                    node_settings[node_name] = AnthropicNodeSettings(**node_val)
                else:
                    raise TypeError(
                        f"unsupported anthropic node config for {node_name!r}: "
                        f"{type(node_val).__name__}"
                    )

        return AnthropicMessagesClient(
            model=model,
            ledger=spend_ledger,
            gate=dispatch_gate,
            plan_id=plan_id,
            run_id=run_id,
            user_id=user_id,
            role=role,
            node_settings=node_settings,
            node_models=node_models,
            api_key=api_key,
            http_client=http_client,
            budget=budget,
            deadline=deadline,
            refusal_fallback_model=refusal_fallback,
        )

    # Default: openai_compatible (HostedFreeTier)
    if role == "interview":
        cost = env.get("TRIPWISE_INTERVIEW_LLM_COST_MICRO_USD", "0").strip()
        confirmed = env.get("TRIPWISE_INTERVIEW_LLM_ZERO_SPEND_CONFIRMED", "").strip() == "1"
        if not confirmed or cost != "0":
            return ScriptedLLMClient({})
        client = HostedFreeTier(max_retries=0, gate=dispatch_gate)
        model = env.get("TRIPWISE_INTERVIEW_LLM_MODEL", "").strip() or (client.model or "")
        if model:
            client.model = model
            client.models = [model]
        client.max_calls = 1
        return client

    if role == "post_plan":
        cost = env.get("TRIPWISE_POST_PLAN_LLM_COST_MICRO_USD", "0").strip()
        confirmed = env.get("TRIPWISE_POST_PLAN_LLM_ZERO_SPEND_CONFIRMED", "").strip() == "1"
        if not confirmed or cost != "0":
            return ScriptedLLMClient({})
        client = HostedFreeTier(max_retries=0, gate=dispatch_gate)
        model = env.get("TRIPWISE_POST_PLAN_LLM_MODEL", "").strip() or (client.model or "")
        if model:
            client.model = model
            client.models = [model]
        client.max_calls = 1
        return client

    return HostedFreeTier(gate=dispatch_gate)
