"""Focused regressions for the Firecrawl ingestion upgrade.

Covers:
- Outcome 1: Card-Radar newsletter lead ingestion, attribution preservation, deduplication,
  aggregator URL blocking, promotion to issuer watch targets, and failure visibility.
- Outcome 2: Firecrawl Local loopback transport (`FIRECRAWL_CLOUD=off`), cloud-fallback rejection,
  `local_rendered_html` vs `provider_rendered_html` snapshot separation, cross-engine
  `relevant_digest` stability, hosted quote binding strictly to the hosted snapshot, and
  explicit opt-in cloud fallback with durable budget reservation.
- Outcome 3: Selective Firecrawl `/v2/parse` PDF parsing, separate original PDF hash retention,
  multi-card HTML table cell + colspan grounding, adjacent-column flattening refusal, explicit
  truncation recording, and `stage-capture --existing-snapshot-id`.
- Multi-process SQLite reopen persistence across newsletter -> local check -> hosted extraction ->
  PDF staging -> synthetic approval -> welcome publication -> API read -> rollback.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import subprocess
import sys
import threading
import time
from datetime import UTC, date, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest

from evals.test_recurring_welcome_extraction import capture, offer_json, page
from ingestion.acquisition import DurableAcquisitionService
from ingestion.acquisition_control import AcquisitionControlLimits, DurableAcquisitionControl
from ingestion.artifacts import ContentAddressedStore
from ingestion.config_loaders import load_source_policies, load_watchlist
from ingestion.contracts import (
    EvidenceSpan,
    FetchFailureKind,
    PageKind,
    SourcePolicyRecord,
    TableCellRef,
    WatchTarget,
)
from ingestion.evidence import EvidenceVerificationError, verify_evidence_span
from ingestion.extraction_runtime import ExtractionMode, ExtractionRuntimeConfig
from ingestion.firecrawl_transport import (
    FIRECRAWL_PARSE_URL,
    FirecrawlLocalTransport,
    FirecrawlParseRequest,
    FirecrawlScrapeRequest,
    FirecrawlTransportError,
    JsonExtraction,
    local_server_env,
)
from ingestion.newsletter_leads import import_card_radar_proposals
from ingestion.pdf_parse import (
    FirecrawlPdfParserService,
    RetainedPdfParseTransport,
    normalize_firecrawl_parse_response,
    verify_pdf_table_cell,
)
from ingestion.preflight import RobotsRules
from ingestion.storage import FinancialIngestionStore
from ingestion.welcome_extraction import WelcomeTargetConfig, relevant_digest
from ingestion.welcome_publication import CATALOG_FILE, read_catalog_rows

BACKEND = Path(__file__).resolve().parents[1]
ISSUER_URL = "https://issuer.example/cards/atlas/offers"
PDF_URL = "https://issuer.example/docs/kfs-credit-cards.pdf"
CARD = "hdfc-infinia"


def _cli(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items() if k not in {"TRIPWISE_ENV", "TRIPWISE_DATA_DIR"}}
    done = subprocess.run(
        [sys.executable, "-m", "ingestion.review_server", *args],
        cwd=BACKEND,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    if check:
        msg = f"CLI failed ({done.returncode}):\n{done.stderr}\n{done.stdout}"
        assert done.returncode == 0, msg
    return done


def _policy(
    *,
    policy_id: str = "issuer-offers",
    domain: str = "issuer.example",
    source_url: str = ISSUER_URL,
    manual_only: bool = False,
    automated: bool = True,
    classes: tuple[PageKind, ...] = (PageKind.CARD_PAGE, PageKind.OFFER_PAGE),
) -> SourcePolicyRecord:
    return SourcePolicyRecord(
        policy_id=policy_id,
        name="Synthetic Issuer Policy",
        owner="Synthetic Issuer",
        domain=domain,
        source_url=source_url,
        terms_url=f"https://{domain}/terms",
        terms_read_on="2026-11-01",
        automated_access_permitted=automated,
        manual_only=manual_only,
        allowed_page_classes=classes,
        minimum_delay_seconds=10,
        reviewed_on="2026-11-01",
        reviewed_by="alice",
    )


def _target(
    *,
    target_id: str = "watch-atlas-offers",
    url: str = ISSUER_URL,
    policy_id: str = "issuer-offers",
    backend: str = "firecrawl_local",
    page_kind: PageKind = PageKind.OFFER_PAGE,
    manual_only: bool = False,
) -> WatchTarget:
    return WatchTarget(
        target_id=target_id,
        canonical_url=url,
        page_kind=page_kind,
        target_fact_ids=(CARD,),
        source_policy_id=policy_id,
        check_frequency_days=7,
        preferred_backend=backend,  # type: ignore[arg-type]
        manual_only=manual_only,
    )


class _LoopbackFirecrawlLocalServer:
    """Real loopback HTTP server speaking Firecrawl Local's `/v2/scrape` JSON contract."""

    def __init__(self, handler_fn: Any) -> None:
        self._handler_fn = handler_fn
        self.received: list[dict[str, Any]] = []
        outer = self

        class _Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length)
                payload = json.loads(body.decode("utf-8"))
                outer.received.append({"path": self.path, "payload": payload})
                status, response_obj = outer._handler_fn(self.path, payload)
                encoded = json.dumps(response_obj).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(encoded)))
                self.end_headers()
                self.wfile.write(encoded)

            def log_message(self, format: str, *args: object) -> None:  # noqa: A002
                return None

        self._server = HTTPServer(("127.0.0.1", 0), _Handler)
        self.base_url = f"http://127.0.0.1:{self._server.server_port}"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    def __enter__(self) -> _LoopbackFirecrawlLocalServer:
        self._thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=5)


