from __future__ import annotations

import argparse
import json
import os
import re
import sys
import unicodedata
import uuid
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import TypeVar

from pydantic import ValidationError

from ingestion import recurring_cli
from ingestion.acquisition import (
    DurableAcquisitionService,
    RetainedCaptureTransport,
)
from ingestion.acquisition_control import (
    DurableAcquisitionControl,
)
from ingestion.activation import ActivationPlanner
from ingestion.applier import ApplyRefused, ControlledApplier
from ingestion.apply_store import ApplyLedgerError, ApplyStore
from ingestion.artifacts import ContentAddressedStore
from ingestion.config_loaders import (
    ConfigIssue,
    ConfigValidationError,
    host_of,
    is_aggregator_host,
    load_discovery_candidate,
    load_discovery_sources,
    load_source_policies,
    load_watchlist,
    read_structured,
)
from ingestion.contracts import (
    FetchAttempt,
    FetchFailureKind,
    FetchResult,
    PageKind,
    ProposalStatus,
    SourcePolicyRecord,
    WatchTarget,
)
from ingestion.diff import diff_text
from ingestion.extraction import FinancialExtractor
from ingestion.extraction_runtime import (
    ExtractionMode,
    ExtractionRuntimeConfig,
)
from ingestion.firecrawl_transport import (
    DEFAULT_FIRECRAWL_LOCAL_URL,
    FirecrawlHttpTransport,
    FirecrawlLocalTransport,
    FirecrawlParseHttpTransport,
    FirecrawlParseTransport,
    FirecrawlScrapeRequest,
    FirecrawlTransport,
    FirecrawlTransportError,
)
from ingestion.newsletter_leads import import_card_radar_proposals
from ingestion.pdf_parse import FirecrawlPdfParserService, RetainedPdfParseTransport
from ingestion.policy import CuratorPromotion, promote_candidate_to_watch_target
from ingestion.preflight import RobotsRules, SourcePreflight
from ingestion.readiness import (
    DEMO_WALLET,
    ReadinessRefused,
    ReadOnlyView,
    build_readiness,
    load_findings,
    render_readiness_markdown,
)
from ingestion.reading_pack import (
    CardDraft,
    ReadingPack,
    ReadingPackError,
    check_draft,
    pack_capture,
    pack_json,
    pack_text,
    private_output,
)
from ingestion.review import ReviewService
from ingestion.review_app import ReviewAppConfig, SessionRegistry, create_review_app
from ingestion.review_queue import build_review_queue, render_queue_markdown
from ingestion.review_rows import SeedRowSource
from ingestion.review_types import CuratorFieldEdit, DecisionRequest, ReviewRefusedError
from ingestion.seed_writer import SeedWriteError, SeedWriter
from ingestion.snapshots import SnapshotService
from ingestion.staging import StageLimits, StageOutcome, load_curator_extraction, stage_capture
from ingestion.status_report import build_status
from ingestion.storage import ConflictingWriteError, FinancialIngestionStore, IngestionStoreError

_T = TypeVar("_T")


class LocalOnlyError(RuntimeError):
    pass


def resolve_bind_host(host: str) -> str:
    if host == "localhost":
        return "127.0.0.1"
    if host in {"127.0.0.1", "::1"}:
        return host
    raise LocalOnlyError("FI3 review server must bind to loopback")


def assert_local_profile(env: Mapping[str, str]) -> None:
    if env.get("TRIPWISE_ENV") == "production":
        raise LocalOnlyError("FI3 review server is disabled in production")


def resolve_data_dir(arg: str | None, *, env: Mapping[str, str], repo_root: Path) -> Path:
    # Decide on the raw text: `Path("")` is `.`, which would silently mean "the current directory".
    raw = arg or (
        str(Path(env["TRIPWISE_DATA_DIR"]) / "ingestion") if env.get("TRIPWISE_DATA_DIR") else ""
    )
    if not raw:
        raise LocalOnlyError("FI3 requires --data-dir or TRIPWISE_DATA_DIR")
    resolved = Path(raw).expanduser().resolve()
    root = repo_root.resolve()
    if resolved == root or root in resolved.parents:
        raise LocalOnlyError("FI3 data directory must be outside the repository")
    return resolved


def build_runtime(
    data_dir: Path, seeds_dir: Path, *, now: Callable[[], datetime]
) -> tuple[FinancialIngestionStore, ReviewService, ActivationPlanner]:

    store = FinancialIngestionStore(
        data_dir / "ingestion.sqlite", now=now, id_factory=lambda: uuid.uuid4().hex
    )
    artifacts = ContentAddressedStore(data_dir / "artifacts")
    service = ReviewService(
        store=store, artifacts=artifacts, rows=SeedRowSource(seeds_dir), now=now
    )
    return (
        store,
        service,
        ActivationPlanner(
            store=store, artifacts=artifacts, rows=SeedRowSource(seeds_dir), service=service
        ),
    )


def add_curator(
    data_dir: Path, curator_id: str, display_name: str, *, now: Callable[[], datetime]
) -> int:
    """Register a named curator. Re-running for the same curator and name succeeds."""
    from ingestion.contracts import CuratorRecord

    store = FinancialIngestionStore(
        data_dir / "ingestion.sqlite", now=now, id_factory=lambda: uuid.uuid4().hex
    )

    def settled(existing: CuratorRecord) -> int:
        if existing.display_name == display_name:
            print(f"curator {curator_id!r} already registered as {display_name!r}", file=sys.stderr)
            return 0
        print(
            f"curator {curator_id!r} is already registered as {existing.display_name!r}, "
            f"not {display_name!r}; nothing was changed",
            file=sys.stderr,
        )
        return 2

    existing = store.get_curator(curator_id)
    if existing is not None:
        return settled(existing)
    try:
        store.put_curator(
            CuratorRecord(curator_id=curator_id, display_name=display_name, created_at=now())
        )
    except ConflictingWriteError:
        # Another process registered the same curator between our lookup and our write.
        existing = store.get_curator(curator_id)
        if existing is None:
            raise
        return settled(existing)
    return 0


def create_scripted_demo_proposal(
    *, store: FinancialIngestionStore, service: ReviewService, seeds_dir: Path, now: datetime
) -> str:
    """Create one explicitly synthetic manual-upload proposal through FI2."""
    from agents.llm import ScriptedLLMClient
    from ingestion.review_rows import SeedRowSource
    from ingestion.validation import canonical_row_hash

    artifacts = service.artifacts
    rows = SeedRowSource(seeds_dir)
    current = rows.current_row("cards", "hdfc-infinia")
    store.put_source_policy(
        SourcePolicyRecord(
            policy_id="fi3-demo-policy",
            name="FI3 synthetic demo source",
            owner="TripWise test fixture",
            domain="example.invalid",
            source_url="https://example.invalid/fi3-demo",
            terms_url="https://example.invalid/terms",
            terms_read_on=now.date(),
            automated_access_permitted=False,
            manual_only=True,
            allowed_page_classes=("card_page",),
            reviewed_on=now.date(),
            reviewed_by="alice",
        )
    )
    target = WatchTarget(
        target_id="fi3-demo-hdfc",
        canonical_url="https://example.invalid/fi3-demo",
        source_policy_id="fi3-demo-policy",
        target_fact_ids=("hdfc-infinia",),
        page_kind="manual_capture",
        check_frequency_days=365,
        preferred_backend="manual",
        manual_only=True,
    )
    store.put_watch_target(target)
    text = "Annual fee is INR 12,500."
    raw = artifacts.put(text.encode(), media_type="text/html")
    normalized = artifacts.put(text.encode(), media_type="text/plain")
    result = FetchResult(
        request_id="fi3-demo-fetch",
        final_url=target.canonical_url,
        content_type="text/html",
        raw_artifact=raw,
        normalized_artifact=normalized,
        normalized_text=text,
        engine="fi3-manual-upload",
        engine_version="fixture-1",
    )
    attempt = FetchAttempt(
        attempt_id="fi3-demo-attempt",
        request_id=result.request_id,
        backend="manual",
        backend_version="fixture-1",
        started_at=now,
        ended_at=now,
        final_url=target.canonical_url,
        response_class="success",
        retry_index=0,
    )
    snapshot = SnapshotService(store=store, artifacts=artifacts, now=lambda: now).capture(
        target_id=target.target_id, result=result, attempt=attempt
    )
    assert snapshot is not None
    proposed = dict(current)
    response = {
        "target_table": "cards",
        "target_id": current["id"],
        "proposed_row": proposed,
        "fields": [
            {
                "field_path": "annual_fee_minor",
                "proposed_raw_value": "INR 12,500",
                "evidence_spans": [
                    {
                        "snapshot_id": snapshot.snapshot_id,
                        "snapshot_hash": snapshot.normalized_sha256,
                        "quote": text,
                        "normalized_start": 0,
                        "normalized_end": len(text),
                        "field_path": "annual_fee_minor",
                        "verification": "exact",
                    }
                ],
            }
        ],
        "change_summary": "Synthetic manual-upload FI3 demonstration.",
        "extractor_confidence": 0.0,
    }
    outcome = FinancialExtractor(
        client=ScriptedLLMClient({"financial_extractor": [response]}),
        store=store,
        artifacts=artifacts,
        now=lambda: now,
        extractor_version="fi3-scripted-demo",
    ).extract(
        target_table="cards",
        target_id=current["id"],
        current_row=current,
        current_row_hash=canonical_row_hash(current),
        snapshot=snapshot,
        diff=diff_text(None, text),
        client_event_id="fi3-demo-extraction",
        manual_capture=True,
    )
    if outcome.proposal is None:
        raise RuntimeError(outcome.diagnostic or "scripted FI2 demo did not produce a proposal")
    return outcome.proposal.proposal_id


