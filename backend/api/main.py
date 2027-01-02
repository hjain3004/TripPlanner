from __future__ import annotations

import logging
import os
import re
import threading
from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.exc import OperationalError

import accounts.db as accounts_db
from accounts.models import User, normalize_new_email
from accounts.passwords import check_new_password
from accounts.store import AccountStore, DuplicateEmailError
from agents.claude_client import AnthropicMessagesClient
from agents.confirmed_trip import ConfirmedTripInput
from agents.llm import LLMCallError, LLMClient, RefusalLLMClient, llm_error_code
from agents.llm_factory import build_llm_client, two_call_planner_enabled
from agents.models import (
    FinalReport,
    PipelineStatus,
    PlaceSearchRequest,
    PlaceSearchResponse,
    PlanJobStatus,
    RecomputeRequest,
    RefreshProseRequest,
    TripIntakeRequest,
)
from agents.pipeline import run_pipeline
from agents.recompute import recompute_itinerary, refresh_prose
from agents.refinements import RefinementLimitReached
from agents.search import search_catalog_places
from agents.trace import prune_traces
from api.access import OPEN_ROUTE_RESPONSES, open_route, optional_user, signed_out_llm
from api.account import MAX_PASSWORD, MIN_PASSWORD, forget_spend
from api.account import router as account_router
from api.acquisition import router as acquisition_router
from api.advisor import router as advisor_router
from api.auth import (
    CSRF_COOKIE,
    CSRF_HEADER,
    SESSION_COOKIE,
    clear_session_cookies,
    csrf_token_for,
    current_user,
    get_store,
    now_utc,
    require_csrf,
    set_csrf_cookie,
    set_session_cookies,
)
from api.clerk_auth import identity_from_request as clerk_identity
from api.clerk_auth import load_settings as load_clerk_settings
from api.clerk_auth import local_user_id as clerk_user_id
from api.clerk_auth import uses_clerk
from api.conversation import router as conversation_router
from api.health import router as health_router
from api.job_manager import QUEUE_TIMEOUT_MESSAGE, JobCancelledError, job_manager
from api.limits import (
    PLANNING_LIMIT_RESPONSES,
    RATE_LIMIT_RESPONSES,
    RequestGuardMiddleware,
    enforce_rate,
    planning_slot,
)
from api.opt_v2 import router as opt_v2_router
from api.plan_options import router as plan_options_router
from api.planning_messages import (
    CONFIRMED_ERROR_MESSAGE,
    clarification_messages,
    job_error_message,
)
from api.post_plan import router as post_plan_router
from api.runtime_config import assert_valid_runtime_config
from api.saved_trips import router as saved_trips_router
from api.tripadvisor_routes import router as tripadvisor_router
from api.wallet import router as wallet_router
from api.welcome import router as welcome_router
from core.db import DB_PATH, KnowledgeBase, load_seeded_kb
from core.runtime_paths import state_path
from core.strict import WholeNumbers
from gateway.catalog.regions import get_region
from gateway.places.protocol import PlaceProviderAdapter
from gateway.places.registry import ProviderRegistry, get_default_place_registry
from gateway.travel.mcp_readonly import live_search_owner
from gateway.travel.product import refresh_inventory_freshness
from gateway.travel.service import TravelInventoryService
from gateway.weather.adapter import OpenMeteoWeatherAdapter
from gateway.weather.budget import WeatherCallBudget
from gateway.weather.contracts import WeatherLocation, plain_label
from gateway.weather.errors import WeatherGatewayError
from gateway.weather.planning import WeatherContextService
from gateway.weather.registry import (
    WeatherProviderRegistry,
    build_weather_adapter,
    get_default_weather_registry,
)
from gateway.weather.stdio_transport import StdioWeatherTransport, pinned_upstream_launch
from gateway.weather.transport import ToolResult, WeatherToolTransport

logger = logging.getLogger(__name__)

TRACE_DIR = state_path("traces", Path(__file__).resolve().parents[1] / ".traces")