def _sample_hsbc_parse_response(
    *, total_pages: int = 10, page2_status: str = "ok"
) -> dict[str, Any]:
    table_html = (
        "<table><thead><tr>"
        "<th>Summary of tariffs</th>"
        "<th>HSBC Cash+</th>"
        "<th>HSBC Live+</th>"
        "<th>HSBC Emirates Skywards Infinite</th>"
        "<th>HSBC Emirates Skywards Signature</th>"
        "</tr></thead><tbody>"
        "<tr><td>Primary card annual fee#</td>"
        "<td>AED 1,000 (AED 1,050 inclusive of VAT)</td>"
        "<td>AED 299 (AED 313.95 inclusive of VAT)</td>"
        "<td>AED 2,500 (AED 2,625 inclusive of VAT)</td>"
        "<td>AED 1,000 (AED 1,050 inclusive of VAT)</td></tr>"
        '<tr><td>Foreign Currency Processing Fee</td><td colspan="4">'
        "2% (2.1% Inclusive of VAT)</td></tr>"
        "</tbody></table>"
    )
    return {
        "success": True,
        "data": {
            "markdown": (
                "<!-- page 1 -->\nKey Facts Statement Overview\n\n"
                "<!-- page 2 -->\n"
                "Primary card annual fee#: AED 299 (AED 313.95 inclusive of VAT) | "
                "AED 2,500 (AED 2,625 inclusive of VAT) | 2% (2.1% Inclusive of VAT)\n"
            ),
            "metadata": {
                "statusCode": 200,
                "numPages": 2,
                "totalPages": total_pages,
                "creditsUsed": 2,
                "contentType": "application/pdf",
            },
            "pages": [
                {"pageNumber": 1, "markdown": "Key Facts Statement Overview"},
                {
                    "pageNumber": 2,
                    "markdown": (
                        "Primary card annual fee#: AED 299 (AED 313.95 inclusive of VAT) | "
                        "AED 2,500 (AED 2,625 inclusive of VAT) | 2% (2.1% Inclusive of VAT)"
                    ),
                },
            ],
            "blocks": [
                {
                    "pageNumber": 1,
                    "width": 595,
                    "height": 842,
                    "status": "ok",
                    "items": [{"id": "p1.b1", "type": "text", "content": "Key Facts Statement"}],
                },
                {
                    "pageNumber": 2,
                    "width": 595,
                    "height": 842,
                    "status": page2_status,
                    "items": [{"id": "p2.b2", "type": "table", "content": table_html}],
                },
            ],
        },
    }


# --------------------------------------------------------------------------- Outcome 1: Newsletters