def _describe_invalid(error: ValueError) -> str:
    if isinstance(error, ValidationError):
        return "; ".join(
            f"{'.'.join(str(part) for part in item['loc'])}: {item['msg']}"
            for item in error.errors()
        )
    return str(error)


def _config_refusal(error: ConfigValidationError, *, file_label: str | None = None) -> int:
    """Print every problem in a refused file as typed JSON; exit code 2."""
    issues = [
        {"file": file_label or str(error.path), **issue.model_dump()} for issue in error.issues
    ]
    print(json.dumps({"status": "refused", "kind": "config", "issues": issues}, indent=2))
    print(f"refused: {error}", file=sys.stderr)
    return 2


def _select(items: Sequence[_T], wanted: str | None, key: str, path: str) -> _T:
    """Pick the one entry a command needs from a file that may list several."""
    names = [str(getattr(item, key)) for item in items]
    if wanted is None:
        if len(items) == 1:
            return items[0]
        raise ConfigValidationError(
            Path(path),
            [
                ConfigIssue(
                    code="config_ambiguous_selection",
                    location="file",
                    message=(
                        f"the file has {len(items)} entries; choose one with "
                        f"--{key.replace('_', '-')} ({', '.join(names)})"
                    ),
                )
            ],
        )
    for item, name in zip(items, names, strict=True):
        if name == wanted:
            return item
    raise ConfigValidationError(
        Path(path),
        [
            ConfigIssue(
                code="config_selection_not_found",
                location="file",
                message=f"no entry with {key} {wanted!r} (found: {', '.join(names)})",
            )
        ],
    )


def _name_key(name: str) -> str:
    """A comparison key for issuer/product names: case, spacing and a trailing "card" ignored."""
    folded = " ".join(unicodedata.normalize("NFKC", name).casefold().split())
    return folded.removesuffix(" card").strip()


_ROW_ID = re.compile(r"^[a-z0-9][a-z0-9-]{1,63}$")


def _lead_refusal(code: str, message: str) -> int:
    print(json.dumps({"status": "refused", "kind": "lead", "code": code, "message": message}))
    print(f"refused: {code}: {message}", file=sys.stderr)
    return 2


def run_add_lead(
    args: argparse.Namespace,
    *,
    store: FinancialIngestionStore,
    seeds_dir: Path,
    now: Callable[[], datetime],
) -> int:
    """File a discovery lead (a card exists, here is the issuer page): never a fact."""
    sources = load_discovery_sources(Path(args.discovery_sources), today=now().date())
    domains = tuple(source.domain for source in sources)
    lead = load_discovery_candidate(Path(args.lead), sources=sources, aggregator_domains=domains)
    stored = store.get_discovery_candidate(lead.id)
    if stored is not None and stored != lead:
        return _lead_refusal(
            "lead_conflict",
            f"a different lead is already filed as {lead.id!r}; stored leads are immutable",
        )
    wanted = (_name_key(lead.issuer_guess), _name_key(lead.product_guess), lead.corridor)
    for other in store.list_discovery_candidates():
        if (
            other.id != lead.id
            and (_name_key(other.issuer_guess), _name_key(other.product_guess), other.corridor)
            == wanted
        ):
            return _lead_refusal(
                "lead_duplicate",
                f"lead {other.id!r} already covers this issuer, product and corridor",
            )
    from ingestion.review_rows import SeedRowSource

    for card in SeedRowSource(seeds_dir).table_rows("cards"):
        if (_name_key(str(card["issuer"])), _name_key(str(card["name"]))) == wanted[:2]:
            return _lead_refusal(
                "lead_duplicate", f"the knowledge base already has the card {card['id']!r}"
            )
    store.put_discovery_candidate(lead)
    print(
        json.dumps(
            {
                "status": "filed",
                "lead_id": lead.id,
                "state": "already_stored" if stored is not None else "stored",
                "facts_carried": 0,
            },
            sort_keys=True,
        )
    )
    return 0


def run_promote_lead(
    args: argparse.Namespace,
    *,
    store: FinancialIngestionStore,
    seeds_dir: Path,
    now: Callable[[], datetime],
) -> int:
    """A curator turns a filed lead into a manual-capture target on the ISSUER's page."""
    from ingestion.review_rows import SUPPORTED_TABLES, SeedRowSource

    if args.table not in SUPPORTED_TABLES:
        return _lead_refusal(
            "unsupported_target_table",
            f"{args.table!r} is not a seed table ({', '.join(sorted(SUPPORTED_TABLES))})",
        )
    if not _ROW_ID.match(args.row_id):
        return _lead_refusal(
            "invalid_row_id", "a row id is lowercase letters, digits and hyphens, 2-64 characters"
        )
    out_path = Path(args.out)
    if not out_path.parent.is_dir():
        return _lead_refusal(
            "output_directory_missing", f"the directory for {out_path} does not exist"
        )
    lead = store.get_discovery_candidate(args.lead_id)
    if lead is None:
        return _lead_refusal("lead_not_found", f"no lead {args.lead_id!r}; file it with add-lead")
    if store.get_curator(args.curator_id) is None:
        return _lead_refusal("unknown_curator", f"curator {args.curator_id!r} is not registered")
    if lead.issuer_url_to_verify is None:
        return _lead_refusal("lead_without_issuer_url", "the lead names no issuer page to read")
    sources = (
        load_discovery_sources(Path(args.discovery_sources), today=now().date())
        if args.discovery_sources
        else ()
    )
    policies = load_source_policies(
        Path(args.source_policy), aggregator_domains=tuple(s.domain for s in sources)
    )
    policy = _select(policies, args.policy_id, "policy_id", args.source_policy)
    if is_aggregator_host(
        host_of(lead.issuer_url_to_verify), extra_domains=tuple(s.domain for s in sources)
    ):
        return _lead_refusal(
            "aggregator_domain", "the issuer page is an aggregator's, not the issuer's"
        )
    try:
        SourcePreflight().check_redirect(
            lead.issuer_url_to_verify, lead.issuer_url_to_verify, policy
        )
    except (ValueError, UnicodeError) as error:
        return _lead_refusal(
            "lead_outside_policy", f"the issuer page is outside the policy: {error}"
        )
    if not bool(getattr(args, "allow_existing_row", False)) and any(
        row.get("id") == args.row_id for row in SeedRowSource(seeds_dir).table_rows(args.table)
    ):
        return _lead_refusal(
            "insert_id_exists", f"a {args.table} row {args.row_id!r} already exists; use an update"
        )
    backend_choice = str(getattr(args, "backend", "manual") or "manual")
    page_kind_raw = str(getattr(args, "page_kind", "manual_capture") or "manual_capture")
    page_kind_choice = PageKind(page_kind_raw)
    if backend_choice != "manual":
        if policy.manual_only or not policy.automated_access_permitted:
            return _lead_refusal(
                "policy_manual_only",
                f"policy {policy.policy_id!r} does not permit automated backend {backend_choice!r}",
            )
        if page_kind_choice is PageKind.MANUAL_CAPTURE:
            return _lead_refusal(
                "invalid_page_kind",
                (
                    f"automated backend {backend_choice!r} requires "
                    "--page-kind card_page or offer_page"
                ),
            )
    if (
        page_kind_choice is not PageKind.MANUAL_CAPTURE
        and page_kind_choice not in policy.allowed_page_classes
    ):
        return _lead_refusal(
            "page_class_not_allowed",
            f"source policy {policy.policy_id!r} does not allow page class "
            f"{page_kind_choice.value!r}",
        )
    promoted = promote_candidate_to_watch_target(
        lead,
        CuratorPromotion(
            curator_id=args.curator_id, decided_at=now(), source_policy_id=policy.policy_id
        ),
    )
    target = promoted.model_copy(
        update={
            "page_kind": page_kind_choice,
            "preferred_backend": backend_choice,
            "manual_only": backend_choice == "manual",
            "target_fact_ids": (
                (args.row_id,)
                if backend_choice in {"firecrawl", "firecrawl_local"}
                else (f"candidate:{lead.id}", f"{args.table}:{args.row_id}")
            ),
        }
    )
    stored = store.get_watch_target(target.target_id)
    if stored is not None:
        if stored.model_copy(update={"promoted_at": None}) != target.model_copy(
            update={"promoted_at": None}
        ):
            return _lead_refusal(
                "target_conflict", f"a different target is already stored as {target.target_id!r}"
            )
        target = stored
    try:
        store.put_source_policy(policy)
        store.put_watch_target(target)
    except ConflictingWriteError as error:
        return _lead_refusal("policy_conflict", str(error))
    entry = {
        "target_id": target.target_id,
        "url": target.canonical_url,
        "kind": target.page_kind.value,
        "target": list(target.target_fact_ids),
        "source_policy_id": target.source_policy_id,
        "check_frequency_days": target.check_frequency_days,
        "backend": target.preferred_backend,
        "manual_only": target.manual_only,
        "promoted_from_candidate_id": target.promoted_from_candidate_id,
        "promoted_by": target.promoted_by,
        "promoted_at": target.promoted_at.isoformat() if target.promoted_at else None,
    }
    import yaml

    text = yaml.safe_dump([entry], sort_keys=False)
    out = Path(args.out)
    if out.exists() and out.read_text(encoding="utf-8") != text:
        return _lead_refusal(
            "output_exists", f"{out} exists with different content; not overwritten"
        )
    staged_out = out.with_name(f".{out.name}.tmp")
    staged_out.write_text(text, encoding="utf-8")
    staged_out.replace(out)  # whole file or nothing, never a half-written watch-target file
    print(
        json.dumps(
            {
                "status": "promoted",
                "lead_id": lead.id,
                "target_id": target.target_id,
                "backend": target.preferred_backend,
                "issuer_url": target.canonical_url,
                "target_fact_ids": list(target.target_fact_ids),
                "watch_target_file": str(out),
                "aggregator_url_carried": is_aggregator_host(host_of(target.canonical_url)),
            },
            sort_keys=True,
        )
    )
    return 0