class _UnavailableWeatherTransport:
    async def call_tool(self, tool_name: str, arguments: dict[str, object]) -> ToolResult:
        raise WeatherGatewayError("provider_unavailable", "weather runtime is not provisioned")


@lru_cache(maxsize=1)
def get_weather_budget() -> WeatherCallBudget:
    return WeatherCallBudget(
        state_path(
            "weather-calls.sqlite", Path(__file__).resolve().parents[1] / ".weather-calls.sqlite"
        )
    )


def _build_weather_transport(registry: WeatherProviderRegistry) -> WeatherToolTransport:
    selected = registry.select(active_profile="student_noncommercial")
    if not selected:
        return _UnavailableWeatherTransport()
    install_root = os.getenv("TRIPWISE_OPEN_METEO_INSTALL_ROOT", "").strip()
    node = os.getenv("TRIPWISE_OPEN_METEO_NODE", "").strip()
    if not install_root or not node:
        return _UnavailableWeatherTransport()
    try:
        launch = pinned_upstream_launch(Path(install_root), Path(node))
        return StdioWeatherTransport(launch)
    except WeatherGatewayError:
        return _UnavailableWeatherTransport()


@lru_cache(maxsize=1)
def get_weather_context_service() -> WeatherContextService:
    registry = get_default_weather_registry()
    transport = _build_weather_transport(registry)

    def adapter_for(plan_id: str) -> OpenMeteoWeatherAdapter:
        return build_weather_adapter(
            registry,
            active_profile="student_noncommercial",
            transport=transport,
            budget=get_weather_budget(),
            plan_id=plan_id,
            now=lambda: datetime.now(UTC),
        )

    def location_for(iata: str) -> WeatherLocation | None:
        region = get_region(iata)
        return (
            WeatherLocation(
                latitude=region.centroid_lat,
                longitude=region.centroid_lon,
                label=plain_label(region.city_name),
            )
            if region is not None
            else None
        )

    return WeatherContextService(
        adapter_factory=adapter_for, location_provider=location_for, now=lambda: datetime.now(UTC)
    )


_last_sweep = datetime.now(UTC)


def _sweep_expired(store: AccountStore) -> None:
    """Delete rows past their retention: finished jobs, abandoned interviews, old sessions."""
    global _last_sweep
    now = _last_sweep = now_utc()
    store.delete_expired_planning_jobs(now=now)
    store.delete_expired_planning_sessions(now=now)
    store.sweep_expired_sessions(now=now)