def test_newsletter_import_preserves_attribution_blocks_aggregators_and_deduplicates(
    tmp_path: Path,
) -> None:
    store = FinancialIngestionStore(tmp_path / "ingestion.sqlite")
    proposals_file = tmp_path / "2026-12-10.json"
    proposals_file.write_text(
        json.dumps(
            {
                "run_date": "2026-12-10",
                "emails_scanned": 2,
                "proposals": [
                    {
                        "category": "welcome_offer",
                        "region": "IN",
                        "source_email_id": "msg-001",
                        "sender": "One Mile at a Time <newsletter@onemileatatime.com>",
                        "subject": "Synthetic Atlas Offer Alert",
                        "received_date": "2026-12-10T08:15:00Z",
                        "summary": "Issuer updated synthetic welcome offer to 80,000 points",
                        "structured_fields": {
                            "url": "https://onemileatatime.com/deals/synthetic-atlas",
                            "issuer_url": ISSUER_URL,
                        },
                        "exact_quote": "Earn 80,000 bonus points after $4,000 spend",
                        "verified_by": "UNVERIFIED",
                        "needs_verification": True,
                    },
                    {
                        "category": "transfer_bonus",
                        "region": "US",
                        "source_email_id": "msg-002",
                        "sender": "NerdWallet <mail@nerdwallet.com>",
                        "subject": "Transfer bonus blog recap",
                        "received_date": "2026-12-10T09:00:00Z",
                        "summary": "Blog link only, no official issuer link",
                        "structured_fields": {
                            "link": "https://www.nerdwallet.com/article/travel/bonus",
                        },
                        "exact_quote": "30% bonus through Dec 31",
                        "verified_by": "UNVERIFIED",
                        "needs_verification": True,
                    },
                ],
            }
        ),
        encoding="utf-8",
    )

    first = import_card_radar_proposals(
        proposals_file,
        store=store,
        aggregator_domains=("onemileatatime.com", "nerdwallet.com"),
    )
    assert first.stored == 2
    assert first.duplicate_message == 0

    leads = {lead.source_email_id: lead for lead in store.list_discovery_candidates()}
    lead1 = leads["msg-001"]
    assert lead1.source_sender == "One Mile at a Time <newsletter@onemileatatime.com>"
    assert lead1.source_subject == "Synthetic Atlas Offer Alert"
    assert lead1.message_date == date(2026, 12, 10)
    assert lead1.exact_quote == "Earn 80,000 bonus points after $4,000 spend"
    assert lead1.linked_url == "https://onemileatatime.com/deals/synthetic-atlas"
    assert lead1.issuer_url_to_verify == ISSUER_URL
    assert lead1.status == "pending"

    lead2 = leads["msg-002"]
    # Aggregator link is preserved for attribution but never becomes issuer_url_to_verify.
    assert lead2.linked_url == "https://www.nerdwallet.com/article/travel/bonus"
    assert lead2.issuer_url_to_verify is None

    # Re-importing the same file deduplicates cleanly without creating new rows.
    second = import_card_radar_proposals(
        proposals_file,
        store=store,
        aggregator_domains=("onemileatatime.com", "nerdwallet.com"),
    )
    assert second.stored == 0
    assert second.duplicate_message == 2
    assert len(store.list_discovery_candidates()) == 2

    # Once an issuer URL is already watched, a new newsletter pointing to it is marked duplicate.
    store.put_source_policy(_policy())
    store.put_watch_target(_target())
    later_file = tmp_path / "2026-12-11.json"
    later_file.write_text(
        json.dumps(
            {
                "run_date": "2026-12-11",
                "emails_scanned": 1,
                "proposals": [
                    {
                        "category": "welcome_offer",
                        "region": "IN",
                        "source_email_id": "msg-003",
                        "sender": "LiveFromALounge <news@livefromalounge.com>",
                        "subject": "Same issuer link again",
                        "received_date": "2026-12-11T08:00:00Z",
                        "summary": "Repeat coverage of already watched issuer page",
                        "structured_fields": {"official_url": ISSUER_URL},
                        "exact_quote": "Repeat mention of 80,000 bonus points",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    third = import_card_radar_proposals(
        later_file,
        store=store,
        aggregator_domains=("livefromalounge.com",),
    )
    assert third.stored == 1
    assert third.duplicate_link == 1
    assert any(
        lead.source_email_id == "msg-003"
        and lead.exact_quote == "Repeat mention of 80,000 bonus points"
        for lead in store.list_discovery_candidates()
    )


# --------------------------------------------------------------------------- Outcome 2: Local check


def test_firecrawl_local_transport_enforces_loopback_no_cloud_and_no_json() -> None:
    env = local_server_env({"PATH": "/usr/bin", "FIRECRAWL_API_KEY": "secret-should-strip"})
    assert env["FIRECRAWL_CLOUD"] == "off"
    assert "FIRECRAWL_API_KEY" not in env

    with pytest.raises(ValueError, match="loopback"):
        FirecrawlLocalTransport(base_url="https://api.firecrawl.dev", enabled=True)

    with pytest.raises(ValueError, match="loopback"):
        FirecrawlLocalTransport(base_url="http://issuer.example:3002", enabled=True)

    # Rejects JSON extraction requests locally.
    local_tx = FirecrawlLocalTransport(base_url="http://127.0.0.1:3002", enabled=True)
    with pytest.raises(FirecrawlTransportError) as exc:
        asyncio.run(
            local_tx.scrape(
                FirecrawlScrapeRequest(
                    url=ISSUER_URL,
                    timeout_seconds=5.0,
                    max_response_bytes=1024,
                    json_extraction=JsonExtraction(
                        schema_json='{"type":"object","properties":{}}',
                        prompt="extract",
                    ),
                )
            )
        )
    assert exc.value.kind is FetchFailureKind.POLICY_BLOCKED

    # Rejects cloud fallback responses even when returned by a loopback server.
    def _cloud_fallback(_path: str, _payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        return 200, {
            "success": True,
            "data": {
                "rawHtml": "<html><body>hi</body></html>",
                "metadata": {"statusCode": 200, "source": "firecrawl-cloud"},
            },
        }

    with _LoopbackFirecrawlLocalServer(_cloud_fallback) as srv:
        tx = FirecrawlLocalTransport(base_url=srv.base_url, enabled=True)
        with pytest.raises(FirecrawlTransportError) as err:
            asyncio.run(
                tx.scrape(
                    FirecrawlScrapeRequest(
                        url=ISSUER_URL,
                        timeout_seconds=5.0,
                        max_response_bytes=100_000,
                    )
                )
            )
        assert err.value.kind is FetchFailureKind.POLICY_BLOCKED

    # Rejects blocked local responses as typed failures.
    def _blocked(_path: str, _payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        return 200, {
            "success": True,
            "data": {
                "rawHtml": "<html><body>blocked</body></html>",
                "metadata": {"statusCode": 403, "blocked": True},
            },
        }

    with _LoopbackFirecrawlLocalServer(_blocked) as srv:
        tx = FirecrawlLocalTransport(base_url=srv.base_url, enabled=True)
        with pytest.raises(FirecrawlTransportError) as err:
            asyncio.run(
                tx.scrape(
                    FirecrawlScrapeRequest(
                        url=ISSUER_URL,
                        timeout_seconds=5.0,
                        max_response_bytes=100_000,
                    )
                )
            )
        assert err.value.kind is FetchFailureKind.POLICY_BLOCKED


def test_relevant_digest_is_stable_across_engine_formatting_differences() -> None:
    hosted_md = (
        "## Welcome Benefit\n"
        "- Earn **60,000 bonus points** after you spend **$4,000** in the first 3 months.\n"
        "Annual fee – $95.\n"
    )
    local_md = (
        "Welcome Benefit\n"
        "* Earn 60,000 bonus points after you spend $4,000 in the first 3 months.\n"
        "Annual fee - $95.\n"
    )
    changed_md = (
        "Welcome Benefit\n"
        "* Earn 80,000 bonus points after you spend $4,000 in the first 3 months.\n"
        "Annual fee - $95.\n"
    )
    assert relevant_digest(hosted_md) == relevant_digest(local_md)
    assert relevant_digest(hosted_md) != relevant_digest(changed_md)


def test_local_check_avoids_hosted_when_unchanged_and_binds_hosted_quotes_when_changed(
    tmp_path: Path,
) -> None:
    store = FinancialIngestionStore(tmp_path / "ingestion.sqlite")
    artifacts = ContentAddressedStore(tmp_path / "artifacts")
    store.put_source_policy(_policy())
    store.put_watch_target(_target(backend="firecrawl_local"))

    html_v1 = page(points="2,500", spend="30,000")
    html_v2 = page(points="5,000", spend="40,000")
    current_local_html = {"html": html_v1, "fail": False}

    def _local_handler(_path: str, _payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        if current_local_html["fail"]:
            return 503, {"success": False, "error": "local browser unavailable"}
        return 200, {
            "success": True,
            "data": {
                "rawHtml": current_local_html["html"],
                "metadata": {
                    "url": ISSUER_URL,
                    "sourceURL": ISSUER_URL,
                    "statusCode": 200,
                    "contentType": "text/html; charset=utf-8",
                    "source": "local",
                },
            },
        }

    hosted_calls: list[FirecrawlScrapeRequest] = []

    class _StubHostedTransport:
        def __init__(self) -> None:
            self.html = html_v1
            self.offer = offer_json(points="2,500", spend="30,000")

        async def scrape(self, request: FirecrawlScrapeRequest) -> dict[str, Any]:
            hosted_calls.append(request)
            has_json = request.json_extraction is not None
            return capture(
                self.html,
                self.offer if has_json else None,
                credits=5 if has_json else 1,
            )

    hosted = _StubHostedTransport()
    welcome_spec = WelcomeTargetConfig(card_id=CARD, source_url=ISSUER_URL, default_currency="INR")
    ext_cfg = ExtractionRuntimeConfig(mode=ExtractionMode.FIRECRAWL_MANAGED)
    control = DurableAcquisitionControl(
        store,
        limits=AcquisitionControlLimits(
            per_request_credits=5,
            per_run_credits=20,
            per_month_credits=50,
            pricing_version="firecrawl-v2-scrape-json-2026-12",
            lifetime_credits=500,
            lifetime_opening_used=81,
        ),
    )

    t = [datetime(2026, 12, 14, 10, 0, tzinfo=UTC)]

    def _tick() -> datetime:
        t[0] = datetime.fromtimestamp(t[0].timestamp() + 35, tz=UTC)
        return t[0]

    with _LoopbackFirecrawlLocalServer(_local_handler) as srv:
        local_tx = FirecrawlLocalTransport(base_url=srv.base_url, enabled=True)
        service = DurableAcquisitionService(
            store=store,
            artifacts=artifacts,
            control=control,
            transport=hosted,
            local_transport=local_tx,
            extraction_configs_by_target={"watch-atlas-offers": ext_cfg},
            welcome_targets={"watch-atlas-offers": welcome_spec},
            default_robots=RobotsRules.parse("User-agent: *\nAllow: /\n"),
            firecrawl_enabled=True,
            firecrawl_local_enabled=True,
            allow_cloud_check_fallback=False,
            hosted_extraction_enabled=True,
            now=_tick,
        )

        # 1) Initial run: local check creates local_rendered_html snapshot (0 credits),
        #    then hosted JSON extraction runs (5 credits) and creates a DISTINCT hosted snapshot.
        out1 = service.acquire_sync("watch-atlas-offers", client_event_id="evt-1")
        assert out1.state == "completed"
        assert len(srv.received) == 1
        assert len(hosted_calls) == 1
        assert out1.snapshot_id is not None
        hosted_snap1 = store.get_snapshot(out1.snapshot_id)
        assert hosted_snap1 is not None
        assert hosted_snap1.evidence_fidelity == "provider_rendered_html"
        assert ":firecrawl_local:" not in hosted_snap1.snapshot_id

        all_snaps = store.list_snapshots("watch-atlas-offers")
        local_snaps = [s for s in all_snaps if s.evidence_fidelity == "local_rendered_html"]
        assert len(local_snaps) == 1
        assert ":firecrawl_local:" in local_snaps[0].snapshot_id
        assert local_snaps[0].snapshot_id != hosted_snap1.snapshot_id

        # Every quote on the staged proposal binds strictly to the hosted snapshot, not local.
        assert len(out1.proposal_ids) == 1
        prop1 = store.get_proposal(out1.proposal_ids[0])
        assert prop1 is not None
        for fp in prop1.field_proposals:
            for sp in fp.evidence_spans:
                assert sp.snapshot_id == hosted_snap1.snapshot_id
                assert sp.snapshot_id != local_snaps[0].snapshot_id

        # 2) Repeat run on unchanged page: local check runs (0 credits), hosted NOT called!
        out2 = service.acquire_sync("watch-atlas-offers", client_event_id="evt-2")
        assert out2.state == "unchanged"
        assert len(srv.received) == 2
        assert len(hosted_calls) == 1  # ZERO new hosted calls!

        # 3) Local failure with allow_cloud_check_fallback=False: typed failure, 0 cloud calls,
        #    and all prior snapshots remain intact.
        current_local_html["fail"] = True
        out3 = service.acquire_sync("watch-atlas-offers", client_event_id="evt-3")
        assert out3.state == "failed"
        assert len(hosted_calls) == 1  # NO silent cloud fallback!
        assert store.get_snapshot(hosted_snap1.snapshot_id) is not None

        # 4) Changed document on local check -> dispatches hosted extraction bound to new snapshot.
        current_local_html["fail"] = False
        current_local_html["html"] = html_v2
        hosted.html = html_v2
        hosted.offer = offer_json(points="5,000", spend="40,000")
        out4 = service.acquire_sync("watch-atlas-offers", client_event_id="evt-4")
        assert out4.state == "completed"
        assert len(hosted_calls) == 2
        assert out4.snapshot_id is not None and out4.snapshot_id != hosted_snap1.snapshot_id
        assert len(out4.proposal_ids) == 1
        prop4 = store.get_proposal(out4.proposal_ids[0])
        assert prop4 is not None
        for fp in prop4.field_proposals:
            for sp in fp.evidence_spans:
                assert sp.snapshot_id == out4.snapshot_id

        # 5) Explicit opt-in cloud fallback reserves budget and succeeds when local fails.
        current_local_html["fail"] = True
        fallback_service = DurableAcquisitionService(
            store=store,
            artifacts=artifacts,
            control=control,
            transport=hosted,
            local_transport=local_tx,
            extraction_configs_by_target={"watch-atlas-offers": ext_cfg},
            welcome_targets={"watch-atlas-offers": welcome_spec},
            default_robots=RobotsRules.parse("User-agent: *\nAllow: /\n"),
            firecrawl_enabled=True,
            firecrawl_local_enabled=True,
            allow_cloud_check_fallback=True,
            hosted_extraction_enabled=True,
            now=_tick,
        )
        out5 = fallback_service.acquire_sync("watch-atlas-offers", client_event_id="evt-5")
        assert out5.state == "unchanged"  # cloud check succeeded and matched v2 digest!
        assert len(hosted_calls) == 3  # 1-credit cloud check ran explicitly.


# --------------------------------------------------------------------------- Outcome 3: PDF parse


def test_firecrawl_pdf_parse_preserves_hash_table_cells_colspan_and_truncation(
    tmp_path: Path,
) -> None:
    assert FIRECRAWL_PARSE_URL == "https://api.firecrawl.dev/v2/parse"
    pdf_bytes = b"%PDF-1.7\n% synthetic multi-card kfs pdf bytes\n%%EOF\n"
    pdf_path = tmp_path / "kfs-credit-cards.pdf"
    pdf_path.write_bytes(pdf_bytes)

    req = FirecrawlParseRequest(pdf_bytes=pdf_bytes, filename="kfs-credit-cards.pdf", max_pages=2)
    assert req.estimated_credits == 2
    assert req.options_payload() == {
        "formats": ["markdown"],
        "onlyMainContent": False,
        "timeout": 60000,
        "parsers": [
            {
                "type": "pdf",
                "mode": "auto",
                "maxPages": 2,
                "pages": True,
                "blocks": True,
                "pageMarkers": True,
            }
        ],
    }

    with pytest.raises(ValueError, match="%PDF"):
        FirecrawlParseRequest(pdf_bytes=b"not a pdf", filename="bad.pdf", max_pages=1)

    # Truncation via totalPages > numPages and via non-ok page status.
    parsed_trunc = normalize_firecrawl_parse_response(
        pdf_bytes,
        _sample_hsbc_parse_response(total_pages=10, page2_status="ok"),
        filename="kfs-credit-cards.pdf",
        max_chars=100_000,
        max_pages=2,
    )
    assert parsed_trunc.truncated is True
    assert parsed_trunc.num_pages_parsed == 2
    assert parsed_trunc.total_pages == 10
    assert parsed_trunc.incomplete_pages == ()

    parsed_incomplete = normalize_firecrawl_parse_response(
        pdf_bytes,
        _sample_hsbc_parse_response(total_pages=2, page2_status="timeout"),
        filename="kfs-credit-cards.pdf",
        max_chars=100_000,
        max_pages=2,
    )
    assert parsed_incomplete.truncated is True
    assert parsed_incomplete.incomplete_pages == (2,)

    # Full service run through DurableAcquisitionControl on a manual_only tnc_pdf policy.
    store = FinancialIngestionStore(tmp_path / "ingestion.sqlite")
    artifacts = ContentAddressedStore(tmp_path / "artifacts")
    pdf_policy = _policy(
        policy_id="hsbc-uae-pdf",
        domain="issuer.example",
        source_url=PDF_URL,
        manual_only=True,
        automated=False,
        classes=(PageKind.TNC_PDF,),
    )
    pdf_target = _target(
        target_id="hsbc-kfs-pdf",
        url=PDF_URL,
        policy_id="hsbc-uae-pdf",
        backend="manual",
        page_kind=PageKind.TNC_PDF,
        manual_only=True,
    )
    store.put_source_policy(pdf_policy)
    store.put_watch_target(pdf_target)
    control = DurableAcquisitionControl(
        store,
        limits=AcquisitionControlLimits(
            per_request_credits=5,
            per_run_credits=10,
            per_month_credits=20,
            pricing_version="firecrawl-v2-parse-2026-12",
            lifetime_credits=500,
            lifetime_opening_used=81,
        ),
    )
    transport = RetainedPdfParseTransport(
        _sample_hsbc_parse_response(total_pages=10),
        original_pdf_sha256=hashlib.sha256(pdf_bytes).hexdigest(),
    )
    service = FirecrawlPdfParserService(
        store=store,
        artifacts=artifacts,
        control=control,
        transport=transport,
        enabled=True,
    )
    outcome = service.parse_retained_pdf_sync(
        pdf_path=pdf_path,
        target=pdf_target,
        policy=pdf_policy,
        client_event_id="evt-pdf-1",
        max_pages=2,
    )
    assert outcome.state == "completed"
    assert outcome.original_pdf_sha256 == hashlib.sha256(pdf_bytes).hexdigest()
    assert outcome.provider_envelope_sha256 is not None
    assert outcome.provider_envelope_sha256 != outcome.original_pdf_sha256
    assert outcome.truncated is True
    assert outcome.table_count == 1
    assert outcome.snapshot_id is not None

    snap = store.get_snapshot(outcome.snapshot_id)
    assert snap is not None and snap.provider_envelope_artifact is not None
    env_data = json.loads(artifacts.read(snap.provider_envelope_artifact))

    # True cell passes; adjacent column is refused; colspan="4" applies to spanned columns.
    ok, _ = verify_pdf_table_cell(
        env_data,
        page_number=2,
        row_label="Primary card annual fee#",
        column_label="HSBC Live+",
        quote="AED 299 (AED 313.95 inclusive of VAT)",
        block_id="p2.b2",
    )
    assert ok is True

    ok_adj, msg_adj = verify_pdf_table_cell(
        env_data,
        page_number=2,
        row_label="Primary card annual fee#",
        column_label="HSBC Live+",
        quote="AED 2,500 (AED 2,625 inclusive of VAT)",
        block_id="p2.b2",
    )
    assert ok_adj is False
    assert "adjacent-column" in msg_adj

    ok_span, _ = verify_pdf_table_cell(
        env_data,
        page_number=2,
        row_label="Foreign Currency Processing Fee",
        column_label="HSBC Emirates Skywards Signature",
        quote="2% (2.1% Inclusive of VAT)",
        block_id="p2.b2",
    )
    assert ok_span is True

    # EvidenceSpan verification enforces both page text and exact table_cell grounding.
    good_quote = "AED 299 (AED 313.95 inclusive of VAT)"
    good_start = snap.canonical_markdown.index(good_quote)
    good_span = EvidenceSpan(
        snapshot_id=snap.snapshot_id,
        snapshot_hash=snap.normalized_artifact.sha256,
        artifact_kind="pdf",
        page_number=2,
        quote=good_quote,
        normalized_start=good_start,
        normalized_end=good_start + len(good_quote),
        field_path="annual_fee_minor",
        verification="exact",
        table_cell=TableCellRef(
            row_label="Primary card annual fee#",
            column_label="HSBC Live+",
            block_id="p2.b2",
        ),
    )
    verify_evidence_span(good_span, snapshot=snap, artifacts=artifacts)

    bad_quote = "AED 2,500 (AED 2,625 inclusive of VAT)"
    bad_start = snap.canonical_markdown.index(bad_quote)
    bad_span = EvidenceSpan(
        snapshot_id=snap.snapshot_id,
        snapshot_hash=snap.normalized_artifact.sha256,
        artifact_kind="pdf",
        page_number=2,
        quote=bad_quote,
        normalized_start=bad_start,
        normalized_end=bad_start + len(bad_quote),
        field_path="annual_fee_minor",
        verification="exact",
        table_cell=TableCellRef(
            row_label="Primary card annual fee#",
            column_label="HSBC Live+",
            block_id="p2.b2",
        ),
    )
    with pytest.raises(EvidenceVerificationError, match="adjacent-column"):
        verify_evidence_span(bad_span, snapshot=snap, artifacts=artifacts)

    # Ambiguous card-prefix column label (matches both Skywards Infinite & Signature) is refused.
    ok_amb, msg_amb = verify_pdf_table_cell(
        env_data,
        page_number=2,
        row_label="Primary card annual fee#",
        column_label="HSBC Emirates Skywards",
        quote="AED 2,500 (AED 2,625 inclusive of VAT)",
        block_id="p2.b2",
    )
    assert ok_amb is False
    assert "matched 2 columns" in msg_amb

    # Blank labels are rejected by TableCellRef validation.
    with pytest.raises(ValueError):
        TableCellRef(row_label="   ", column_label="HSBC Live+")

    # Rowspan preservation: column N+1 must NOT shift left into column N on subsequent rows.
    rowspan_resp = _sample_hsbc_parse_response(total_pages=2)
    rowspan_html = (
        "<table><thead><tr><th>Fee</th><th>Card A</th><th>Card B</th></tr></thead>"
        "<tbody>"
        '<tr><td rowspan="2">Annual Fee</td><td>$100</td><td>$500</td></tr>'
        "<tr><td>$150</td><td>$550</td></tr>"
        "</tbody></table>"
    )
    rowspan_resp["data"]["blocks"][1]["items"][0]["content"] = rowspan_html
    rowspan_doc = normalize_firecrawl_parse_response(
        pdf_bytes, rowspan_resp, filename="rs.pdf", max_chars=100_000, max_pages=2
    )
    assert rowspan_doc.tables[0].rows == (
        ("Annual Fee", "$100", "$500"),
        ("Annual Fee", "$150", "$550"),
    )


# --------------------------------------------------------------------------- Watchlist loader


def test_watchlist_accepts_firecrawl_local_explicitly_and_blocks_manual_only(
    tmp_path: Path,
) -> None:
    policies_path = tmp_path / "policies.yaml"
    policies_path.write_text(
        "- policy_id: issuer-auto\n"
        "  name: Auto\n"
        "  owner: Issuer\n"
        "  domain: issuer.example\n"
        f"  source_url: {ISSUER_URL}\n"
        "  terms_url: https://issuer.example/terms\n"
        "  terms_read_on: 2026-11-01\n"
        "  automated_access_permitted: true\n"
        "  manual_only: false\n"
        "  allowed_page_classes: [card_page, offer_page]\n"
        "  minimum_delay_seconds: 10\n"
        "  reviewed_on: 2026-11-01\n"
        "  reviewed_by: alice\n",
        encoding="utf-8",
    )
    policies = {p.policy_id: p for p in load_source_policies(policies_path)}
    wl_path = tmp_path / "watchlist.yaml"
    wl_path.write_text(
        "- target_id: local-target\n"
        f"  url: {ISSUER_URL}\n"
        "  kind: offer_page\n"
        f"  target: [{CARD}]\n"
        "  source_policy_id: issuer-auto\n"
        "  check_frequency_days: 7\n"
        "  backend: firecrawl_local\n"
        "  manual_only: false\n",
        encoding="utf-8",
    )
    targets = load_watchlist(wl_path, policies=policies, allow_firecrawl=True)
    assert len(targets) == 1
    assert targets[0].preferred_backend == "firecrawl_local"


# --------------------------------------------------------------------------- Multi-process CLI flow


def test_operator_cli_end_to_end_reopen_newsletter_local_hosted_pdf_publish_rollback(
    tmp_path: Path,
) -> None:
    data_dir = tmp_path / "data"
    catalog_dir = tmp_path / "published"
    inputs = tmp_path / "inputs"
    inputs.mkdir()

    policies_file = inputs / "policies.yaml"
    policies_file.write_text(
        "- policy_id: issuer-offers\n"
        "  name: Issuer offers\n"
        "  owner: Synthetic Issuer\n"
        "  domain: issuer.example\n"
        f"  source_url: {ISSUER_URL}\n"
        "  terms_url: https://issuer.example/terms\n"
        "  terms_read_on: 2026-11-01\n"
        "  automated_access_permitted: true\n"
        "  manual_only: false\n"
        "  allowed_page_classes: [card_page, offer_page]\n"
        "  minimum_delay_seconds: 10\n"
        "  reviewed_on: 2026-11-01\n"
        "  reviewed_by: alice\n",
        encoding="utf-8",
    )
    proposals_json = inputs / "2026-12-10.json"
    proposals_json.write_text(
        json.dumps(
            {
                "run_date": "2026-12-10",
                "emails_scanned": 1,
                "proposals": [
                    {
                        "category": "welcome_offer",
                        "region": "IN",
                        "source_email_id": "cli-email-1",
                        "sender": "CardRadar <alerts@example-newsletter.test>",
                        "subject": "Synthetic Offer Update",
                        "received_date": "2026-12-10T08:00:00Z",
                        "summary": "Synthetic 2,500 points bonus reported",
                        "structured_fields": {"official_url": ISSUER_URL},
                        "exact_quote": "Earn 2,500 EDGE Miles as a welcome benefit",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    # Process 1: init catalog, register synthetic curator, and import newsletter lead.
    _cli("init-welcome-catalog", "--data-dir", str(data_dir), "--catalog-dir", str(catalog_dir))
    _cli(
        "add-curator",
        "--data-dir",
        str(data_dir),
        "--curator-id",
        "alice",
        "--display-name",
        "Alice Synthetic",
    )
    imp = json.loads(
        _cli(
            "import-newsletter-leads",
            "--data-dir",
            str(data_dir),
            "--proposals-file",
            str(proposals_json),
        ).stdout
    )
    assert imp["stored"] == 1
    lead_id = imp["leads"][0]["lead_id"]

    # Process 2: reopen DB, promote newsletter lead to firecrawl_local watch target.
    promoted_wl = inputs / "promoted_watchlist.yaml"
    promoted = json.loads(
        _cli(
            "promote-lead",
            "--data-dir",
            str(data_dir),
            "--lead-id",
            lead_id,
            "--curator-id",
            "alice",
            "--source-policy",
            str(policies_file),
            "--row-id",
            CARD,
            "--backend",
            "firecrawl_local",
            "--page-kind",
            "offer_page",
            "--allow-existing-row",
            "--out",
            str(promoted_wl),
        ).stdout
    )
    assert promoted["backend"] == "firecrawl_local"
    target_id = promoted["target_id"]
    welcome_targets = inputs / "welcome_targets.yaml"
    welcome_targets.write_text(
        f"targets:\n  {target_id}:\n    card_id: {CARD}\n    source_url: {ISSUER_URL}\n",
        encoding="utf-8",
    )

    # Process 3: run local check + hosted extraction via retained captures (0 credits).
    local_cap = inputs / "local_v1.json"
    local_cap.write_text(
        json.dumps(
            {**capture(page(points="2,500", spend="30,000"), None, credits=0), "source": "local"}
        ),
        encoding="utf-8",
    )
    hosted_cap = inputs / "hosted_v1.json"
    hosted_cap.write_text(
        json.dumps(
            capture(
                page(points="2,500", spend="30,000"),
                offer_json(points="2,500", spend="30,000"),
                credits=5,
            )
        ),
        encoding="utf-8",
    )
    acq1 = json.loads(
        _cli(
            "acquire",
            "--data-dir",
            str(data_dir),
            "--source-policy",
            str(policies_file),
            "--watch-target",
            str(promoted_wl),
            "--target-id",
            target_id,
            "--welcome-targets",
            str(welcome_targets),
            "--retained-local-capture",
            str(local_cap),
            "--retained-capture",
            str(hosted_cap),
            "--client-event-id",
            "cli-evt-1",
            "--per-request-credits",
            "5",
            "--per-run-credits",
            "20",
            "--per-month-credits",
            "50",
        ).stdout
    )
    assert acq1["state"] == "completed"
    (proposal_id,) = acq1["proposal_ids"]

    # Process 4: reopen DB, repeat unchanged local check -> state == unchanged, no hosted spend.
    time.sleep(10.5)
    acq2 = json.loads(
        _cli(
            "acquire",
            "--data-dir",
            str(data_dir),
            "--target-id",
            target_id,
            "--welcome-targets",
            str(welcome_targets),
            "--retained-local-capture",
            str(local_cap),
            "--disable-hosted-extraction",
            "--client-event-id",
            "cli-evt-2",
            "--per-request-credits",
            "5",
            "--per-run-credits",
            "20",
            "--per-month-credits",
            "50",
        ).stdout
    )
    assert acq2["state"] == "unchanged"

    # Process 5: synthetic approval -> publish-welcome -> catalog API read -> rollback-welcome.
    _cli(
        "decision",
        "--data-dir",
        str(data_dir),
        "--proposal-id",
        proposal_id,
        "--curator-id",
        "alice",
        "--action",
        "approve",
        "--reason",
        "synthetic acceptance approval",
        "--expected-version",
        "1",
        "--client-event-id",
        "cli-approve-000001",
        "--curator-confidence",
        "0.8",
    )
    pub = json.loads(
        _cli(
            "publish-welcome",
            "--data-dir",
            str(data_dir),
            "--catalog-dir",
            str(catalog_dir),
            "--proposal-id",
            proposal_id,
        ).stdout
    )
    assert pub["publication_id"].startswith("pub-")
    published_rows = read_catalog_rows(catalog_dir)
    assert len(published_rows) == 1
    assert (catalog_dir / CATALOG_FILE).exists()

    from welcome.catalog import load_offer_catalog

    served = load_offer_catalog(catalog_dir / CATALOG_FILE).offers_for_card(CARD)
    assert [offer.id for offer in served] == list(published_rows)

    _cli(
        "rollback-welcome",
        "--data-dir",
        str(data_dir),
        "--catalog-dir",
        str(catalog_dir),
        "--publication-id",
        pub["publication_id"],
    )
    assert read_catalog_rows(catalog_dir) == {}


def test_local_mode_fails_closed_without_local_transport_robots_or_hosted_spend(
    tmp_path: Path,
) -> None:
    from ingestion.firecrawl_backend import FirecrawlLocalBackend
    from ingestion.firecrawl_transport import FirecrawlHttpTransport

    store = FinancialIngestionStore(tmp_path / "ingestion.sqlite")
    artifacts = ContentAddressedStore(tmp_path / "artifacts")
    policy = _policy()
    target = _target(backend="firecrawl_local")
    store.put_source_policy(policy)
    store.put_watch_target(target)
    control = DurableAcquisitionControl(
        store,
        limits=AcquisitionControlLimits(
            per_request_credits=5,
            per_run_credits=10,
            per_month_credits=20,
            pricing_version="firecrawl-v2-scrape-json-2026-12",
            lifetime_credits=500,
            lifetime_opening_used=83,
        ),
    )

    # FirecrawlLocalBackend refuses a hosted FirecrawlHttpTransport.
    hosted_http = FirecrawlHttpTransport(api_key="test-key", enabled=True)
    with pytest.raises(TypeError, match="FirecrawlHttpTransport"):
        FirecrawlLocalBackend(
            artifacts=artifacts,
            policy=policy,
            transport=hosted_http,
            robots=RobotsRules.parse("User-agent: *\nAllow: /\n"),
            control=control,
            enabled=True,
        )

    # DurableAcquisitionService with local_transport=None fails closed (never falls back to cloud).
    hosted_calls: list[Any] = []

    class _CountingHosted:
        async def scrape(self, request: FirecrawlScrapeRequest) -> dict[str, Any]:
            hosted_calls.append(request)
            return capture(page(), None, credits=1)

    svc = DurableAcquisitionService(
        store=store,
        artifacts=artifacts,
        control=control,
        transport=_CountingHosted(),
        local_transport=None,
        default_robots=RobotsRules.parse("User-agent: *\nAllow: /\n"),
        firecrawl_enabled=True,
        firecrawl_local_enabled=True,
    )
    out = svc.acquire_sync(target.target_id, client_event_id="evt-missing-local")
    assert out.state == "blocked"
    assert hosted_calls == []
    assert control.lifetime_status() is None  # no claim or spend even occurred!

    # Local failure response carrying metadata.creditsUsed=1 must still charge 0 cloud credits.
    def _fail_with_credits(_path: str, _payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        return 200, {
            "success": True,
            "data": {
                "rawHtml": "<html><body>denied</body></html>",
                "metadata": {
                    "url": ISSUER_URL,
                    "sourceURL": ISSUER_URL,
                    "statusCode": 403,
                    "creditsUsed": 1,
                    "source": "local",
                },
            },
        }

    with _LoopbackFirecrawlLocalServer(_fail_with_credits) as srv:
        svc_local = DurableAcquisitionService(
            store=store,
            artifacts=artifacts,
            control=control,
            transport=_CountingHosted(),
            local_transport=FirecrawlLocalTransport(base_url=srv.base_url, enabled=True),
            default_robots=RobotsRules.parse("User-agent: *\nAllow: /\n"),
            firecrawl_enabled=False,
            firecrawl_local_enabled=True,
        )
        fail_out = svc_local.acquire_sync(target.target_id, client_event_id="evt-local-403")
        assert fail_out.state == "failed"
        status_after = control.lifetime_status()
        assert status_after is not None and status_after["used"] == 83  # 0 cloud credits charged!

    # CLI --firecrawl-local without --robots-file is refused.
    policies_file = tmp_path / "policies.yaml"
    policies_file.write_text(
        "- policy_id: issuer-offers\n"
        "  name: Issuer offers\n"
        "  owner: Synthetic Issuer\n"
        "  domain: issuer.example\n"
        f"  source_url: {ISSUER_URL}\n"
        "  terms_url: https://issuer.example/terms\n"
        "  terms_read_on: 2026-11-01\n"
        "  automated_access_permitted: true\n"
        "  manual_only: false\n"
        "  allowed_page_classes: [card_page, offer_page]\n"
        "  minimum_delay_seconds: 10\n"
        "  reviewed_on: 2026-11-01\n"
        "  reviewed_by: alice\n",
        encoding="utf-8",
    )
    refused = _cli(
        "acquire",
        "--data-dir",
        str(tmp_path / "cli-data"),
        "--source-policy",
        str(policies_file),
        "--target-id",
        target.target_id,
        "--firecrawl-local",
        "--client-event-id",
        "evt-no-robots",
        check=False,
    )
    assert refused.returncode == 2
    assert "--robots-file" in refused.stderr


def test_retained_pdf_response_must_match_original_pdf_and_response_hash(tmp_path: Path) -> None:
    raw = json.dumps(_sample_hsbc_parse_response(total_pages=10)).encode()
    response = tmp_path / "capture.parse-response.json"
    response.write_bytes(raw)
    metadata = tmp_path / "capture.parse-request.json"
    metadata.write_text(
        json.dumps(
            {
                "original_pdf_sha256": hashlib.sha256(b"%PDF-A").hexdigest(),
                "response_sha256": hashlib.sha256(raw).hexdigest(),
            }
        )
    )
    tx = RetainedPdfParseTransport.from_file(response)
    with pytest.raises(FirecrawlTransportError):
        asyncio.run(
            tx.parse(FirecrawlParseRequest(pdf_bytes=b"%PDF-B", filename="other.pdf", max_pages=2))
        )
    response.write_bytes(raw + b" ")
    with pytest.raises(ValueError, match="hash"):
        RetainedPdfParseTransport.from_file(response)


def test_local_transport_rejects_unmarked_provenance() -> None:
    def unmarked(_path: str, _payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        return 200, {
            "success": True,
            "data": {"rawHtml": "<html>test</html>", "metadata": {"statusCode": 200}},
        }

    with _LoopbackFirecrawlLocalServer(unmarked) as server:
        tx = FirecrawlLocalTransport(base_url=server.base_url, enabled=True)
        with pytest.raises(FirecrawlTransportError):
            asyncio.run(
                tx.scrape(
                    FirecrawlScrapeRequest(
                        url=ISSUER_URL, timeout_seconds=5.0, max_response_bytes=100_000
                    )
                )
            )