def run_import_newsletter_leads(
    args: argparse.Namespace,
    *,
    store: FinancialIngestionStore,
    now: Callable[[], datetime],
) -> int:
    sources = (
        load_discovery_sources(Path(args.discovery_sources), today=now().date())
        if args.discovery_sources
        else ()
    )
    overrides: dict[str, str] = {}
    if args.issuer_url_map:
        raw_map = read_structured(Path(args.issuer_url_map))
        if not isinstance(raw_map, dict):
            return _lead_refusal(
                "invalid_url_map", "--issuer-url-map must be a JSON/YAML mapping"
            )
        overrides = {str(k): str(v) for k, v in raw_map.items()}
    try:
        summary = import_card_radar_proposals(
            Path(args.proposals_file).expanduser(),
            store=store,
            aggregator_domains=tuple(s.domain for s in sources),
            issuer_url_overrides=overrides,
        )
    except (OSError, ValueError) as error:
        return _lead_refusal("newsletter_import_failed", str(error))
    print(json.dumps(summary.to_dict(), indent=2, sort_keys=True))
    return 0


def run_list_leads(
    args: argparse.Namespace,
    *,
    store: FinancialIngestionStore,
) -> int:
    leads = store.list_discovery_candidates()
    if args.status:
        leads = [lead for lead in leads if lead.status == args.status]
    print(json.dumps([lead.model_dump(mode="json") for lead in leads], indent=2, sort_keys=True))
    return 0


def run_parse_pdf(
    args: argparse.Namespace,
    *,
    store: FinancialIngestionStore,
    artifacts: ContentAddressedStore,
    environment: Mapping[str, str],
    now: Callable[[], datetime],
) -> int:
    sources = (
        load_discovery_sources(Path(args.discovery_sources), today=now().date())
        if args.discovery_sources
        else ()
    )
    aggregator_domains = tuple(source.domain for source in sources)
    policies = load_source_policies(
        Path(args.source_policy), aggregator_domains=aggregator_domains
    )
    policy = _select(policies, args.policy_id, "policy_id", args.source_policy)
    targets = load_watchlist(
        Path(args.watch_target),
        policies={policy.policy_id: policy},
        aggregator_domains=aggregator_domains,
        allow_firecrawl=True,
    )
    target = _select(targets, args.target_id, "target_id", args.watch_target)
    try:
        transport: FirecrawlParseTransport
        if args.live_firecrawl:
            if args.retained_parse_response:
                raise ValueError(
                    "--live-firecrawl cannot be combined with --retained-parse-response"
                )
            if not args.confirm_no_overage:
                raise ValueError("--live-firecrawl requires --confirm-no-overage")
            api_key = environment.get("FIRECRAWL_API_KEY", "").strip()
            transport = FirecrawlParseHttpTransport(
                api_key=api_key,
                enabled=True,
                retain_dir=(
                    Path(args.retain_responses_dir) if args.retain_responses_dir else None
                ),
            )
        elif args.retained_parse_response:
            transport = RetainedPdfParseTransport.from_file(Path(args.retained_parse_response))
        else:
            raise ValueError("supply either --retained-parse-response or --live-firecrawl")
        control = DurableAcquisitionControl(
            store,
            limits=recurring_cli.control_limits(args, managed=False),
        )
        store.put_source_policy(policy)
        store.put_watch_target(target)
    except (ValidationError, ValueError) as invalid:
        print(f"refused: invalid input: {_describe_invalid(invalid)}", file=sys.stderr)
        return 2
    except (OSError, ConflictingWriteError) as invalid:
        print(f"refused: invalid input: {invalid}", file=sys.stderr)
        return 2

    service = FirecrawlPdfParserService(
        store=store,
        artifacts=artifacts,
        control=control,
        transport=transport,
        enabled=True,
        run_id=args.run_id,
        now=now,
    )
    outcome = service.parse_retained_pdf_sync(
        pdf_path=Path(args.pdf).expanduser(),
        target=target,
        policy=policy,
        client_event_id=args.client_event_id,
        max_pages=args.max_pages,
        max_bytes=args.max_bytes,
        mode=args.mode,
        timeout_seconds=args.timeout_seconds,
    )
    print(json.dumps(outcome.to_dict(), indent=2, sort_keys=True))
    if outcome.state != "completed":
        print(f"refused: {outcome.state}: {outcome.diagnostic}", file=sys.stderr)
        return 2
    return 0


def check_config(args: argparse.Namespace, *, today: datetime) -> int:
    """Validate configuration files without touching a data directory or the network."""
    summary: dict[str, object] = {"status": "ok", "network_calls": 0}
    sources = (
        load_discovery_sources(Path(args.discovery_sources), today=today.date())
        if (args.discovery_sources)
        else ()
    )
    aggregator_domains = tuple(source.domain for source in sources)
    if args.discovery_sources:
        summary["discovery_sources"] = [
            {
                "name": source.name,
                "domain": source.domain,
                "access": "manual_only" if source.manual_only else "automated",
            }
            for source in sources
        ]
    policies = (
        load_source_policies(Path(args.source_policies), aggregator_domains=aggregator_domains)
        if args.source_policies
        else ()
    )
    if args.source_policies:
        summary["source_policies"] = [
            {
                "policy_id": policy.policy_id,
                "domain": policy.domain,
                "allowed_page_classes": list(policy.allowed_page_classes),
            }
            for policy in policies
        ]
    if args.watchlist:
        targets = load_watchlist(
            Path(args.watchlist),
            policies={policy.policy_id: policy for policy in policies},
            aggregator_domains=aggregator_domains,
            allow_firecrawl=bool(getattr(args, "allow_firecrawl", False)),
        )
        summary["watchlist"] = [
            {
                "target_id": target.target_id,
                "page_kind": target.page_kind.value,
                "url": target.canonical_url,
                "policy_id": target.source_policy_id,
            }
            for target in targets
        ]
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


def emit_local_report(text: str, out: str | None, *, repo_root: Path) -> int:
    """Print a report, or write it to a file that is not inside a git checkout.

    Review packets quote captured documents verbatim, so they must stay local and ignored.
    """
    if out is None:
        print(text)
        return 0
    target = Path(out).expanduser().resolve()
    root = repo_root.resolve()
    if target == root or root in target.parents:
        raise LocalOnlyError("report output must be outside the repository (it may quote captures)")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    print(f"wrote {target}")
    return 0


def run_readiness(
    args: argparse.Namespace,
    *,
    environment: Mapping[str, str],
    repo_root: Path,
    now: Callable[[], datetime],
) -> int:
    """Which financial facts the demonstration trip depends on, and the state of each."""
    from core.db import SEEDS_DIR
    from core.models import UserWallet

    seeds_dir = Path(args.seeds_dir) if args.seeds_dir else SEEDS_DIR
    wallet = UserWallet(card_ids=list(args.wallet_card)) if args.wallet_card else DEMO_WALLET
    view: ReadOnlyView | None = None
    data_dir: Path | None = None
    if args.data_dir or environment.get("TRIPWISE_DATA_DIR"):
        data_dir = resolve_data_dir(args.data_dir, env=environment, repo_root=repo_root)
        # A report must not change anything: the databases are opened read-only and only if they
        # already exist, and an older schema is refused instead of being migrated.
        try:
            view = ReadOnlyView(data_dir)
        except ReadinessRefused as refusal:
            print(f"refused: {refusal}", file=sys.stderr)
            return 2
    findings = load_findings(Path(args.findings)) if args.findings else []
    report = build_readiness(
        seeds_dir=seeds_dir,
        wallet=wallet,
        view=view,
        findings=findings,
        data_dir=data_dir,
        as_of=now(),
    )
    text = (
        render_readiness_markdown(report)
        if args.format == "md"
        else report.model_dump_json(indent=2)
    )
    return emit_local_report(text, args.out, repo_root=repo_root)