@asynccontextmanager
async def _lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Fail fast on unsafe configuration, then open the accounts database through its
    real schema path (creates tables, applies additive migrations, never drops)."""
    assert_valid_runtime_config()
    accounts_db.create_accounts_engine(accounts_db.ACCOUNTS_DB_PATH).dispose()
    # A previous process may have died mid-plan. Its queued/running jobs have lost their
    # worker: mark them interrupted now (never resumed or re-dispatched), and sweep
    # finished jobs past their retention.
    startup_store = AccountStore.open(accounts_db.ACCOUNTS_DB_PATH)
    # Say this process is alive before the sweep, so processes sharing the database keep
    # their running plans and only the plans of stopped processes are marked interrupted.
    job_manager.start_heartbeat(startup_store)
    job_manager.reconcile(startup_store)
    _sweep_expired(startup_store)
    prune_traces(TRACE_DIR)
    try:
        yield
    finally:
        job_manager.stop_heartbeat(startup_store)


app = FastAPI(
    title="TripPlanner Kernel API",
    version="0.3.0",
    description="Kernel MVP API over local curated sample data.",
    lifespan=_lifespan,
)
app.include_router(account_router)
app.include_router(conversation_router)
app.include_router(plan_options_router)
app.include_router(wallet_router)
app.include_router(saved_trips_router)
app.include_router(welcome_router)
app.include_router(acquisition_router)
app.include_router(advisor_router)
app.include_router(health_router)
app.include_router(opt_v2_router)
app.include_router(post_plan_router)
app.include_router(tripadvisor_router)

# Without this, a browser's preflight OPTIONS /plan gets 405 and the POST never
# fires - exactly what happened the first time the real frontend talked to the
# real backend. Every prior test missed it: MSW intercepts inside the browser and
# the Playwright suites ran against mocks, so no real preflight was ever sent.
#
# Explicit origins, not "*": the wildcard cannot be combined with credentials,
# and this API will carry a session once spec 17 accounts land. Override with
# TRIPWISE_CORS_ORIGINS (comma-separated) for other hosts.
_DEV_CORS_ORIGINS = "http://localhost:3000,http://127.0.0.1:3000"


def _cors_origins() -> list[str]:
    """Explicit allowlist. Production defaults to NO cross-origin access: the supported
    deployment serves the UI and the API from one origin behind a reverse proxy."""
    production = os.getenv("TRIPWISE_ENV", "").strip().lower() == "production"
    raw = os.getenv("TRIPWISE_CORS_ORIGINS", "" if production else _DEV_CORS_ORIGINS)
    return [origin.strip() for origin in raw.split(",") if origin.strip()]


# CORS is added last so it wraps the guard: a browser must be able to read a 413 or 429.
app.add_middleware(RequestGuardMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins(),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", CSRF_HEADER],
    expose_headers=["Retry-After"],
)


@app.exception_handler(OperationalError)
async def _database_unavailable(_request: Request, _exc: OperationalError) -> JSONResponse:
    return JSONResponse(
        status_code=503,
        content={"code": "DATABASE_UNAVAILABLE", "message": "Storage is temporarily unavailable."},
        headers={"Retry-After": "1"},
    )


@app.exception_handler(RequestValidationError)
async def _invalid_request(_request: Request, exc: RequestValidationError) -> JSONResponse:
    """FastAPI's 422 without the submitted values: it would echo a password back."""
    issues = [{key: error[key] for key in ("loc", "msg", "type")} for error in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": issues})


def get_kb() -> KnowledgeBase:
    return load_seeded_kb(DB_PATH)


def get_llm() -> LLMClient:
    return build_llm_client("pipeline")


def get_booking_date() -> date:
    return date.today()


def get_trace_dir() -> Path:
    return TRACE_DIR


def get_place_registry() -> ProviderRegistry:
    return get_default_place_registry()


PlaceProviderResolver = Callable[[PlaceSearchRequest], PlaceProviderAdapter | None]


def build_place_provider_resolver(
    registry: ProviderRegistry,
    adapters: Mapping[str, PlaceProviderAdapter],
    *,
    active_profile: str = "student_noncommercial",
) -> PlaceProviderResolver:
    """Resolve an optional place provider through registry eligibility.

    The production adapter map is empty until live provider activation is approved.
    Tests may supply fixture adapters explicitly, but still pass through registry
    profile/domain/country/quota eligibility.
    """

    def _resolve(request: PlaceSearchRequest) -> PlaceProviderAdapter | None:
        dest_iata = request.destination.strip().upper()
        region = get_region(dest_iata)
        if region is None:
            return None

        for entry in registry.select_providers(
            active_profile=active_profile,
            domain="poi",
            country=region.country_code,
        ):
            adapter = adapters.get(entry.provider_id)
            if adapter is not None:
                return adapter
        return None

    return _resolve


def get_place_provider_resolver(
    registry: Annotated[ProviderRegistry, Depends(get_place_registry)],
) -> PlaceProviderResolver:
    return build_place_provider_resolver(
        registry=registry,
        adapters={},
        active_profile="student_noncommercial",
    )


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/plan", status_code=202, responses={**OPEN_ROUTE_RESPONSES, **PLANNING_LIMIT_RESPONSES})
def plan(
    req: Request,
    request: TripIntakeRequest,
    kb: Annotated[KnowledgeBase, Depends(get_kb)],
    llm: Annotated[LLMClient, Depends(get_llm)],
    registry: Annotated[ProviderRegistry, Depends(get_place_registry)],
    booking_date: Annotated[date, Depends(get_booking_date)],
    trace_dir: Annotated[Path, Depends(get_trace_dir)],
    weather_service: Annotated[WeatherContextService, Depends(get_weather_context_service)],
    user: Annotated[User | None, Depends(open_route(None))],
) -> dict[str, str]:
    owner_id = user.id if user else None
    job_id = uuid4().hex
    with planning_slot(req, job_id, user_id=owner_id):
        _start_plan(
            job_id, request, kb, llm, registry, booking_date, trace_dir, weather_service, owner_id
        )
    return {"job_id": job_id}


def _start_plan(
    job_id: str,
    request: TripIntakeRequest,
    kb: KnowledgeBase,
    llm: LLMClient,
    registry: ProviderRegistry,
    booking_date: date,
    trace_dir: Path,
    weather_service: WeatherContextService,
    owner_id: str | None,
) -> None:
    job_manager.create_job(job_id, owner_id=owner_id)
    current_llm = llm if owner_id is not None else signed_out_llm(llm)
    if owner_id is not None and isinstance(
        current_llm, (RefusalLLMClient, AnthropicMessagesClient)
    ):
        planning_llm = build_llm_client("pipeline", plan_id=job_id, user_id=owner_id)
    else:
        planning_llm = current_llm
    thread = threading.Thread(
        target=_run_job,
        args=(job_id, request, kb, planning_llm, registry, booking_date, trace_dir),
        kwargs={"weather_service": weather_service, "owner_id": owner_id},
        daemon=True,
    )
    thread.start()


@app.get("/plan/{job_id}", response_model=PlanJobStatus)
def get_job_status(
    job_id: str, request: Request, store: Annotated[AccountStore, Depends(get_store)]
) -> PlanJobStatus:
    state = job_manager.get_job(job_id, store)
    if state is None:
        raise HTTPException(status_code=404, detail="Job not found")
    if state.owner_id is not None:
        user = optional_user(request, store)
        if user is None or user.id != state.owner_id:
            raise HTTPException(status_code=404, detail="Job not found")
    result = state.to_status(job_id)
    if result.report is not None and result.report.travel_inventory is not None:
        result = result.model_copy(
            update={
                "report": result.report.model_copy(
                    update={
                        "travel_inventory": refresh_inventory_freshness(
                            result.report.travel_inventory
                        )
                    }
                )
            }
        )
    return result


def _retained_report(
    job_id: str | None, request: Request, store: AccountStore
) -> FinalReport | None:
    if job_id is None:
        return None
    state = job_manager.get_job(job_id, store)
    if state is None or (
        state.owner_id is not None
        and ((user := optional_user(request, store)) is None or user.id != state.owner_id)
    ):
        raise HTTPException(
            status_code=404,
            detail={
                "code": "RETAINED_PRICES_UNAVAILABLE",
                "message": (
                    "This plan's saved prices are no longer available. "
                    "Make a new plan; no prices were replaced."
                ),
            },
        )
    if state.report is None:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "PLAN_NOT_COMPLETE",
                "message": "Wait for the plan to finish before editing it.",
            },
        )
    return state.report


