"""Startup validation of genuinely required deployment configuration.

Only configuration whose absence or malformation would make the process unsafe or
unable to hold state is validated. Provider credentials are deliberately NOT
required: sample mode must start with none of them set.

Every message names a variable and a fixed problem - never a value - so a
misconfigured secret cannot be echoed into logs or an HTTP response.

Run as ``python -m api.runtime_config`` (the container entrypoint does) or let the
FastAPI lifespan call :func:`assert_valid_runtime_config`.
"""

from __future__ import annotations

import os
import sys
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from api.clerk_auth import auth_provider
from api.clerk_auth import settings_problems as clerk_problems

ENV_NAME = "TRIPWISE_ENV"
_ENVIRONMENTS = frozenset({"development", "production"})
_TRUTHY = frozenset({"1", "true", "yes", "on"})
# "deterministic" plans by fixed rules: no model, no credential, no network, no cost.
_LLM_PROVIDERS = frozenset(
    {"deterministic", "scripted", "replay", "openai_compatible", "anthropic"}
)
# (provider id, enable flag, kill switch) for every provider that could ever be made live.
LIVE_PROVIDER_FLAGS: tuple[tuple[str, str, str], ...] = (
    ("gondola", "TRIPWISE_GONDOLA_LIVE_ENABLED", "TRIPWISE_GONDOLA_KILL_SWITCH"),
    ("openbnb", "TRIPWISE_OPENBNB_ENABLED", "TRIPWISE_OPENBNB_KILL_SWITCH"),
    ("open_meteo", "TRIPWISE_OPEN_METEO_ENABLED", "TRIPWISE_OPEN_METEO_KILL_SWITCH"),
    ("kiwi", "TRIPWISE_KIWI_LIVE_ENABLED", "TRIPWISE_KIWI_KILL_SWITCH"),
    ("trivago", "TRIPWISE_TRIVAGO_LIVE_ENABLED", "TRIPWISE_TRIVAGO_KILL_SWITCH"),
    ("seats_aero", "TRIPWISE_SEATS_AERO_LIVE_ENABLED", "TRIPWISE_SEATS_AERO_KILL_SWITCH"),
    ("tripadvisor", "TRIPWISE_TRIPADVISOR_LIVE_ENABLED", "TRIPWISE_TRIPADVISOR_KILL_SWITCH"),
)

# The live providers the public site may use (owner, 2027-01-01: live prices on in production).
# Each has timeouts, a call budget and a circuit breaker, and a plan still finishes with a note
# when one is down. The relay in deploy/egress/nginx.conf lets exactly their hosts out.
PUBLIC_SITE_LIVE_PROVIDERS: frozenset[str] = frozenset({"kiwi", "trivago", "seats_aero"})


@dataclass(frozen=True)
class ConfigIssue:
    variable: str
    problem: str


class ConfigError(RuntimeError):
    def __init__(self, issues: list[ConfigIssue]) -> None:
        self.issues = issues
        detail = "; ".join(f"{i.variable}: {i.problem}" for i in issues)
        super().__init__(f"invalid runtime configuration - {detail}")


def is_production(env: Mapping[str, str] | None = None) -> bool:
    source = os.environ if env is None else env
    return source.get(ENV_NAME, "").strip().lower() == "production"


def _truthy(env: Mapping[str, str], name: str) -> bool:
    return env.get(name, "").strip().lower() in _TRUTHY


def flagged_live_providers(env: Mapping[str, str] | None = None) -> list[str]:
    """Providers whose enable flag is set and not overridden by their kill switch.

    Flag-level only: this lets the API layer report activation state without
    importing a provider package.
    """
    source = os.environ if env is None else env
    return sorted(
        provider_id
        for provider_id, enable, kill in LIVE_PROVIDER_FLAGS
        if _truthy(source, enable) and not _truthy(source, kill)
    )


def _check_data_dir(raw: str) -> str | None:
    path = Path(raw)
    if not path.is_absolute():
        return "must be an absolute path"
    if not path.is_dir():
        return "must be an existing directory"
    try:
        with tempfile.TemporaryFile(dir=path):
            pass
    except OSError:
        return "must be writable by the application user"
    return None


def _check_origin(origin: str) -> bool:
    """An origin is scheme://host[:port] - no path (not even a trailing slash, which
    Starlette's exact-match CORS would never match), query, fragment or wildcard."""
    try:
        parsed = urlparse(origin)
        parsed.port  # noqa: B018 - raises ValueError for a malformed port
    except ValueError:
        return False
    return (
        origin.isascii()
        and parsed.scheme in {"http", "https"}
        and bool(parsed.hostname)
        and "*" not in origin
        and parsed.path == ""
        and not (parsed.params or parsed.query or parsed.fragment)
    )