def _aware_timestamp(text: str) -> datetime:
    """argparse type: an ISO-8601 time that names its UTC offset (a capture time is a claim)."""
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not an ISO-8601 timestamp") from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise argparse.ArgumentTypeError(
            f"{text!r} needs a UTC offset, e.g. 2026-10-31T05:40:00+00:00"
        )
    return parsed


def run_reading_pack(args: argparse.Namespace) -> int:
    """Write what an AI needs to read one saved document. Nothing is sent or stored."""
    out = private_output(args.out)
    cards = dict(item.split("=", 1) for item in args.card if "=" in item)
    if len(cards) != len(args.card):
        raise ReadingPackError("--card must be ID=PRINTED NAME, each id once")
    policy = _select(
        load_source_policies(Path(args.source_policy)),
        args.policy_id,
        "policy_id",
        args.source_policy,
    )
    pack = pack_capture(
        Path(args.capture),
        policy=policy,
        document_class=PageKind(args.document_class),
        cards=cards,
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(pack_json(pack), encoding="utf-8")
    readable = out.with_suffix(".txt")
    readable.write_text(pack_text(pack), encoding="utf-8")
    print(f"wrote {out} and {readable}")
    return 0


def run_check_draft(args: argparse.Namespace) -> int:
    """Turn an AI's draft into the extraction file stage-capture reads, or say what is wrong."""
    out = private_output(args.out)
    raw_pack = json.loads(Path(args.pack).read_text(encoding="utf-8"))
    raw_pack.pop("draft_format", None)
    pack = ReadingPack.model_validate(raw_pack)
    draft = CardDraft.model_validate_json(Path(args.draft).read_text(encoding="utf-8"))
    result = check_draft(draft, pack=pack, curator_id=args.curator_id)
    for warning in result.warnings:
        print(f"check: {warning}", file=sys.stderr)
    if result.extraction is None:
        for problem in result.problems:
            print(f"refused: {problem}", file=sys.stderr)
        return 2
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        result.extraction.model_dump_json(by_alias=True, exclude_none=True, indent=2),
        encoding="utf-8",
    )
    print(f"wrote {out}")
    return 0


def run_stage_capture(
    args: argparse.Namespace,
    *,
    store: FinancialIngestionStore,
    artifacts: ContentAddressedStore,
    seeds_dir: Path,
    now: Callable[[], datetime],
) -> int:
    sources = (
        load_discovery_sources(Path(args.discovery_sources), today=now().date())
        if (args.discovery_sources)
        else ()
    )
    aggregator_domains = tuple(source.domain for source in sources)
    policies = load_source_policies(Path(args.source_policy), aggregator_domains=aggregator_domains)
    policy = _select(policies, args.policy_id, "policy_id", args.source_policy)
    targets = load_watchlist(
        Path(args.watch_target),
        policies={policy.policy_id: policy},
        aggregator_domains=aggregator_domains,
    )
    target = _select(targets, args.target_id, "target_id", args.watch_target)
    extraction = load_curator_extraction(Path(args.extraction))
    outcome: StageOutcome = stage_capture(
        store=store,
        artifacts=artifacts,
        seeds_dir=seeds_dir,
        capture_path=Path(args.capture) if args.capture else None,
        policy=policy,
        target=target,
        extraction=extraction,
        document_class=PageKind(args.document_class),
        now=now,
        limits=StageLimits(
            max_bytes=args.max_bytes, max_pages=args.max_pages, timeout_seconds=args.timeout_seconds
        ),
        aggregator_domains=aggregator_domains,
        captured_at=args.captured_at,
        existing_snapshot_id=getattr(args, "existing_snapshot_id", None),
        catalog_dir=Path(args.catalog_dir) if getattr(args, "catalog_dir", None) else None,
    )
    print(outcome.model_dump_json(indent=2))
    if outcome.status != "staged":
        first = outcome.refusals[0]
        extra = f" (+{len(outcome.refusals) - 1} more)" if len(outcome.refusals) > 1 else ""
        print(f"refused: {first.code.value}: {first.message}{extra}", file=sys.stderr)
        return 2
    return 0


class _UnconfiguredFirecrawlTransport:
    """Fail-closed transport used when a CLI run replays without a new capture source."""

    async def scrape(self, request: FirecrawlScrapeRequest) -> dict[str, object]:
        del request
        raise FirecrawlTransportError(
            FetchFailureKind.POLICY_BLOCKED,
            "no retained capture or authorized live Firecrawl transport configured",
            retryable=False,
        )


def _build_cli_extraction_config(
    args: argparse.Namespace,
) -> tuple[ExtractionRuntimeConfig, dict[str, ExtractionRuntimeConfig]]:
    raw_mode = getattr(args, "extraction_mode", None)
    scripted_path = getattr(args, "scripted_extraction", None)
    extractor_version = getattr(args, "extractor_version", "firecrawl-fi2-extractor-v1")
    if raw_mode is None:
        mode = (
            ExtractionMode.SCRIPTED_REPLAY if scripted_path is not None else ExtractionMode.DISABLED
        )
    else:
        mode = ExtractionMode(raw_mode)
    if mode is ExtractionMode.DISABLED:
        return ExtractionRuntimeConfig(
            mode=ExtractionMode.DISABLED,
            extractor_version=extractor_version,
        ), {}
    if scripted_path is None:
        raise ValueError(f"extraction mode {mode.value!r} requires --scripted-extraction")
    structured = read_structured(Path(scripted_path))
    if isinstance(structured, dict) and "target_table" not in structured:
        by_target: dict[str, ExtractionRuntimeConfig] = {}
        for key, val in structured.items():
            seq = tuple(val) if isinstance(val, list) else (val,)
            by_target[str(key)] = ExtractionRuntimeConfig(
                mode=mode,
                responses=seq,
                extractor_version=extractor_version,
            )
        default_cfg = ExtractionRuntimeConfig(
            mode=ExtractionMode.DISABLED,
            extractor_version=extractor_version,
        )
        return default_cfg, by_target
    responses = tuple(structured) if isinstance(structured, list) else (structured,)
    return (
        ExtractionRuntimeConfig(
            mode=mode,
            responses=responses,
            extractor_version=extractor_version,
        ),
        {},
    )


def _build_cli_control(
    args: argparse.Namespace, store: FinancialIngestionStore
) -> DurableAcquisitionControl:
    return DurableAcquisitionControl(
        store,
        limits=recurring_cli.control_limits(
            args, managed=bool(getattr(args, "welcome_targets", None))
        ),
    )


def _build_cli_transport_and_robots(
    args: argparse.Namespace,
    *,
    environment: Mapping[str, str],
) -> tuple[
    FirecrawlTransport | Callable[[WatchTarget, SourcePolicyRecord], FirecrawlTransport],
    RobotsRules | None,
]:
    live_network = bool(getattr(args, "live_firecrawl", False)) or bool(
        getattr(args, "firecrawl_local", False)
    )
    robots: RobotsRules | None = None
    if getattr(args, "robots_file", None):
        robots = RobotsRules.parse(Path(args.robots_file).read_text(encoding="utf-8"))
    elif not live_network:
        robots = RobotsRules.parse("User-agent: *\nAllow: /\n")

    if bool(getattr(args, "firecrawl_local", False)) and getattr(args, "robots_file", None) is None:
        raise ValueError("--firecrawl-local requires --robots-file for offline robots preflight")

    if getattr(args, "live_firecrawl", False):
        if getattr(args, "retained_capture", None) or getattr(
            args, "retained_captures_manifest", None
        ):
            raise ValueError("--live-firecrawl cannot be combined with retained capture flags")
        if getattr(args, "robots_file", None) is None:
            raise ValueError("--live-firecrawl requires --robots-file for offline robots preflight")
        if not bool(getattr(args, "confirm_no_overage", False)):
            raise ValueError("--live-firecrawl requires --confirm-no-overage")
        api_key = environment.get("FIRECRAWL_API_KEY", "").strip()
        return (
            FirecrawlHttpTransport(
                api_key=api_key,
                enabled=True,
                retain_dir=(
                    Path(args.retain_responses_dir)
                    if getattr(args, "retain_responses_dir", None)
                    else None
                ),
            ),
            robots,
        )

    manifest_path = getattr(args, "retained_captures_manifest", None)
    if manifest_path is not None:
        raw_manifest = read_structured(Path(manifest_path))
        if not isinstance(raw_manifest, dict):
            raise ValueError("--retained-captures-manifest must be a mapping of target_id to path")
        transports_by_target: dict[str, RetainedCaptureTransport] = {}

        def _from_manifest(target: WatchTarget, _policy: SourcePolicyRecord) -> FirecrawlTransport:
            if target.target_id not in raw_manifest:
                return _UnconfiguredFirecrawlTransport()
            if target.target_id not in transports_by_target:
                capture_file = Path(str(raw_manifest[target.target_id]))
                transports_by_target[target.target_id] = RetainedCaptureTransport.from_file(
                    capture_file,
                    canonical_url=target.canonical_url,
                )
            return transports_by_target[target.target_id]

        return _from_manifest, robots

    capture_arg = getattr(args, "retained_capture", None)
    if capture_arg is not None:
        capture_path = Path(capture_arg)
        cached_transports: dict[str, RetainedCaptureTransport] = {}

        def _single_capture(target: WatchTarget, _policy: SourcePolicyRecord) -> FirecrawlTransport:
            if target.target_id not in cached_transports:
                cached_transports[target.target_id] = RetainedCaptureTransport.from_file(
                    capture_path,
                    canonical_url=target.canonical_url,
                )
            return cached_transports[target.target_id]

        return _single_capture, robots

    return _UnconfiguredFirecrawlTransport(), robots