@app.post(
    "/plan/recompute",
    response_model=FinalReport,
    responses=OPEN_ROUTE_RESPONSES,
    dependencies=[Depends(open_route("compute"))],
)
def recompute_plan(
    request: RecomputeRequest,
    http_request: Request,
    store: Annotated[AccountStore, Depends(get_store)],
    kb: Annotated[KnowledgeBase, Depends(get_kb)],
    booking_date: Annotated[date, Depends(get_booking_date)],
) -> FinalReport:
    retained = _retained_report(request.job_id, http_request, store)
    try:
        return recompute_itinerary(
            request.trip_spec,
            request.itinerary,
            request.edit,
            kb,
            booking_date=booking_date,
            previous_freshness=request.previous_freshness,
            retained_report=retained,
        )
    except RefinementLimitReached as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        logger.warning("recompute refused: %s", exc)
        raise HTTPException(
            status_code=400,
            detail="That change does not fit your current plan, so nothing was changed.",
        ) from exc


@app.post("/plan/refresh-prose", response_model=FinalReport, responses=OPEN_ROUTE_RESPONSES)
def refresh_prose_plan(
    request: RefreshProseRequest,
    http_request: Request,
    store: Annotated[AccountStore, Depends(get_store)],
    kb: Annotated[KnowledgeBase, Depends(get_kb)],
    llm: Annotated[LLMClient, Depends(get_llm)],
    booking_date: Annotated[date, Depends(get_booking_date)],
    user: Annotated[User | None, Depends(open_route("model"))],
) -> FinalReport:
    retained = _retained_report(request.job_id, http_request, store)
    try:
        return refresh_prose(
            request.trip_spec,
            request.itinerary,
            request.kernel_result,
            kb,
            llm if user is not None else signed_out_llm(llm),
            booking_date=booking_date,
            previous_freshness=request.previous_freshness,
            retained_report=retained,
        )
    except Exception as exc:
        logger.exception("refresh-prose failed")
        raise HTTPException(
            status_code=400,
            detail="The summary could not be refreshed. Your plan has not changed.",
        ) from exc


