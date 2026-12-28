"""Authenticated confirmed-brief handoff into the bounded gateway."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from functools import partial
from pathlib import Path

from accounts.store import AccountStore
from agents.confirmed_trip import compile_confirmed_input, hotel_area_center
from agents.models import TripIntakeRequest
from api.job_manager import job_manager
from gateway.travel.adapters.sample import SampleAdapter
from gateway.travel.live_orchestrator import (
    GatewayProviderFactories,
    _build_default_kiwi,
    _build_default_seats_aero,
    _build_default_trivago,
)
from gateway.travel.protocol import TravelProviderAdapter
from gateway.travel.registry import (
    TravelProviderRegistryEntry,
    gateway_live_enabled_from_env,
    get_default_travel_registry,
)
from gateway.travel.service import TravelInventoryService
from planning.contracts import PlanningSession


def build_travel_service(
    kb: object,
    *,
    plan_id: str,
    now: Callable[[], datetime],
    country: str = "IN",
    gondola_hotel_adapter: TravelProviderAdapter | None = None,
    gondola_adapter: TravelProviderAdapter | None = None,
    openbnb_adapter: TravelProviderAdapter | None = None,
    gateway_factories: GatewayProviderFactories | None = None,
    gateway_budget_db_path: Path | str | None = None,
) -> TravelInventoryService:
    """Default sample inventory, plus explicitly enabled Gondola evidence.

    An injected adapter is for controlled replay. It never sets an environment
    flag or creates credentials. Production startup's activation guard remains.
    """
    from core.db import KnowledgeBase
    from gateway.travel.adapters.gondola.dated_hotel_adapter import build_keychain_gondola_adapter
    from gateway.travel.registry import gondola_kill_switch_active, gondola_search_mode

    if not isinstance(kb, KnowledgeBase):
        raise TypeError("confirmed planning requires a KnowledgeBase")
    if gondola_adapter is not None and gondola_hotel_adapter is not None:
        raise ValueError("Supply one Gondola replay adapter")
    injected = gondola_adapter or gondola_hotel_adapter
    current = now()
    adapter = SampleAdapter(kb, now=lambda: current)
    registry = get_default_travel_registry().model_copy(deep=True)
    adapters: dict[str, TravelProviderAdapter] = {"sample_travel_adapter": adapter}
    if gateway_live_enabled_from_env():
        factories = gateway_factories or GatewayProviderFactories()
        if registry.get_entry("kiwi").enabled:
            builder = factories.kiwi or _build_default_kiwi
            adapters["kiwi"] = builder(plan_id, now, True, gateway_budget_db_path)
        if registry.get_entry("trivago").enabled:
            if factories.trivago is not None:
                adapters["trivago"] = factories.trivago(plan_id, now, True, gateway_budget_db_path)
            else:
                adapters["trivago"] = _build_default_trivago(
                    plan_id,
                    now,
                    True,
                    gateway_budget_db_path,
                    market_country=country,
                    area_center=partial(hotel_area_center, kb),
                )
        if registry.get_entry("seats_aero").enabled:
            award_builder = factories.seats_aero or _build_default_seats_aero
            adapters["seats_aero"] = award_builder(plan_id, now, True, gateway_budget_db_path)
    from gateway.travel.live_orchestrator import _openbnb_env_enabled

    if gateway_live_enabled_from_env() and _openbnb_env_enabled() and openbnb_adapter is not None:
        if openbnb_adapter.capabilities.provider_id != "openbnb":
            raise ValueError("Rental adapter must identify OpenBnB")
        adapters["openbnb"] = openbnb_adapter
        registry.entries.append(
            TravelProviderRegistryEntry(
                provider_id="openbnb",
                enabled=True,
                allowed_profiles={"student_noncommercial"},
                domains={"hotel"},
                countries="configured",
                source_method="scraper_wrapper",
                live_data=False,
                monthly_cost_minor=0,
                priority=800,
            )
        )
    gondola_entry = registry.get_entry("gondola")
    if not gondola_kill_switch_active() and (gondola_entry.enabled or injected is not None):
        if injected is not None:
            if injected.capabilities.provider_id != "gondola":
                raise ValueError("Gondola replay adapter must identify its provider")
            adapters["gondola"] = injected
        else:
            adapters["gondola"] = build_keychain_gondola_adapter(
                plan_id=plan_id, now=now, mode=gondola_search_mode()
            )
    registry.entries = [
        entry.model_copy(update={"enabled": entry.provider_id in adapters})
        for entry in registry.entries
    ]
    return TravelInventoryService(
        registry=registry,
        adapters=adapters,
        plan_id=plan_id,
        country=country,
        now=now,
    )


def start_confirmed_job(session: PlanningSession, job_id: str) -> None:
    """Dispatch the worker for one owner-bound job whose row is already committed.

    The caller creates the durable job record first (``job_manager.create_job(..., store=)``);
    this only builds the inputs from the persisted snapshot and starts the single worker thread.
    """
    if not session.confirmed_briefs:
        raise ValueError("confirmed brief is required")
    from agents.llm_factory import build_llm_client
    from api.main import (
        _run_job,
        app,
        get_booking_date,
        get_kb,
        get_llm,
        get_place_registry,
        get_trace_dir,
        get_weather_context_service,
    )

    snapshot = session.confirmed_briefs[-1]
    confirmed = compile_confirmed_input(snapshot)
    plan_id = f"{session.id}:revision:{snapshot.revision}"
    service = build_travel_service(
        get_kb(),
        plan_id=plan_id,
        country=session.home.home_country,
        now=lambda: datetime.now(UTC),
    )
    request = TripIntakeRequest(raw_request=confirmed.raw_request, wallet=session.wallet)
    current_llm = (
        app.dependency_overrides[get_llm]() if get_llm in app.dependency_overrides else get_llm()
    )
    from agents.claude_client import AnthropicMessagesClient
    from agents.llm import RefusalLLMClient

    if isinstance(current_llm, (RefusalLLMClient, AnthropicMessagesClient)):
        planning_llm = build_llm_client("pipeline", plan_id=job_id, user_id=session.user_id)
    else:
        planning_llm = current_llm
    import threading

    thread = threading.Thread(
        target=_run_job,
        args=(
            job_id,
            request,
            get_kb(),
            planning_llm,
            get_place_registry(),
            get_booking_date(),
            get_trace_dir(),
        ),
        kwargs={
            "confirmed_input": confirmed,
            "inventory_service": service,
            "weather_service": get_weather_context_service(),
            "owner_id": session.user_id,
        },
        daemon=True,
    )
    thread.start()


def resolve_inventory_context(
    *, user_id: str, session_id: str, job_id: str, store: AccountStore
) -> object:
    """Resolve ownership before a future scoped edit/refresh operation."""
    state = job_manager.get_job(job_id, store)
    if state is None or state.owner_id != user_id or state.session_id != session_id:
        raise LookupError("inventory context not found")
    return state