def validate_runtime_config(env: Mapping[str, str] | None = None) -> list[ConfigIssue]:
    source = os.environ if env is None else env
    issues: list[ConfigIssue] = []

    mode = source.get(ENV_NAME, "").strip().lower()
    if mode and mode not in _ENVIRONMENTS:
        issues.append(ConfigIssue(ENV_NAME, "must be 'development' or 'production'"))
    production = mode == "production"

    data_dir = source.get("TRIPWISE_DATA_DIR", "").strip()
    if production and not data_dir:
        issues.append(ConfigIssue("TRIPWISE_DATA_DIR", "is required in production"))
    elif data_dir:
        problem = _check_data_dir(data_dir)
        if problem:
            issues.append(ConfigIssue("TRIPWISE_DATA_DIR", problem))

    origins = source.get("TRIPWISE_CORS_ORIGINS")
    if origins is not None:
        entries = [o.strip() for o in origins.split(",")]
        if not any(entries) or not all(_check_origin(o) for o in entries if o):
            issues.append(
                ConfigIssue(
                    "TRIPWISE_CORS_ORIGINS",
                    "must be a comma-separated list of http(s) origins without wildcards or paths",
                )
            )

    max_calls = source.get("TRIPWISE_LLM_MAX_CALLS")
    if max_calls is not None:
        text = max_calls.strip()
        if not (text.isascii() and text.isdigit()) or int(text) < 1:
            issues.append(ConfigIssue("TRIPWISE_LLM_MAX_CALLS", "must be a positive integer"))

    for name in (
        "TRIPWISE_ANONYMOUS_PLANNING",
        "TRIPWISE_RATE_LIMITS",
        "TRIPWISE_TWO_CALL_PLANNER",
    ):
        if source.get(name, "").strip().lower() not in {"", "on", "off"}:
            issues.append(ConfigIssue(name, "must be 'on' or 'off'"))
    if production and source.get("TRIPWISE_RATE_LIMITS", "").strip().lower() == "off":
        issues.append(ConfigIssue("TRIPWISE_RATE_LIMITS", "cannot be 'off' in production"))
    if source.get("TRIPWISE_BEHIND_PROXY", "").strip() not in {"", "0", "1"}:
        issues.append(ConfigIssue("TRIPWISE_BEHIND_PROXY", "must be '1' or '0'"))
    for name in (
        "TRIPWISE_MAX_PLANNING_JOBS",
        "TRIPWISE_MAX_PLANNING_JOBS_PER_USER",
        "TRIPWISE_PLANNING_QUEUE_WAIT_S",
        "TRIPWISE_WEB_WORKERS",
    ):
        text = source.get(name, "").strip()
        if text and not (text.isascii() and text.isdigit() and int(text) >= 1):
            issues.append(ConfigIssue(name, "must be a positive integer"))
    queue_max = source.get("TRIPWISE_PLANNING_QUEUE_MAX", "").strip()
    if queue_max and not (queue_max.isascii() and queue_max.isdigit()):
        issues.append(ConfigIssue("TRIPWISE_PLANNING_QUEUE_MAX", "must be a whole number"))
    database = source.get("TRIPWISE_DATABASE_URL", "").strip()
    if database:
        from storage.database import DatabaseConfigError, normalize_url

        try:
            normalize_url(database)
        except DatabaseConfigError:
            issues.append(ConfigIssue("TRIPWISE_DATABASE_URL", "must be a PostgreSQL URL"))
    workers = source.get("TRIPWISE_WEB_WORKERS", "").strip()
    if workers.isascii() and workers.isdigit() and int(workers) > 1:
        # Several processes share plans, slots and ledgers only through PostgreSQL, and
        # signed-out plans live in one process's memory.
        if not database:
            issues.append(
                ConfigIssue("TRIPWISE_WEB_WORKERS", "above 1 needs TRIPWISE_DATABASE_URL")
            )
        if source.get("TRIPWISE_ANONYMOUS_PLANNING", "").strip().lower() == "on":
            issues.append(
                ConfigIssue(
                    "TRIPWISE_WEB_WORKERS", "above 1 needs TRIPWISE_ANONYMOUS_PLANNING off"
                )
            )

    llm_provider = source.get("TRIPWISE_LLM_PROVIDER", "").strip().lower()
    if llm_provider and llm_provider not in _LLM_PROVIDERS:
        # A typo must not silently become a different mode.
        issues.append(
            ConfigIssue(
                "TRIPWISE_LLM_PROVIDER", "must be one of: " + ", ".join(sorted(_LLM_PROVIDERS))
            )
        )
    if llm_provider == "anthropic":
        if not source.get("ANTHROPIC_API_KEY", "").strip():
            issues.append(
                ConfigIssue(
                    "ANTHROPIC_API_KEY",
                    "is required when TRIPWISE_LLM_PROVIDER is 'anthropic'",
                )
            )
        if source.get("TRIPWISE_ANTHROPIC_PREPAID_NO_OVERAGE_CONFIRMED", "").strip() != "1":
            issues.append(
                ConfigIssue(
                    "TRIPWISE_ANTHROPIC_PREPAID_NO_OVERAGE_CONFIRMED",
                    "must be '1' when TRIPWISE_LLM_PROVIDER is 'anthropic' "
                    "(operator attestation that provider workspace spend limit is set)",
                )
            )
        cap_vars = (
            "TRIPWISE_LLM_CAP_PER_PLAN_MICRO_USD",
            "TRIPWISE_LLM_CAP_PER_DAY_MICRO_USD",
            "TRIPWISE_LLM_CAP_PER_MONTH_MICRO_USD",
            "TRIPWISE_LLM_CAP_LIFETIME_MICRO_USD",
            "TRIPWISE_LLM_PAID_PLANS_PER_USER_PER_DAY",
        )
        for var in cap_vars:
            raw = source.get(var, "").strip()
            if not raw.isdigit() or int(raw) <= 0:
                issues.append(
                    ConfigIssue(
                        var,
                        "must be a positive integer when TRIPWISE_LLM_PROVIDER is 'anthropic'",
                    )
                )
        model = source.get("TRIPWISE_ANTHROPIC_MODEL", "claude-sonnet-5-5").strip()
        from agents.llm_budget import NODE_MODEL_ENV_VARS, PRICE_TABLE

        if model not in PRICE_TABLE:
            issues.append(
                ConfigIssue(
                    "TRIPWISE_ANTHROPIC_MODEL",
                    "must be a model in the price table",
                )
            )
        for var in NODE_MODEL_ENV_VARS.values():
            override = source.get(var, "").strip()
            if override and override not in PRICE_TABLE:
                issues.append(
                    ConfigIssue(
                        var,
                        "must be a model in the price table",
                    )
                )
        fallback = source.get("TRIPWISE_ANTHROPIC_REFUSAL_FALLBACK_MODEL", "").strip()
        if fallback:
            if fallback.startswith("claude-haiku-"):
                issues.append(
                    ConfigIssue(
                        "TRIPWISE_ANTHROPIC_REFUSAL_FALLBACK_MODEL",
                        "Haiku models are not supported as a server-side refusal fallback",
                    )
                )
            elif fallback not in PRICE_TABLE:
                issues.append(
                    ConfigIssue(
                        "TRIPWISE_ANTHROPIC_REFUSAL_FALLBACK_MODEL",
                        "must be a model in the price table",
                    )
                )

    raw_provider = source.get("TRIPWISE_AUTH_PROVIDER", "").strip().lower()
    if raw_provider not in {"", "local", "clerk"}:
        issues.append(ConfigIssue("TRIPWISE_AUTH_PROVIDER", "must be 'local' or 'clerk'"))
    elif auth_provider(source) == "clerk":
        issues.extend(ConfigIssue(name, problem) for name, problem in clerk_problems(source))
        key = source.get("TRIPWISE_CLERK_PUBLISHABLE_KEY", "").strip()
        if production and key.startswith("pk_test_"):
            # A development instance: capped users, a banner, and a host the public site's
            # Content-Security-Policy does not allow.
            issues.append(
                ConfigIssue("TRIPWISE_CLERK_PUBLISHABLE_KEY", "production needs the pk_live_ key")
            )

    if production:
        flagged = flagged_live_providers(source)
        for provider_id, enable, _kill in LIVE_PROVIDER_FLAGS:
            if provider_id in flagged and provider_id not in PUBLIC_SITE_LIVE_PROVIDERS:
                issues.append(
                    ConfigIssue(
                        enable,
                        "this live provider is not reviewed for the public site; only "
                        + ", ".join(sorted(PUBLIC_SITE_LIVE_PROVIDERS))
                        + " are",
                    )
                )
        if any(p in flagged for p in PUBLIC_SITE_LIVE_PROVIDERS) and not _truthy(
            source, "TRIPWISE_GATEWAY_LIVE_ENABLED"
        ):
            issues.append(
                ConfigIssue(
                    "TRIPWISE_GATEWAY_LIVE_ENABLED",
                    "must be on when a live flight, hotel or award provider is on",
                )
            )
        # Other ways a live (network-reaching) capability would be switched on.
        # The interview and post-plan roles use the same model and caps as planning.
        if source.get("TRIPWISE_TRIPADVISOR_API_KEY", "").strip() and not _truthy(
            source, "TRIPWISE_TRIPADVISOR_KILL_SWITCH"
        ):
            issues.append(
                ConfigIssue(
                    "TRIPWISE_TRIPADVISOR_API_KEY",
                    "a Tripadvisor credential is not usable in the sample-mode profile",
                )
            )
    return issues


def assert_valid_runtime_config(env: Mapping[str, str] | None = None) -> None:
    issues = validate_runtime_config(env)
    if issues:
        raise ConfigError(issues)


def main() -> int:
    issues = validate_runtime_config()
    if not issues:
        return 0
    print("invalid runtime configuration:", file=sys.stderr)
    for issue in issues:
        print(f"  {issue.variable}: {issue.problem}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