@app.post(
    "/places/search",
    response_model=PlaceSearchResponse,
    responses=OPEN_ROUTE_RESPONSES,
)
def search_places(
    request: PlaceSearchRequest,
    kb: Annotated[KnowledgeBase, Depends(get_kb)],
    provider_resolver: Annotated[PlaceProviderResolver, Depends(get_place_provider_resolver)],
    user: Annotated[User | None, Depends(open_route("places"))],
) -> PlaceSearchResponse:
    token = live_search_owner.set(f"user:{user.id}" if user else None)
    try:
        provider_adapter = provider_resolver(request)
        return search_catalog_places(request, kb, provider_adapter=provider_adapter)
    except Exception as exc:
        logger.exception("place search failed")
        raise HTTPException(status_code=400, detail="Place search failed.") from exc
    finally:
        live_search_owner.reset(token)


def _run_job(*args: Any, owner_id: str | None = None, **kwargs: Any) -> None:
    """Run one planning job; its live searches count toward its owner's daily share."""
    token = live_search_owner.set(f"user:{owner_id}" if owner_id else None)
    try:
        _run_job_body(*args, owner_id=owner_id, **kwargs)
    finally:
        live_search_owner.reset(token)


def _run_job_body(
    job_id: str,
    request: TripIntakeRequest,
    kb: KnowledgeBase,
    llm: LLMClient | None = None,
    registry: ProviderRegistry | None = None,
    booking_date: date | None = None,
    trace_dir: Path | None = None,
    *,
    confirmed_input: ConfirmedTripInput | None = None,
    inventory_service: TravelInventoryService | None = None,
    weather_service: WeatherContextService | None = None,
    owner_id: str | None = None,
) -> None:
    try:
        if not job_manager.wait_for_turn(job_id):
            job_manager.complete(
                job_id,
                "failed",
                error={"code": "PLANNING_BUSY", "message": QUEUE_TIMEOUT_MESSAGE, "trace_id": ""},
            )
            return
        if llm is None:
            current_llm = (
                app.dependency_overrides[get_llm]()
                if get_llm in app.dependency_overrides
                else get_llm()
            )
            if isinstance(current_llm, (RefusalLLMClient, AnthropicMessagesClient)):
                llm = build_llm_client("pipeline", plan_id=job_id, user_id=owner_id)
            else:
                llm = current_llm
        elif isinstance(llm, AnthropicMessagesClient):
            if llm.plan_id is None or (llm.user_id is None and owner_id is not None):
                llm = build_llm_client(
                    "pipeline",
                    plan_id=job_id,
                    user_id=owner_id,
                    gate=llm.gate,
                    ledger=llm.ledger,
                    http_client=llm._http_client,
                    budget=llm.budget,
                )
        if registry is None:
            registry = get_place_registry()
        if booking_date is None:
            booking_date = get_booking_date()
        if trace_dir is None:
            trace_dir = get_trace_dir()

        def on_stage(stage_index: int, stage: str) -> None:
            job_manager.set_stage(job_id, stage_index, stage)

        def on_inventory(result: object) -> None:
            if hasattr(result, "summary"):
                job_manager.record_inventory(job_id, result)

        result = run_pipeline(
            request.raw_request,
            kb,
            llm,
            registry,
            booking_date=booking_date,
            trace_dir=trace_dir,
            on_stage=on_stage,
            confirmed_input=confirmed_input,
            inventory_service=inventory_service,
            on_inventory=on_inventory,
            weather_service=weather_service,
            wallet_override=request.wallet,
            two_call=two_call_planner_enabled(),
            destination=request.destination,
        )
        if result.status == PipelineStatus.NEEDS_CLARIFICATION:
            job_manager.complete(
                job_id,
                "needs_clarification",
                unresolved=clarification_messages(result.unresolved),
                destination_ideas=result.destination_ideas,
            )
        elif result.status == PipelineStatus.ERROR:
            code = result.error_code or "PIPELINE_ERROR"
            logger.warning("job %s failed (%s): %s", job_id, code, result.error)
            job_manager.complete(
                job_id,
                "failed",
                error={
                    "code": code,
                    "message": job_error_message(code, result.error),
                    "trace_id": result.trace_id,
                },
            )
        else:
            job_manager.complete(job_id, "complete", report=result.report)
    except JobCancelledError:
        # The account is gone, so there is nobody to report to and no row to finish.
        job_manager.complete(job_id, "failed")
        if owner_id is not None:
            forget_spend(owner_id)
    except Exception as exc:
        logger.exception("job %s failed", job_id)
        code = llm_error_code(exc)
        if code == "PIPELINE_ERROR" and not isinstance(exc, LLMCallError):
            code = "INTERNAL_ERROR"
        safe_message = (
            CONFIRMED_ERROR_MESSAGE
            if confirmed_input is not None and not code.startswith("LLM_")
            else job_error_message(code, None)
        )
        job_manager.complete(
            job_id,
            "failed",
            error={
                "code": code,
                "message": safe_message,
                "trace_id": "",
            },
        )
    finally:
        job_manager.release_slot(job_id)