def _build_cli_local_transport(
    args: argparse.Namespace,
    *,
    environment: Mapping[str, str],
) -> tuple[
    FirecrawlTransport | Callable[[WatchTarget, SourcePolicyRecord], FirecrawlTransport] | None,
    bool,
]:
    local_manifest = getattr(args, "retained_local_manifest", None)
    if local_manifest is not None:
        raw_manifest = read_structured(Path(local_manifest))
        if not isinstance(raw_manifest, dict):
            raise ValueError("--retained-local-manifest must be a mapping of target_id to path")
        cached: dict[str, RetainedCaptureTransport] = {}

        def _from_local_manifest(
            target: WatchTarget, _policy: SourcePolicyRecord
        ) -> FirecrawlTransport:
            if target.target_id not in raw_manifest:
                return _UnconfiguredFirecrawlTransport()
            if target.target_id not in cached:
                cached[target.target_id] = RetainedCaptureTransport.from_file(
                    Path(str(raw_manifest[target.target_id])),
                    canonical_url=target.canonical_url,
                    credits_cost=0,
                    cache_state="retained_local_capture",
                )
            return cached[target.target_id]

        return _from_local_manifest, True

    local_capture = getattr(args, "retained_local_capture", None)
    if local_capture is not None:
        capture_path = Path(local_capture)
        cached_single: dict[str, RetainedCaptureTransport] = {}

        def _single_local(target: WatchTarget, _policy: SourcePolicyRecord) -> FirecrawlTransport:
            if target.target_id not in cached_single:
                cached_single[target.target_id] = RetainedCaptureTransport.from_file(
                    capture_path,
                    canonical_url=target.canonical_url,
                    credits_cost=0,
                    cache_state="retained_local_capture",
                )
            return cached_single[target.target_id]

        return _single_local, True

    if bool(getattr(args, "firecrawl_local", False)):
        base_url = str(
            getattr(args, "firecrawl_local_url", None) or DEFAULT_FIRECRAWL_LOCAL_URL
        )
        token = getattr(args, "firecrawl_local_token", None) or environment.get(
            "FIRECRAWL_LOCAL_TOKEN"
        )
        retain_dir = (
            Path(args.retain_responses_dir)
            if getattr(args, "retain_responses_dir", None)
            else None
        )
        return (
            FirecrawlLocalTransport(
                base_url=base_url,
                enabled=True,
                token=token,
                retain_dir=retain_dir,
            ),
            True,
        )
    return None, False


def run_acquire(
    args: argparse.Namespace,
    *,
    store: FinancialIngestionStore,
    artifacts: ContentAddressedStore,
    seeds_dir: Path,
    environment: Mapping[str, str],
    now: Callable[[], datetime],
) -> int:
    sources = (
        load_discovery_sources(Path(args.discovery_sources), today=now().date())
        if args.discovery_sources
        else ()
    )
    aggregator_domains = tuple(source.domain for source in sources)
    policies_by_id = {p.policy_id: p for p in store.list_source_policies()}
    if args.source_policy:
        loaded_policies = load_source_policies(
            Path(args.source_policy), aggregator_domains=aggregator_domains
        )
        for item in loaded_policies:
            store.put_source_policy(item)
            policies_by_id[item.policy_id] = item
    target_id = args.target_id
    if args.watch_target:
        loaded_targets = load_watchlist(
            Path(args.watch_target),
            policies=policies_by_id,
            aggregator_domains=aggregator_domains,
            allow_firecrawl=True,
        )
        selected_target = _select(loaded_targets, args.target_id, "target_id", args.watch_target)
        for target_item in loaded_targets:
            store.put_watch_target(target_item)
        target_id = selected_target.target_id
    if not target_id:
        print("refused: invalid input: --target-id or --watch-target is required", file=sys.stderr)
        return 2

    try:
        ext_config, ext_by_target = _build_cli_extraction_config(args)
        wiring = recurring_cli.build_welcome_wiring(args, seeds_dir=seeds_dir)
        ext_by_target = {**ext_by_target, **wiring.ext_by_target}
        transport, default_robots = _build_cli_transport_and_robots(args, environment=environment)
        local_transport, local_enabled = _build_cli_local_transport(args, environment=environment)
        control = _build_cli_control(args, store)
    except (ValidationError, ValueError) as invalid:
        print(f"refused: invalid input: {_describe_invalid(invalid)}", file=sys.stderr)
        return 2

    hosted_configured = not isinstance(transport, _UnconfiguredFirecrawlTransport)
    hosted_enabled = not bool(getattr(args, "disable_firecrawl", False))
    hosted_extract = (
        hosted_enabled
        and hosted_configured
        and not bool(getattr(args, "disable_hosted_extraction", False))
    )
    acquisition_service = DurableAcquisitionService(
        store=store,
        artifacts=artifacts,
        control=control,
        transport=transport,
        local_transport=local_transport,
        extraction_config=ext_config,
        extraction_configs_by_target=ext_by_target,
        welcome_targets=wiring.targets,
        published_welcome_rows=wiring.published_rows,
        seeds_dir=seeds_dir,
        default_robots=default_robots,
        firecrawl_enabled=hosted_enabled,
        firecrawl_local_enabled=local_enabled,
        allow_cloud_check_fallback=bool(getattr(args, "allow_cloud_check_fallback", False)),
        hosted_extraction_enabled=hosted_extract,
        estimated_credits=args.estimated_credits,
        max_bytes=args.max_bytes,
        max_pages=args.max_pages,
        timeout_seconds=args.timeout_seconds,
        forced_freshness=bool(args.forced_freshness),
        run_id=args.run_id,
        now=now,
    )
    outcome = acquisition_service.acquire_sync(
        target_id,
        client_event_id=args.client_event_id,
    )
    print(json.dumps(outcome.to_dict(), indent=2, sort_keys=True))
    if outcome.state not in {"completed", "unchanged"}:
        print(f"refused: {outcome.state}: {outcome.diagnostic}", file=sys.stderr)
        return 2
    return 0


def run_refresh_due(
    args: argparse.Namespace,
    *,
    store: FinancialIngestionStore,
    artifacts: ContentAddressedStore,
    seeds_dir: Path,
    environment: Mapping[str, str],
    now: Callable[[], datetime],
) -> int:
    sources = (
        load_discovery_sources(Path(args.discovery_sources), today=now().date())
        if args.discovery_sources
        else ()
    )
    aggregator_domains = tuple(source.domain for source in sources)
    policies_by_id = {p.policy_id: p for p in store.list_source_policies()}
    if args.source_policies:
        loaded_policies = load_source_policies(
            Path(args.source_policies), aggregator_domains=aggregator_domains
        )
        for item in loaded_policies:
            store.put_source_policy(item)
            policies_by_id[item.policy_id] = item
    if args.watchlist:
        loaded_targets = load_watchlist(
            Path(args.watchlist),
            policies=policies_by_id,
            aggregator_domains=aggregator_domains,
            allow_firecrawl=True,
        )
        for target_item in loaded_targets:
            store.put_watch_target(target_item)

    try:
        ext_config, ext_by_target = _build_cli_extraction_config(args)
        wiring = recurring_cli.build_welcome_wiring(args, seeds_dir=seeds_dir)
        ext_by_target = {**ext_by_target, **wiring.ext_by_target}
        transport, default_robots = _build_cli_transport_and_robots(args, environment=environment)
        local_transport, local_enabled = _build_cli_local_transport(args, environment=environment)
        control = _build_cli_control(args, store)
    except (ValidationError, ValueError) as invalid:
        print(f"refused: invalid input: {_describe_invalid(invalid)}", file=sys.stderr)
        return 2

    hosted_configured = not isinstance(transport, _UnconfiguredFirecrawlTransport)
    hosted_enabled = not bool(getattr(args, "disable_firecrawl", False))
    hosted_extract = (
        hosted_enabled
        and hosted_configured
        and not bool(getattr(args, "disable_hosted_extraction", False))
    )
    acquisition_service = DurableAcquisitionService(
        store=store,
        artifacts=artifacts,
        control=control,
        transport=transport,
        local_transport=local_transport,
        extraction_config=ext_config,
        extraction_configs_by_target=ext_by_target,
        welcome_targets=wiring.targets,
        published_welcome_rows=wiring.published_rows,
        seeds_dir=seeds_dir,
        default_robots=default_robots,
        firecrawl_enabled=hosted_enabled,
        firecrawl_local_enabled=local_enabled,
        allow_cloud_check_fallback=bool(getattr(args, "allow_cloud_check_fallback", False)),
        hosted_extraction_enabled=hosted_extract,
        estimated_credits=args.estimated_credits,
        max_bytes=args.max_bytes,
        max_pages=args.max_pages,
        timeout_seconds=args.timeout_seconds,
        forced_freshness=bool(args.forced_freshness),
        run_id=args.run_id,
        now=now,
    )
    batch = acquisition_service.refresh_due_sync(
        limit=args.limit,
        client_event_prefix=args.client_event_prefix,
    )
    args.batch_result = batch.to_dict()  # for a scheduled run's per-source summary
    print(json.dumps(batch.to_dict(), indent=2, sort_keys=True))
    return 0


