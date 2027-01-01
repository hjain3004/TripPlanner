"""Static validated travel provider registry — spec 16 §7/§15.

Built as typed Python (mirroring the existing gateway/places/registry.py
precedent) rather than loaded from YAML, so no second registry-loading
mechanism is introduced in this codebase. Unknown cost means disabled:
``monthly_cost_minor`` has no default, so a caller that cannot state a
monthly ceiling cannot construct an enabled entry.
"""

from __future__ import annotations

import os
from typing import Literal

from pydantic import BaseModel, Field

from gateway.travel.errors import TravelGatewayError

_TRUTHY = {"1", "true", "yes", "on"}


def gondola_kill_switch_active() -> bool:
    return os.environ.get("TRIPWISE_GONDOLA_KILL_SWITCH", "").strip().lower() in _TRUTHY


def gondola_search_mode() -> Literal["hotels", "flights"]:
    mode = os.environ.get("TRIPWISE_GONDOLA_SEARCH_MODE", "hotels").strip().lower()
    if mode == "hotels":
        return "hotels"
    if mode == "flights":
        return "flights"
    raise ValueError("Gondola search mode must be hotels or flights")


def _gondola_live_enabled_from_env() -> bool:
    """Read-once, at registry-construction time only — never inside the
    adapter's call path. The kill switch overrides the live-enabled flag
    unconditionally, matching the parent milestone's explicit fail-safe
    ordering: TRIPWISE_GONDOLA_KILL_SWITCH always wins."""
    if gondola_kill_switch_active():
        return False
    return os.environ.get("TRIPWISE_GONDOLA_LIVE_ENABLED", "").strip().lower() in _TRUTHY


def _mcp_provider_enabled_from_env(prefix: str) -> bool:
    """Read-once kill-switch-first flag check for keyless student-profile MCPs."""
    if os.environ.get(f"TRIPWISE_{prefix}_KILL_SWITCH", "").strip().lower() in _TRUTHY:
        return False
    return os.environ.get(f"TRIPWISE_{prefix}_LIVE_ENABLED", "").strip().lower() in _TRUTHY


def gateway_kill_switch_active() -> bool:
    return os.environ.get("TRIPWISE_GATEWAY_KILL_SWITCH", "").strip().lower() in _TRUTHY


def gateway_live_enabled_from_env() -> bool:
    """Read-once pipeline gateway activation gate; kill switch wins unconditionally."""
    if gateway_kill_switch_active():
        return False
    return os.environ.get("TRIPWISE_GATEWAY_LIVE_ENABLED", "").strip().lower() in _TRUTHY


def live_prices_enabled() -> bool:
    """Whether a new trip will ask for real flight prices."""
    return gateway_live_enabled_from_env() and _mcp_provider_enabled_from_env("KIWI")


Domain = Literal["flight", "flight_trend", "hotel", "award", "fx", "poi"]
SourceMethod = Literal[
    "sample", "official_api", "provider_mcp", "community_mcp", "scraper_wrapper", "open_data"
]


class TravelProviderRegistryEntry(BaseModel):
    provider_id: str = Field(min_length=1)
    enabled: bool = False
    allowed_profiles: set[Literal["student_noncommercial", "commercial_production"]]
    domains: set[Domain]
    countries: set[str] | Literal["configured"] = "configured"
    source_method: SourceMethod
    live_data: bool = False
    monthly_cost_minor: int = Field(ge=0)
    priority: int = 100


class TravelProviderRegistry(BaseModel):
    entries: list[TravelProviderRegistryEntry] = Field(default_factory=list)

    def select_providers(
        self, *, active_profile: str, domain: Domain, country: str
    ) -> list[TravelProviderRegistryEntry]:
        eligible = []
        for entry in self.entries:
            if not entry.enabled:
                continue
            if active_profile not in entry.allowed_profiles:
                continue
            if domain not in entry.domains:
                continue
            if entry.countries != "configured" and country not in entry.countries:
                continue
            eligible.append(entry)
        eligible.sort(key=lambda e: (e.priority, e.provider_id))
        return eligible

    def get_entry(self, provider_id: str) -> TravelProviderRegistryEntry:
        for entry in self.entries:
            if entry.provider_id == provider_id:
                return entry
        raise TravelGatewayError("provider_unavailable", f"Unknown provider_id: {provider_id}")


def get_default_travel_registry() -> TravelProviderRegistry:
    sample = TravelProviderRegistryEntry(
        provider_id="sample_travel_adapter",
        enabled=True,
        allowed_profiles={"student_noncommercial", "commercial_production"},
        domains={"flight", "hotel", "award"},
        countries="configured",
        source_method="sample",
        live_data=False,
        monthly_cost_minor=0,
        priority=999,
    )
    gondola = TravelProviderRegistryEntry(
        provider_id="gondola",
        enabled=_gondola_live_enabled_from_env(),
        allowed_profiles={"student_noncommercial"},
        domains={"flight", "hotel", "flight_trend"},
        countries="configured",
        source_method="provider_mcp",
        live_data=True,
        monthly_cost_minor=0,
        priority=500,
    )
    seats_aero = TravelProviderRegistryEntry(
        provider_id="seats_aero",
        enabled=_mcp_provider_enabled_from_env("SEATS_AERO"),
        allowed_profiles={"student_noncommercial"},
        domains={"award"},
        countries="configured",
        source_method="provider_mcp",
        live_data=False,
        monthly_cost_minor=0,
        priority=400,
    )
    trivago = TravelProviderRegistryEntry(
        provider_id="trivago",
        enabled=_mcp_provider_enabled_from_env("TRIVAGO"),
        allowed_profiles={"student_noncommercial"},
        domains={"hotel"},
        countries="configured",
        source_method="provider_mcp",
        live_data=True,
        monthly_cost_minor=0,
        priority=410,
    )
    kiwi = TravelProviderRegistryEntry(
        provider_id="kiwi",
        enabled=_mcp_provider_enabled_from_env("KIWI"),
        allowed_profiles={"student_noncommercial"},
        domains={"flight"},
        countries="configured",
        source_method="provider_mcp",
        live_data=True,
        monthly_cost_minor=0,
        priority=420,
    )
    return TravelProviderRegistry(entries=[sample, gondola, seats_aero, trivago, kiwi])