class CredentialsIn(WholeNumbers):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(max_length=254)
    password: str = Field(min_length=MIN_PASSWORD, max_length=MAX_PASSWORD)

    @field_validator("email")
    @classmethod
    def _plausible_email(cls, value: str) -> str:
        part = r"[^@\s\x00-\x1f\x7f]+"
        if not re.fullmatch(rf"{part}@{part}\.{part}", value.strip()):
            raise ValueError("must be an email address")
        try:
            value.encode()
        except UnicodeEncodeError as exc:
            raise ValueError("must be an email address") from exc
        return value


class RegistrationIn(CredentialsIn):
    """A new account. Stricter than sign-in, so older accounts can still get in."""

    @field_validator("email")
    @classmethod
    def _one_spelling(cls, value: str) -> str:
        return normalize_new_email(value)

    @field_validator("password")
    @classmethod
    def _typeable_password(cls, value: str) -> str:
        return check_new_password(value)


class UserOut(BaseModel):
    id: str
    email: str
    status: str


def _refuse_when_clerk_signs_in() -> None:
    if uses_clerk():
        raise HTTPException(status_code=404, detail="Sign in with the site's sign-in page")


@app.post("/auth/register", status_code=201, response_model=UserOut, responses=RATE_LIMIT_RESPONSES)
def register(
    body: RegistrationIn, request: Request, store: AccountStore = Depends(get_store)
) -> UserOut:
    _refuse_when_clerk_signs_in()
    enforce_rate(request, "register")
    now = now_utc()
    try:
        user = store.register_user(email=body.email, password=body.password, now=now)
    except DuplicateEmailError:
        # The words and the time taken say nothing. The 409 itself still does: telling a
        # stranger nothing would need a confirmation email, which this project cannot send.
        raise HTTPException(status_code=409, detail="Registration failed") from None
    return UserOut(id=user.id, email=user.email, status=user.status)