def build_applier(
    data_dir: Path, store: FinancialIngestionStore, *, now: Callable[[], datetime]
) -> ControlledApplier:
    """The controlled applier, with its ledger and journals beside the ingestion data."""
    return ControlledApplier(
        store=store,
        service_factory=lambda seeds: build_runtime(data_dir, seeds, now=now)[1],
        planner_factory=lambda seeds: build_runtime(data_dir, seeds, now=now)[2],
        ledger=ApplyStore(data_dir / "apply.sqlite", now=now),
        writer=SeedWriter(state_dir=data_dir / "apply_state", now=now),
        now=now,
    )


def run_apply_command(args: argparse.Namespace, applier: ControlledApplier) -> int:
    """confirm-origin, apply, rollback, recover and coverage: each an explicit operator action."""
    try:
        if args.command == "confirm-origin":
            confirmation, created = applier.confirm_origin(
                proposal_id=args.proposal_id,
                document_class=args.document_class,
                curator_id=args.curator_id,
                statement=args.statement,
                seeds_dir=Path(args.seeds_dir),
            )
            print(
                json.dumps({"created": created, **confirmation.model_dump(mode="json")}, indent=2)
            )
        elif args.command == "apply":
            record = applier.apply(
                bundle_sha256=args.bundle_sha256,
                seeds_dir=Path(args.seeds_dir),
                curator_id=args.curator_id,
                reason=args.reason,
                client_event_id=args.client_event_id,
            )
            print(record.model_dump_json(indent=2))
        elif args.command == "rollback":
            record = applier.rollback(
                apply_id=args.apply_id,
                curator_id=args.curator_id,
                reason=args.reason,
                seeds_dir=Path(args.seeds_dir),
            )
            print(record.model_dump_json(indent=2))
        elif args.command == "recover":
            outcomes = applier.recover(Path(args.seeds_dir))
            print(json.dumps([{"apply_id": a, "outcome": o} for a, o in outcomes], indent=2))
        else:
            print(json.dumps(applier.coverage(Path(args.seeds_dir)), indent=2))
    except ApplyRefused as refusal:
        print(f"refused: {refusal.code}: {refusal}", file=sys.stderr)
        return 2
    except (SeedWriteError, ApplyLedgerError) as failure:
        print(f"refused: {failure.code}: {failure}", file=sys.stderr)
        return 2
    return 0


def _add_local_firecrawl_arguments(cmd: argparse.ArgumentParser) -> None:
    cmd.add_argument("--firecrawl-local", action="store_true", default=False)
    cmd.add_argument("--firecrawl-local-url", default=DEFAULT_FIRECRAWL_LOCAL_URL)
    cmd.add_argument("--firecrawl-local-token", default=None)
    cmd.add_argument("--retained-local-capture", default=None)
    cmd.add_argument("--retained-local-manifest", default=None)
    cmd.add_argument("--allow-cloud-check-fallback", action="store_true", default=False)
    cmd.add_argument("--disable-hosted-extraction", action="store_true", default=False)


def _add_refresh_arguments(refresh_cmd: argparse.ArgumentParser, *, prefix_required: bool) -> None:
    refresh_cmd.add_argument("--data-dir", default=None)
    refresh_cmd.add_argument("--seeds-dir", default=None)
    refresh_cmd.add_argument("--source-policies", default=None)
    refresh_cmd.add_argument("--watchlist", default=None)
    refresh_cmd.add_argument("--discovery-sources", default=None)
    refresh_cmd.add_argument("--limit", type=int, default=10)
    refresh_cmd.add_argument("--client-event-prefix", required=prefix_required)
    refresh_cmd.add_argument("--retained-capture", default=None)
    refresh_cmd.add_argument("--retained-captures-manifest", default=None)
    refresh_cmd.add_argument("--live-firecrawl", action="store_true", default=False)
    refresh_cmd.add_argument("--retain-responses-dir", default=None)
    refresh_cmd.add_argument("--confirm-no-overage", action="store_true", default=False)
    refresh_cmd.add_argument("--disable-firecrawl", action="store_true", default=False)
    refresh_cmd.add_argument("--robots-file", default=None)
    refresh_cmd.add_argument(
        "--extraction-mode",
        choices=("disabled", "scripted_replay", "curator_authored"),
        default=None,
    )
    refresh_cmd.add_argument("--scripted-extraction", default=None)
    refresh_cmd.add_argument("--extractor-version", default="firecrawl-fi2-extractor-v1")
    refresh_cmd.add_argument("--per-request-credits", type=int, default=1)
    refresh_cmd.add_argument("--per-run-credits", type=int, default=5)
    refresh_cmd.add_argument("--per-month-credits", type=int, default=20)
    refresh_cmd.add_argument("--pricing-version", default="firecrawl-v2-scrape-2026-11")
    refresh_cmd.add_argument("--estimated-credits", type=int, default=1)
    refresh_cmd.add_argument("--run-id", default="firecrawl-refresh-due")
    refresh_cmd.add_argument("--forced-freshness", action="store_true", default=False)
    refresh_cmd.add_argument("--max-bytes", type=int, default=StageLimits.max_bytes)
    refresh_cmd.add_argument("--max-pages", type=int, default=StageLimits.max_pages)
    refresh_cmd.add_argument("--timeout-seconds", type=int, default=StageLimits.timeout_seconds)
    _add_local_firecrawl_arguments(refresh_cmd)
    recurring_cli.add_arguments(refresh_cmd)


def main(argv: Sequence[str] | None = None, *, env: Mapping[str, str] | None = None) -> int:
    # `env or {}` would make the real process environment unreachable from the CLI.
    environment = os.environ if env is None else env
    parser = argparse.ArgumentParser(prog="python -m ingestion.review_server")
    sub = parser.add_subparsers(dest="command", required=True)
    add = sub.add_parser("add-curator")
    add.add_argument("--data-dir", default=None)
    add.add_argument("--curator-id", required=True)
    add.add_argument("--display-name", required=True)
    serve = sub.add_parser("serve")
    serve.add_argument("--data-dir", default=None)
    serve.add_argument("--seeds-dir", default=None)
    serve.add_argument("--curator-id", required=True)
    serve.add_argument("--port", type=int, default=8765)
    serve.add_argument("--host", default="127.0.0.1")
    inspect = sub.add_parser("inspect")
    inspect.add_argument("--data-dir", default=None)
    inspect.add_argument("--seeds-dir", default=None)
    inspect.add_argument("--proposal-id", required=True)
    reopen = sub.add_parser("reopen")
    reopen.add_argument("--data-dir", default=None)
    reopen.add_argument("--seeds-dir", default=None)
    reopen.add_argument("--proposal-id", required=True)
    readiness = sub.add_parser("readiness")
    readiness.add_argument("--data-dir", default=None)
    readiness.add_argument("--seeds-dir", default=None)
    readiness.add_argument("--wallet-card", action="append", default=None)
    readiness.add_argument("--findings", default=None)
    readiness.add_argument("--format", choices=("md", "json"), default="md")
    readiness.add_argument("--out", default=None)
    queue = sub.add_parser("review-queue")
    queue.add_argument("--data-dir", default=None)
    queue.add_argument("--seeds-dir", default=None)
    queue.add_argument(
        "--status", action="append", choices=[s.value for s in ProposalStatus], default=None
    )
    queue.add_argument("--format", choices=("md", "json"), default="md")
    queue.add_argument("--out", default=None)
    status = sub.add_parser("status")
    status.add_argument("--data-dir", default=None)
    status.add_argument("--seeds-dir", default=None)
    decide = sub.add_parser("decision")
    decide.add_argument("--data-dir", default=None)
    decide.add_argument("--seeds-dir", default=None)
    decide.add_argument("--proposal-id", required=True)
    decide.add_argument("--curator-id", required=True)
    decide.add_argument(
        "--action", choices=("approve", "edit", "reject", "reverify"), required=True
    )
    decide.add_argument("--reason", required=True)
    decide.add_argument("--expected-version", type=int, required=True)
    decide.add_argument("--client-event-id", required=True)
    decide.add_argument("--curator-confidence", type=float, default=None)
    decide.add_argument("--edits-json", default="[]")
    bundle = sub.add_parser("bundle")
    bundle.add_argument("--data-dir", default=None)
    bundle.add_argument("--seeds-dir", default=None)
    bundle.add_argument("--curator-id", required=True)
    bundle.add_argument("--client-event-id", required=True)
    bundle.add_argument("--proposal-id", action="append", default=None)
    dry = sub.add_parser("dry-run")
    dry.add_argument("--data-dir", default=None)
    dry.add_argument("--seeds-dir", default=None)
    dry.add_argument("--bundle-sha256", required=True)
    stage = sub.add_parser("stage-capture")
    stage.add_argument("--data-dir", default=None)
    stage.add_argument("--seeds-dir", default=None)
    stage.add_argument("--catalog-dir", default=None)
    stage.add_argument("--capture", default=None)
    stage.add_argument("--existing-snapshot-id", default=None)
    stage.add_argument("--source-policy", required=True)
    stage.add_argument("--policy-id", default=None)
    stage.add_argument("--watch-target", required=True)
    stage.add_argument("--target-id", default=None)
    stage.add_argument("--extraction", required=True)
    stage.add_argument(
        "--document-class", required=True, choices=("card_page", "offer_page", "tnc_pdf")
    )
    stage.add_argument("--discovery-sources", default=None)
    stage.add_argument("--max-bytes", type=int, default=StageLimits.max_bytes)
    stage.add_argument("--max-pages", type=int, default=StageLimits.max_pages)
    stage.add_argument("--timeout-seconds", type=int, default=StageLimits.timeout_seconds)
    stage.add_argument(
        "--captured-at",
        type=_aware_timestamp,
        default=None,
        help="when the document was actually captured (ISO-8601 with a UTC offset); "
        "default: now, which is only true for a document saved just now",
    )
    pack_cmd = sub.add_parser("reading-pack", help="text and instructions for an AI to read a card")
    pack_cmd.add_argument("--capture", required=True)
    pack_cmd.add_argument("--source-policy", required=True)
    pack_cmd.add_argument("--policy-id", default=None)
    pack_cmd.add_argument("--document-class", required=True, choices=("card_page", "tnc_pdf"))
    pack_cmd.add_argument("--card", action="append", required=True, metavar="ID=PRINTED NAME")
    pack_cmd.add_argument("--out", required=True)
    draft_cmd = sub.add_parser("check-draft", help="check an AI's card draft against its pack")
    draft_cmd.add_argument("--pack", required=True)
    draft_cmd.add_argument("--draft", required=True)
    draft_cmd.add_argument("--curator-id", required=True)
    draft_cmd.add_argument("--out", required=True)
    lead = sub.add_parser("add-lead")
    lead.add_argument("--data-dir", default=None)
    lead.add_argument("--seeds-dir", default=None)
    lead.add_argument("--lead", required=True)
    lead.add_argument("--discovery-sources", required=True)
    promote = sub.add_parser("promote-lead")
    promote.add_argument("--data-dir", default=None)
    promote.add_argument("--seeds-dir", default=None)
    promote.add_argument("--lead-id", required=True)
    promote.add_argument("--curator-id", required=True)
    promote.add_argument("--source-policy", required=True)
    promote.add_argument("--policy-id", default=None)
    promote.add_argument("--discovery-sources", default=None)
    promote.add_argument("--table", default="cards")
    promote.add_argument("--row-id", required=True)
    promote.add_argument("--out", required=True)
    promote.add_argument(
        "--backend",
        choices=("manual", "local", "firecrawl", "firecrawl_local"),
        default="manual",
    )
    promote.add_argument(
        "--page-kind",
        choices=("manual_capture", "card_page", "offer_page"),
        default="manual_capture",
    )
    promote.add_argument("--allow-existing-row", action="store_true", default=False)
    import_nl = sub.add_parser("import-newsletter-leads")
    import_nl.add_argument("--data-dir", default=None)
    import_nl.add_argument("--seeds-dir", default=None)
    import_nl.add_argument("--proposals-file", required=True)
    import_nl.add_argument("--discovery-sources", default=None)
    import_nl.add_argument("--issuer-url-map", default=None)
    list_leads_cmd = sub.add_parser("list-leads")
    list_leads_cmd.add_argument("--data-dir", default=None)
    list_leads_cmd.add_argument("--seeds-dir", default=None)
    list_leads_cmd.add_argument(
        "--status", choices=("pending", "promoted", "rejected", "duplicate"), default=None
    )
    parse_pdf_cmd = sub.add_parser("parse-pdf")
    parse_pdf_cmd.add_argument("--data-dir", default=None)
    parse_pdf_cmd.add_argument("--seeds-dir", default=None)
    parse_pdf_cmd.add_argument("--pdf", required=True)
    parse_pdf_cmd.add_argument("--source-policy", required=True)
    parse_pdf_cmd.add_argument("--policy-id", default=None)
    parse_pdf_cmd.add_argument("--watch-target", required=True)
    parse_pdf_cmd.add_argument("--target-id", default=None)
    parse_pdf_cmd.add_argument("--discovery-sources", default=None)
    parse_pdf_cmd.add_argument("--client-event-id", required=True)
    parse_pdf_cmd.add_argument("--max-pages", type=int, default=10)
    parse_pdf_cmd.add_argument("--max-bytes", type=int, default=StageLimits.max_bytes)
    parse_pdf_cmd.add_argument("--mode", choices=("auto", "fast", "ocr"), default="auto")
    parse_pdf_cmd.add_argument("--timeout-seconds", type=int, default=60)
    parse_pdf_cmd.add_argument("--retained-parse-response", default=None)
    parse_pdf_cmd.add_argument("--live-firecrawl", action="store_true", default=False)
    parse_pdf_cmd.add_argument("--retain-responses-dir", default=None)
    parse_pdf_cmd.add_argument("--confirm-no-overage", action="store_true", default=False)
    parse_pdf_cmd.add_argument("--per-request-credits", type=int, default=10)
    parse_pdf_cmd.add_argument("--per-run-credits", type=int, default=10)
    parse_pdf_cmd.add_argument("--per-month-credits", type=int, default=20)
    parse_pdf_cmd.add_argument("--pricing-version", default="firecrawl-v2-parse-2026-12")
    parse_pdf_cmd.add_argument("--run-id", default="firecrawl-pdf-parse")
    parse_pdf_cmd.add_argument("--lifetime-credits", type=int, default=None)
    parse_pdf_cmd.add_argument("--opening-credits-used", type=int, default=0)
    check = sub.add_parser("check-config")
    check.add_argument("--source-policies", default=None)
    check.add_argument("--discovery-sources", default=None)
    check.add_argument("--watchlist", default=None)
    check.add_argument("--allow-firecrawl", action="store_true", default=False)
    acquire_cmd = sub.add_parser("acquire")
    acquire_cmd.add_argument("--data-dir", default=None)
    acquire_cmd.add_argument("--seeds-dir", default=None)
    acquire_cmd.add_argument("--source-policy", default=None)
    acquire_cmd.add_argument("--policy-id", default=None)
    acquire_cmd.add_argument("--watch-target", default=None)
    acquire_cmd.add_argument("--target-id", default=None)
    acquire_cmd.add_argument("--discovery-sources", default=None)
    acquire_cmd.add_argument("--client-event-id", required=True)
    acquire_cmd.add_argument("--retained-capture", default=None)
    acquire_cmd.add_argument("--live-firecrawl", action="store_true", default=False)
    acquire_cmd.add_argument(
        "--retain-responses-dir",
        default=None,
        help="private directory that keeps every complete live response before analysis",
    )
    acquire_cmd.add_argument("--confirm-no-overage", action="store_true", default=False)
    acquire_cmd.add_argument("--disable-firecrawl", action="store_true", default=False)
    acquire_cmd.add_argument("--robots-file", default=None)
    acquire_cmd.add_argument(
        "--extraction-mode",
        choices=("disabled", "scripted_replay", "curator_authored"),
        default=None,
    )
    acquire_cmd.add_argument("--scripted-extraction", default=None)
    acquire_cmd.add_argument("--extractor-version", default="firecrawl-fi2-extractor-v1")
    acquire_cmd.add_argument("--per-request-credits", type=int, default=1)
    acquire_cmd.add_argument("--per-run-credits", type=int, default=5)
    acquire_cmd.add_argument("--per-month-credits", type=int, default=20)
    acquire_cmd.add_argument("--pricing-version", default="firecrawl-v2-scrape-2026-11")
    acquire_cmd.add_argument("--estimated-credits", type=int, default=1)
    acquire_cmd.add_argument("--run-id", default="firecrawl-acquire")
    acquire_cmd.add_argument("--forced-freshness", action="store_true", default=False)
    acquire_cmd.add_argument("--max-bytes", type=int, default=StageLimits.max_bytes)
    acquire_cmd.add_argument("--max-pages", type=int, default=StageLimits.max_pages)
    acquire_cmd.add_argument("--timeout-seconds", type=int, default=StageLimits.timeout_seconds)
    _add_local_firecrawl_arguments(acquire_cmd)
    refresh_cmd = sub.add_parser("refresh-due")
    _add_refresh_arguments(refresh_cmd, prefix_required=True)
    recurring_cmd = sub.add_parser("recurring-run")
    _add_refresh_arguments(recurring_cmd, prefix_required=False)
    recurring_cli.add_recurring_arguments(recurring_cmd)
    recurring_cli.add_arguments(acquire_cmd)
    recurring_cli.add_commands(sub)
    confirm = sub.add_parser("confirm-origin")
    confirm.add_argument("--data-dir", default=None)
    confirm.add_argument("--seeds-dir", required=True)
    confirm.add_argument("--proposal-id", required=True)
    confirm.add_argument(
        "--document-class", required=True, choices=("card_page", "offer_page", "tnc_pdf")
    )
    confirm.add_argument("--curator-id", required=True)
    confirm.add_argument("--statement", required=True)
    apply_cmd = sub.add_parser("apply")
    apply_cmd.add_argument("--data-dir", default=None)
    apply_cmd.add_argument("--seeds-dir", required=True)
    apply_cmd.add_argument("--bundle-sha256", required=True)
    apply_cmd.add_argument("--curator-id", required=True)
    apply_cmd.add_argument("--reason", required=True)
    apply_cmd.add_argument("--client-event-id", required=True)
    rollback = sub.add_parser("rollback")
    rollback.add_argument("--data-dir", default=None)
    rollback.add_argument("--seeds-dir", required=True)
    rollback.add_argument("--apply-id", required=True)
    rollback.add_argument("--curator-id", required=True)
    rollback.add_argument("--reason", required=True)
    recover = sub.add_parser("recover")
    recover.add_argument("--data-dir", default=None)
    recover.add_argument("--seeds-dir", required=True)
    coverage = sub.add_parser("coverage")
    coverage.add_argument("--data-dir", default=None)
    coverage.add_argument("--seeds-dir", required=True)
    demo = sub.add_parser("demo")
    demo.add_argument("--data-dir", default=None)
    demo.add_argument("--seeds-dir", default=None)
    args = parser.parse_args(argv)
    assert_local_profile(environment)

    def now() -> datetime:
        return datetime.now(UTC)

    if args.command == "check-config":
        try:
            return check_config(args, today=now())
        except ConfigValidationError as error:
            return _config_refusal(error)
    if args.command in {"reading-pack", "check-draft"}:
        try:
            return (
                run_reading_pack(args) if args.command == "reading-pack" else run_check_draft(args)
            )
        except ConfigValidationError as error:
            return _config_refusal(error)
        except (OSError, ValueError) as error:
            print(f"refused: {error}", file=sys.stderr)
            return 2
    repo_root = Path(__file__).resolve().parents[2]
    if args.command == "readiness":
        return run_readiness(args, environment=environment, repo_root=repo_root, now=now)
    data_dir = resolve_data_dir(args.data_dir, env=environment, repo_root=repo_root)
    if args.command == "review-queue" and not (data_dir / "ingestion.sqlite").exists():
        print(f"refused: no ingestion database in {data_dir}", file=sys.stderr)
        return 2

    if args.command == "add-curator":
        return add_curator(data_dir, args.curator_id, args.display_name, now=now)
    from core.db import SEEDS_DIR

    store, service, planner = build_runtime(
        data_dir, Path(args.seeds_dir) if args.seeds_dir else SEEDS_DIR, now=now
    )
    if args.command in {"confirm-origin", "apply", "rollback", "recover", "coverage"}:
        return run_apply_command(args, build_applier(data_dir, store, now=now))
    if args.command in {"add-lead", "promote-lead"}:
        runner = run_add_lead if args.command == "add-lead" else run_promote_lead
        try:
            return runner(
                args,
                store=store,
                seeds_dir=Path(args.seeds_dir) if args.seeds_dir else SEEDS_DIR,
                now=now,
            )
        except ConfigValidationError as error:
            return _config_refusal(error)
    if args.command == "import-newsletter-leads":
        try:
            return run_import_newsletter_leads(args, store=store, now=now)
        except ConfigValidationError as error:
            return _config_refusal(error)
    if args.command == "list-leads":
        return run_list_leads(args, store=store)
    if args.command == "parse-pdf":
        try:
            return run_parse_pdf(
                args,
                store=store,
                artifacts=service.artifacts,
                environment=environment,
                now=now,
            )
        except ConfigValidationError as error:
            return _config_refusal(error)
    if args.command == "stage-capture":
        try:
            return run_stage_capture(
                args,
                store=store,
                artifacts=service.artifacts,
                seeds_dir=Path(args.seeds_dir) if args.seeds_dir else SEEDS_DIR,
                now=now,
            )
        except ConfigValidationError as error:
            return _config_refusal(error)
    if args.command in recurring_cli.WELCOME_COMMANDS:
        return recurring_cli.run_welcome_command(
            args, data_dir=data_dir, store=store, artifacts=service.artifacts, now=now
        )
    if args.command == "recurring-run":
        recurring_seeds = Path(args.seeds_dir) if args.seeds_dir else SEEDS_DIR
        return recurring_cli.run_recurring(
            args,
            data_dir=data_dir,
            refresh_due=lambda a: run_refresh_due(
                a,
                store=store,
                artifacts=service.artifacts,
                seeds_dir=recurring_seeds,
                environment=environment,
                now=now,
            ),
            now=now,
        )
    if args.command in {"acquire", "refresh-due"}:
        acq_runner = run_acquire if args.command == "acquire" else run_refresh_due
        try:
            return acq_runner(
                args,
                store=store,
                artifacts=service.artifacts,
                seeds_dir=Path(args.seeds_dir) if args.seeds_dir else SEEDS_DIR,
                environment=environment,
                now=now,
            )
        except ConfigValidationError as error:
            return _config_refusal(error)
    if args.command == "review-queue":
        statuses = tuple(ProposalStatus(v) for v in (args.status or ["pending"]))
        as_of = now()
        items = build_review_queue(
            store=store,
            service=service,
            as_of=as_of,
            statuses=statuses,
            data_dir_hint=str(data_dir),
        )
        text = (
            render_queue_markdown(items, as_of=as_of)
            if args.format == "md"
            else json.dumps([i.model_dump(mode="json") for i in items], indent=2, sort_keys=True)
        )
        return emit_local_report(text, args.out, repo_root=repo_root)
    if args.command == "status":
        print(
            json.dumps(
                build_status(store=store, service=service, planner=planner),
                indent=2,
                sort_keys=True,
                default=str,
            )
        )
        return 0
    if args.command in {"inspect", "reopen"}:
        try:
            context = service.context(args.proposal_id)
        except KeyError:
            print(f"refused: unknown proposal {args.proposal_id!r}", file=sys.stderr)
            return 2
        payload = {
            "proposal": context.proposal.model_dump(mode="json"),
            "current_row": context.current_row,
            "current_row_sha256": context.current_row_sha256,
            "field_diffs": [diff.model_dump(mode="json") for diff in context.field_diffs],
            "evidence": [item.model_dump(mode="json") for item in context.evidence],
            "findings": [finding.model_dump(mode="json") for finding in context.computed_findings],
            "decisions": [decision.model_dump(mode="json") for decision in context.decisions],
            "audit_events": context.audit_events,
        }
        print(json.dumps(payload, indent=2, sort_keys=True, default=str))
        return 0
    if args.command == "decision":
        try:
            edits = tuple(
                CuratorFieldEdit.model_validate(item) for item in json.loads(args.edits_json)
            )
            request = DecisionRequest(
                proposal_id=args.proposal_id,
                action=args.action,
                reason=args.reason,
                expected_version=args.expected_version,
                client_event_id=args.client_event_id,
                curator_confidence=args.curator_confidence,
                edits=edits,
            )
        except (ValidationError, ValueError) as invalid:
            # Only the arguments the operator typed are reported this way; a validation error
            # raised anywhere else is a bug and keeps its traceback.
            print(f"refused: invalid input: {_describe_invalid(invalid)}", file=sys.stderr)
            return 2
        print(service.decide(request, curator_id=args.curator_id).model_dump_json(indent=2))
        return 0
    if args.command == "bundle":
        record, created = planner.build(
            proposal_ids=tuple(args.proposal_id) if args.proposal_id else None,
            curator_id=args.curator_id,
            client_event_id=args.client_event_id,
        )
        print(
            json.dumps(
                {
                    "record": record.model_dump(mode="json"),
                    "bundle": created.model_dump(mode="json"),
                },
                indent=2,
                sort_keys=True,
            )
        )
        return 0
    if args.command == "dry-run":
        print(planner.dry_run(args.bundle_sha256).model_dump_json(indent=2))
        return 0
    if args.command == "demo":
        proposal_id = create_scripted_demo_proposal(
            store=store,
            service=service,
            seeds_dir=Path(args.seeds_dir) if args.seeds_dir else SEEDS_DIR,
            now=now(),
        )
        print(
            json.dumps(
                {"proposal_id": proposal_id, "synthetic": True, "manual_upload": True},
                sort_keys=True,
            )
        )
        return 0
    host = resolve_bind_host(args.host)
    if store.get_curator(args.curator_id) is None:
        print("unknown curator", file=sys.stderr)
        return 2
    sessions = SessionRegistry(now=now)
    token = sessions.issue_login_token(args.curator_id)
    print(f"FI3 review login token: {token}", file=sys.stderr)
    import uvicorn

    app = create_review_app(
        service=service, planner=planner, sessions=sessions, config=ReviewAppConfig(port=args.port)
    )
    uvicorn.Server(
        uvicorn.Config(
            app,
            host=host,
            port=args.port,
            access_log=False,
            server_header=False,
            proxy_headers=False,
            log_level="warning",
        )
    ).run()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except LocalOnlyError as refusal:
        print(f"refused: {refusal}", file=sys.stderr)
        raise SystemExit(2) from None
    except (IngestionStoreError, ReviewRefusedError) as refusal:
        print(f"refused: {type(refusal).__name__}: {refusal}", file=sys.stderr)
        raise SystemExit(2) from None