@app.post("/auth/login", response_model=UserOut, responses=RATE_LIMIT_RESPONSES)
def login(
    body: CredentialsIn,
    request: Request,
    response: Response,
    store: AccountStore = Depends(get_store),
) -> UserOut:
    _refuse_when_clerk_signs_in()
    enforce_rate(request, "login", subject=body.email)
    now = now_utc()
    user = store.authenticate(body.email, body.password, now=now)
    if user is None:
        # One message for absent-user, wrong-password and locked-out alike.
        raise HTTPException(status_code=401, detail="Invalid credentials")
    return _start_session(request, response, store, user, now=now)


def _start_session(
    request: Request, response: Response, store: AccountStore, user: User, *, now: datetime
) -> UserOut:
    if now - _last_sweep > timedelta(days=1):  # a server that never restarts still cleans up
        _sweep_expired(store)
    replaced = request.cookies.get(SESSION_COOKIE)
    previous = store.session_for_token(replaced, now=now) if replaced else None
    if previous is not None:  # this browser is about to forget it, so nobody should hold it
        store.revoke_session(previous.id, now=now)
    session, raw_token = store.create_session(user.id, now=now)
    set_session_cookies(response, raw_token, session.expires_at)
    return UserOut(id=user.id, email=user.email, status=user.status)


class AuthConfigOut(BaseModel):
    """How this site signs people in. ``clerk_publishable_key`` is public by design."""

    provider: Literal["local", "clerk"]
    clerk_publishable_key: str | None = None


@app.get("/auth/config", response_model=AuthConfigOut)
def auth_config() -> AuthConfigOut:
    if uses_clerk():
        key = load_clerk_settings().publishable_key
        return AuthConfigOut(provider="clerk", clerk_publishable_key=key)
    return AuthConfigOut(provider="local")


@app.post(
    "/auth/clerk",
    response_model=UserOut,
    responses={401: {"description": "The Clerk token was not accepted"}, **RATE_LIMIT_RESPONSES},
)
def clerk_sign_in(
    request: Request, response: Response, store: Annotated[AccountStore, Depends(get_store)]
) -> UserOut:
    """Start this site's session from a Clerk session token (``Authorization: Bearer ...``).

    The first sign-in makes the account; later ones find it by the Clerk user, so changing the
    email address in Clerk keeps the same trips and cards.
    """
    if not uses_clerk():
        raise HTTPException(status_code=404, detail="Not found")
    enforce_rate(request, "login")
    now = now_utc()
    identity = clerk_identity(request, now=now)
    user_id = clerk_user_id(identity.subject)
    user = store.get_user(user_id)
    if user is None:
        try:
            user = store.create_user(email=identity.email, now=now, user_id=user_id)
        except DuplicateEmailError:
            # An account made another way already has this address.
            raise HTTPException(
                status_code=409, detail="This email already belongs to another account"
            ) from None
    if user.status != "active":
        raise HTTPException(status_code=401, detail="Sign in again")
    return _start_session(request, response, store, user, now=now)


@app.post("/auth/logout", status_code=204)
def logout(request: Request, store: AccountStore = Depends(get_store)) -> Response:
    require_csrf(request)
    now = now_utc()
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        session = store.session_for_token(token, now=now)
        if session is not None:
            store.revoke_session(session.id, now=now)
    response = Response(status_code=204)
    clear_session_cookies(response)
    return response


@app.get("/auth/me", response_model=UserOut)
def me(request: Request, response: Response, user: User = Depends(current_user)) -> UserOut:
    token = request.cookies[SESSION_COOKIE]
    if request.cookies.get(CSRF_COOKIE) != csrf_token_for(token):
        set_csrf_cookie(response, token)  # signed in before tokens were tied to the session
    return UserOut(id=user.id, email=user.email, status=user.status)


if __name__ == "__main__":
    import argparse
    import json
    import sys

    from fastapi.openapi.utils import get_openapi

    parser = argparse.ArgumentParser()
    parser.add_argument("--export-schema", type=str)
    args = parser.parse_args()

    if args.export_schema:
        schema = get_openapi(
            title=app.title,
            version=app.version,
            openapi_version=app.openapi_version,
            description=app.description,
            routes=app.routes,
        )
        with open(args.export_schema, "w") as f:
            json.dump(schema, f, indent=2)
        print(f"Exported schema to {args.export_schema}")
        sys.exit(0)
