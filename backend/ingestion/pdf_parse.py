"""Selective Firecrawl ``/v2/parse`` PDF parsing with page/table grounding and truncation tracking.

Keeps the existing local PDF subprocess path (``ingestion.pdf_isolation`` — a killable
child process, not an OS sandbox) intact, and adds opt-in hosted parsing for difficult multi-card
issuer PDFs through Firecrawl's documented ``POST /v2/parse`` endpoint:

* Original PDF bytes and SHA-256 are retained in ``ContentAddressedStore`` separately from the
  parser output (``provider_envelope_artifact`` with schema ``tripwise.firecrawl-pdf-parse/v1``).
* Pricing follows Firecrawl's verified ``/v2/parse`` billing: 1 credit per parsed PDF page, with
  ``pages: true``, ``blocks: true``, and ``pageMarkers: true`` adding 0 extra credits. Worst-case
  credits (``max_pages`` * 1 credit/page) are reserved in ``DurableAcquisitionControl`` before
  live dispatch.
* Multi-card fee tables are parsed into explicit
  ``(page_number, block_id, row_label, column_label)`` cells without flattening adjacent columns,
  and truncation (``totalPages > numPages`` or non-ok page blocks) is recorded explicitly.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Literal, TypeGuard

from ingestion.acquisition_control import DurableAcquisitionControl
from ingestion.artifacts import ContentAddressedStore
from ingestion.canonical import _normalize_lines
from ingestion.contracts import (
    FetchAttempt,
    FetchFailure,
    FetchFailureKind,
    FetchRequest,
    FetchResult,
    PageKind,
    SnapshotBundle,
    SourcePolicyRecord,
    WatchTarget,
)
from ingestion.firecrawl_transport import (
    PDF_PARSE_CREDITS_PER_PAGE,
    FirecrawlParseHttpTransport,
    FirecrawlParseRequest,
    FirecrawlParseTransport,
    FirecrawlTransportError,
)
from ingestion.preflight import SourcePreflight
from ingestion.snapshots import SnapshotService
from ingestion.storage import FinancialIngestionStore

PDF_PARSE_ENVELOPE_SCHEMA = "tripwise.firecrawl-pdf-parse/v1"
_PIPE_SEP_RE = re.compile(r"^\s*\|?(?:\s*:?-{3,}:?\s*\|)+\s*:?-{3,}:?\s*\|?\s*$")


@dataclass(frozen=True)
class ParsedPdfTable:
    page_number: int
    block_id: str | None
    headers: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "page_number": self.page_number,
            "block_id": self.block_id,
            "headers": list(self.headers),
            "rows": [list(row) for row in self.rows],
        }


@dataclass(frozen=True)
class ParsedPdfPage:
    page_number: int
    markdown: str
    status: str = "ok"

    def to_dict(self) -> dict[str, Any]:
        return {
            "page_number": self.page_number,
            "markdown": self.markdown,
            "status": self.status,
        }


@dataclass(frozen=True)
class ParsedPdfDocument:
    filename: str
    original_pdf_sha256: str
    canonical_markdown: str
    num_pages_parsed: int
    total_pages: int | None
    truncated: bool
    incomplete_pages: tuple[int, ...]
    pages: tuple[ParsedPdfPage, ...]
    blocks: tuple[dict[str, Any], ...]
    tables: tuple[ParsedPdfTable, ...]
    credits_cost: int | None

    def envelope_payload(self, *, raw_sha256: str, normalized_sha256: str) -> dict[str, Any]:
        return {
            "schema": PDF_PARSE_ENVELOPE_SCHEMA,
            "engine": "firecrawl",
            "engine_version": "v2-parse-pdf",
            "evidence_fidelity": "provider_rendered_html",
            "filename": self.filename,
            "original_pdf_sha256": raw_sha256,
            "normalized_sha256": normalized_sha256,
            "num_pages_parsed": self.num_pages_parsed,
            "total_pages": self.total_pages,
            "truncated": self.truncated,
            "incomplete_pages": list(self.incomplete_pages),
            "pages": [p.to_dict() for p in self.pages],
            "blocks": list(self.blocks),
            "tables": [t.to_dict() for t in self.tables],
            "credits_cost": self.credits_cost,
        }


@dataclass(frozen=True)
class PdfParseRunOutcome:
    state: Literal["completed", "blocked", "failed", "needs_reconciliation"]
    target_id: str
    request_id: str
    snapshot_id: str | None
    original_pdf_sha256: str
    provider_envelope_sha256: str | None
    num_pages_parsed: int
    total_pages: int | None
    truncated: bool
    incomplete_pages: tuple[int, ...]
    table_count: int
    credits_reserved: int
    replayed: bool
    diagnostic: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "target_id": self.target_id,
            "request_id": self.request_id,
            "snapshot_id": self.snapshot_id,
            "original_pdf_sha256": self.original_pdf_sha256,
            "provider_envelope_sha256": self.provider_envelope_sha256,
            "num_pages_parsed": self.num_pages_parsed,
            "total_pages": self.total_pages,
            "truncated": self.truncated,
            "incomplete_pages": list(self.incomplete_pages),
            "table_count": self.table_count,
            "credits_reserved": self.credits_reserved,
            "replayed": self.replayed,
            "diagnostic": self.diagnostic,
        }


def _clean_cell(text: str) -> str:
    return " ".join(text.replace("<br>", " ").replace("<br/>", " ").split())


class _HtmlTableExtractor(HTMLParser):
    """Extract HTML ``<table>`` blocks preserving ``colspan`` and ``rowspan`` alignment."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tables: list[list[list[str]]] = []
        self._table: list[list[str]] | None = None
        self._row: list[str] | None = None
        self._cell_parts: list[str] | None = None
        self._colspan: int = 1
        self._rowspan: int = 1
        # Maps 0-based column index -> (remaining_rows, cell_text) from active rowspans.
        self._active_rowspans: dict[int, tuple[int, str]] = {}

    def _fill_active_rowspans(self) -> None:
        if self._row is None:
            return
        while len(self._row) in self._active_rowspans:
            col_idx = len(self._row)
            remaining, value = self._active_rowspans[col_idx]
            self._row.append(value)
            if remaining <= 1:
                del self._active_rowspans[col_idx]
            else:
                self._active_rowspans[col_idx] = (remaining - 1, value)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        low = tag.lower()
        if low == "table":
            self._table = []
            self._active_rowspans = {}
        elif low == "tr" and self._table is not None:
            self._row = []
            self._fill_active_rowspans()
        elif low in {"td", "th"} and self._row is not None:
            self._fill_active_rowspans()
            self._cell_parts = []
            self._colspan = 1
            self._rowspan = 1
            for k, v in attrs:
                if k.lower() == "colspan" and v is not None:
                    try:
                        self._colspan = max(1, min(int(v), 20))
                    except ValueError:
                        self._colspan = 1
                elif k.lower() == "rowspan" and v is not None:
                    try:
                        self._rowspan = max(1, min(int(v), 50))
                    except ValueError:
                        self._rowspan = 1
        elif low == "br" and self._cell_parts is not None:
            self._cell_parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        low = tag.lower()
        if low in {"td", "th"} and self._cell_parts is not None and self._row is not None:
            text = _clean_cell("".join(self._cell_parts))
            start_col = len(self._row)
            self._row.append(text)
            # Keep column alignment explicit for colspan; never silently shift later columns left.
            # On <td> data cells, an explicit HTML colspan="N" applies that cell's value across the
            # N spanned columns; on <th> headers, keep extra slots empty to avoid duplicate headers.
            span_fill = text if low == "td" else ""
            for _ in range(self._colspan - 1):
                self._row.append(span_fill)
            if self._rowspan > 1:
                for offset in range(self._colspan):
                    col_idx = start_col + offset
                    fill_val = text if (offset == 0 or low == "td") else ""
                    self._active_rowspans[col_idx] = (self._rowspan - 1, fill_val)
            self._cell_parts = None
            self._colspan = 1
            self._rowspan = 1
        elif low == "tr" and self._row is not None and self._table is not None:
            self._fill_active_rowspans()
            if any(cell for cell in self._row):
                self._table.append(self._row)
            self._row = None
        elif low == "table" and self._table is not None:
            if self._table:
                self.tables.append(self._table)
            self._table = None
            self._active_rowspans = {}

    def handle_data(self, data: str) -> None:
        if self._cell_parts is not None:
            self._cell_parts.append(data)


def _split_pipe_row(line: str) -> list[str]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return [_clean_cell(cell) for cell in stripped.split("|")]


def parse_tables_from_fragment(
    fragment: str, *, page_number: int, block_id: str | None = None
) -> tuple[ParsedPdfTable, ...]:
    """Extract structured Markdown pipe tables and HTML ``<table>`` blocks from text."""
    results: list[ParsedPdfTable] = []

    if "<table" in fragment.lower():
        parser = _HtmlTableExtractor()
        parser.feed(fragment)
        parser.close()
        for raw_rows in parser.tables:
            if len(raw_rows) < 2:
                continue
            header_idx = 0
            for idx, candidate in enumerate(raw_rows):
                non_empty = [c for c in candidate if c]
                if len(non_empty) >= 2:
                    header_idx = idx
                    break
            headers = tuple(raw_rows[header_idx])
            data_rows = tuple(tuple(r) for r in raw_rows[header_idx + 1 :])
            if headers and data_rows:
                results.append(
                    ParsedPdfTable(
                        page_number=page_number,
                        block_id=block_id,
                        headers=headers,
                        rows=data_rows,
                    )
                )

    lines = fragment.splitlines()
    idx = 0
    while idx < len(lines) - 1:
        if "|" in lines[idx] and _PIPE_SEP_RE.match(lines[idx + 1]):
            headers = tuple(_split_pipe_row(lines[idx]))
            idx += 2
            rows: list[tuple[str, ...]] = []
            while idx < len(lines) and "|" in lines[idx] and lines[idx].strip():
                if _PIPE_SEP_RE.match(lines[idx]):
                    idx += 1
                    continue
                rows.append(tuple(_split_pipe_row(lines[idx])))
                idx += 1
            if headers and rows:
                results.append(
                    ParsedPdfTable(
                        page_number=page_number,
                        block_id=block_id,
                        headers=headers,
                        rows=tuple(rows),
                    )
                )
            continue
        idx += 1
    return tuple(results)


def normalize_firecrawl_parse_response(
    raw_pdf_bytes: bytes,
    response: Mapping[str, Any],
    *,
    filename: str,
    max_chars: int,
    max_pages: int,
) -> ParsedPdfDocument:
    """Validate and structure a Firecrawl ``/v2/parse`` PDF response."""
    if response.get("success") is not True:
        raise ValueError("Firecrawl /v2/parse returned an unsuccessful response")
    data = response.get("data")
    if not isinstance(data, Mapping):
        raise ValueError("Firecrawl /v2/parse response omitted data")
    metadata = data.get("metadata")
    meta_map = metadata if isinstance(metadata, Mapping) else {}

    def _is_int(value: Any) -> TypeGuard[int]:
        return isinstance(value, int) and not isinstance(value, bool)

    raw_pages = data.get("pages")
    parsed_pages: list[ParsedPdfPage] = []
    incomplete_pages: set[int] = set()
    if isinstance(raw_pages, list) and raw_pages:
        for item in raw_pages:
            if not isinstance(item, Mapping):
                continue
            page_num = item.get("pageNumber") or item.get("page_number")
            if not _is_int(page_num) or page_num < 1:
                continue
            page_status = str(item.get("status") or "ok")
            md = item.get("markdown")
            if page_status != "ok" or not isinstance(md, str):
                incomplete_pages.add(page_num)
            if isinstance(md, str):
                parsed_pages.append(
                    ParsedPdfPage(
                        page_number=page_num,
                        markdown=_normalize_lines(md, max_chars=max_chars),
                        status=page_status,
                    )
                )
        parsed_pages.sort(key=lambda p: p.page_number)
        if not parsed_pages:
            raise ValueError("Firecrawl /v2/parse returned no readable pages")
    else:
        doc_md = data.get("markdown")
        if not isinstance(doc_md, str) or not doc_md.strip():
            raise ValueError("Firecrawl /v2/parse returned neither pages nor markdown")
        parsed_pages.append(
            ParsedPdfPage(
                page_number=1,
                markdown=_normalize_lines(doc_md, max_chars=max_chars),
                status="ok",
            )
        )

    raw_blocks = data.get("blocks")
    retained_blocks: list[dict[str, Any]] = []
    tables: list[ParsedPdfTable] = []
    table_pages_from_blocks: set[int] = set()

    if isinstance(raw_blocks, list):
        for page_entry in raw_blocks:
            if not isinstance(page_entry, Mapping):
                continue
            page_num = page_entry.get("pageNumber") or page_entry.get("page_number")
            if not _is_int(page_num) or page_num < 1:
                continue
            page_status = str(page_entry.get("status") or "ok")
            if page_status != "ok":
                incomplete_pages.add(page_num)
            items = page_entry.get("items")
            clean_items: list[dict[str, Any]] = []
            if isinstance(items, list):
                for item in items:
                    if not isinstance(item, Mapping):
                        continue
                    b_id = item.get("id") if isinstance(item.get("id"), str) else None
                    b_type = str(item.get("type") or "unknown")
                    b_content = item.get("content") if isinstance(item.get("content"), str) else ""
                    clean_items.append(
                        {
                            "id": b_id,
                            "type": b_type,
                            "label": item.get("label"),
                            "bbox": item.get("bbox"),
                            "markdownSpan": item.get("markdownSpan"),
                            "readingOrder": item.get("readingOrder"),
                            "source": item.get("source"),
                            "confidence": item.get("confidence"),
                        }
                    )
                    if b_type == "table" and b_content:
                        found = parse_tables_from_fragment(
                            b_content, page_number=page_num, block_id=b_id
                        )
                        if found:
                            tables.extend(found)
                            table_pages_from_blocks.add(page_num)
            retained_blocks.append(
                {
                    "page_number": page_num,
                    "width": page_entry.get("width"),
                    "height": page_entry.get("height"),
                    "status": page_status,
                    "items": clean_items,
                }
            )

    for page in parsed_pages:
        if page.status != "ok":
            incomplete_pages.add(page.page_number)
        if page.page_number not in table_pages_from_blocks:
            tables.extend(parse_tables_from_fragment(page.markdown, page_number=page.page_number))

    num_pages_meta = meta_map.get("numPages")
    total_pages_meta = meta_map.get("totalPages")
    num_pages_parsed = (
        num_pages_meta if _is_int(num_pages_meta) and num_pages_meta >= 0 else len(parsed_pages)
    )
    total_pages = total_pages_meta if _is_int(total_pages_meta) and total_pages_meta >= 1 else None
    truncated = bool(
        (total_pages is not None and total_pages > num_pages_parsed)
        or (total_pages is not None and total_pages > max_pages)
        or bool(incomplete_pages)
    )

    page_sections = [f"<!-- page {p.page_number} -->\n{p.markdown}" for p in parsed_pages]
    canonical = _normalize_lines("\n\n".join(page_sections), max_chars=max_chars)

    credits_val = meta_map.get("creditsUsed")
    credits_cost = (
        credits_val if isinstance(credits_val, int) and not isinstance(credits_val, bool) else None
    )

    return ParsedPdfDocument(
        filename=filename,
        original_pdf_sha256=hashlib.sha256(raw_pdf_bytes).hexdigest(),
        canonical_markdown=canonical,
        num_pages_parsed=num_pages_parsed,
        total_pages=total_pages,
        truncated=truncated,
        incomplete_pages=tuple(sorted(incomplete_pages)),
        pages=tuple(parsed_pages),
        blocks=tuple(retained_blocks),
        tables=tuple(tables),
        credits_cost=credits_cost,
    )


def _norm_match(text: str) -> str:
    return " ".join(text.casefold().split())


def verify_pdf_table_cell(
    envelope: Mapping[str, Any],
    *,
    page_number: int,
    row_label: str,
    column_label: str,
    quote: str,
    block_id: str | None = None,
) -> tuple[bool, str]:
    """Verify that ``quote`` sits in the ``(row_label, column_label)`` cell on ``page_number``.

    Refuses adjacent-column flattening: a quote that appears in another column of the same row
    does NOT satisfy this check.
    """
    tables = envelope.get("tables")
    if not isinstance(tables, list) or not tables:
        return False, "parsed PDF envelope contains no structured tables"

    want_row = _norm_match(row_label)
    want_col = _norm_match(column_label)
    want_quote = _norm_match(quote)
    if not want_row or not want_col or not want_quote:
        return False, "table row_label, column_label, and quote must be non-blank"
    saw_page_table = False
    saw_column = False
    saw_row = False
    ambiguous_reason: str | None = None

    for table in tables:
        if not isinstance(table, Mapping):
            continue
        if table.get("page_number") != page_number:
            continue
        if block_id is not None and table.get("block_id") != block_id:
            continue
        saw_page_table = True
        headers = table.get("headers")
        rows = table.get("rows")
        if not isinstance(headers, list) or not isinstance(rows, list):
            continue
        norm_headers = [
            (idx, _norm_match(h)) for idx, h in enumerate(headers) if isinstance(h, str)
        ]
        exact_cols = [idx for idx, nh in norm_headers if nh == want_col]
        if exact_cols:
            col_indices = exact_cols
        else:
            col_indices = [idx for idx, nh in norm_headers if want_col in nh]
        if not col_indices:
            continue
        if len(col_indices) != 1:
            ambiguous_reason = (
                f"column label {column_label!r} matched {len(col_indices)} columns on page "
                f"{page_number}; specify an unambiguous card column header"
            )
            continue
        saw_column = True
        col_idx = col_indices[0]

        norm_rows = [
            (row, _norm_match(row[0] if isinstance(row[0], str) else ""))
            for row in rows
            if isinstance(row, list) and row
        ]
        exact_rows = [row for row, nr in norm_rows if nr == want_row]
        matched_rows = (
            exact_rows if exact_rows else [row for row, nr in norm_rows if want_row in nr]
        )
        if not matched_rows:
            continue
        if len(matched_rows) != 1:
            ambiguous_reason = (
                f"row label {row_label!r} matched {len(matched_rows)} rows on page "
                f"{page_number}; specify an unambiguous row label"
            )
            continue
        saw_row = True
        row = matched_rows[0]
        if col_idx < len(row):
            cell = row[col_idx] if isinstance(row[col_idx], str) else ""
            if want_quote in _norm_match(cell):
                return True, "ok"
    if ambiguous_reason is not None and not saw_row:
        return False, ambiguous_reason
    if not saw_page_table:
        return False, f"no parsed table found on page {page_number}"
    if not saw_column:
        return False, f"table column {column_label!r} not found on page {page_number}"
    if not saw_row:
        return False, f"table row {row_label!r} not found on page {page_number}"
    return (
        False,
        f"quote is not in cell ({row_label!r}, {column_label!r}) on page {page_number}; "
        "adjacent-column flattening refused",
    )


class RetainedPdfParseTransport:
    """Offline transport serving a retained Firecrawl ``/v2/parse`` JSON response."""

    def __init__(self, payload: Mapping[str, Any], *, original_pdf_sha256: str) -> None:
        self._payload = dict(payload)
        self._original_pdf_sha256 = original_pdf_sha256
        self.calls: list[FirecrawlParseRequest] = []

    @classmethod
    def from_file(cls, path: Path) -> RetainedPdfParseTransport:
        suffix = ".parse-response.json"
        if not path.name.endswith(suffix):
            raise ValueError("retained parse response must have a matching .parse-request.json")
        response_bytes = path.read_bytes()
        metadata_path = path.with_name(path.name.removesuffix(suffix) + ".parse-request.json")
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        if not isinstance(metadata, dict):
            raise ValueError("retained parse metadata must be a JSON object")
        response_hash = hashlib.sha256(response_bytes).hexdigest()
        if metadata.get("response_sha256") != response_hash:
            raise ValueError("retained parse response hash does not match request metadata")
        pdf_hash = metadata.get("original_pdf_sha256")
        if not isinstance(pdf_hash, str) or re.fullmatch(r"[0-9a-f]{64}", pdf_hash) is None:
            raise ValueError("retained parse metadata lacks an original PDF hash")
        loaded = json.loads(response_bytes)
        if not isinstance(loaded, dict):
            raise ValueError("retained parse response must be a JSON object")
        return cls(loaded, original_pdf_sha256=pdf_hash)

    async def parse(self, parse_request: FirecrawlParseRequest) -> Mapping[str, Any]:
        if hashlib.sha256(parse_request.pdf_bytes).hexdigest() != self._original_pdf_sha256:
            raise FirecrawlTransportError(
                FetchFailureKind.INVALID_RESPONSE,
                "retained parse response belongs to a different PDF",
            )
        self.calls.append(parse_request)
        return self._payload


class FirecrawlPdfParserService:
    """Budgeted, durable Firecrawl ``/v2/parse`` workflow for retained difficult issuer PDFs."""

    def __init__(
        self,
        *,
        store: FinancialIngestionStore,
        artifacts: ContentAddressedStore,
        control: DurableAcquisitionControl,
        transport: FirecrawlParseTransport,
        preflight: SourcePreflight | None = None,
        enabled: bool = False,
        run_id: str = "firecrawl-pdf-parse",
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self.store = store
        self.artifacts = artifacts
        self.control = control
        self.transport = transport
        self.preflight = preflight or SourcePreflight()
        self.enabled = enabled
        self.run_id = run_id
        self.now = now or (lambda: datetime.now(UTC))

    @staticmethod
    def request_id_for(target_id: str, *, pdf_sha256: str, client_event_id: str) -> str:
        digest = hashlib.sha256(f"{target_id}:{pdf_sha256}:{client_event_id}".encode()).hexdigest()[
            :16
        ]
        return f"pdfparse:{target_id}:{digest}"

    async def parse_retained_pdf(
        self,
        *,
        pdf_path: Path,
        target: WatchTarget,
        policy: SourcePolicyRecord,
        client_event_id: str,
        max_pages: int = 10,
        max_bytes: int = 10_000_000,
        mode: Literal["auto", "fast", "ocr"] = "auto",
        timeout_seconds: int = 60,
    ) -> PdfParseRunOutcome:
        raw_pdf = pdf_path.read_bytes()
        pdf_sha = hashlib.sha256(raw_pdf).hexdigest()
        request_id = self.request_id_for(
            target.target_id, pdf_sha256=pdf_sha, client_event_id=client_event_id
        )
        if not self.enabled:
            return PdfParseRunOutcome(
                state="blocked",
                target_id=target.target_id,
                request_id=request_id,
                snapshot_id=None,
                original_pdf_sha256=pdf_sha,
                provider_envelope_sha256=None,
                num_pages_parsed=0,
                total_pages=None,
                truncated=False,
                incomplete_pages=(),
                table_count=0,
                credits_reserved=0,
                replayed=False,
                diagnostic="Firecrawl PDF parser is disabled",
            )
        if not raw_pdf.startswith(b"%PDF") or len(raw_pdf) > max_bytes:
            return PdfParseRunOutcome(
                state="failed",
                target_id=target.target_id,
                request_id=request_id,
                snapshot_id=None,
                original_pdf_sha256=pdf_sha,
                provider_envelope_sha256=None,
                num_pages_parsed=0,
                total_pages=None,
                truncated=False,
                incomplete_pages=(),
                table_count=0,
                credits_reserved=0,
                replayed=False,
                diagnostic="input file is not a valid bounded PDF",
            )

        parse_req = FirecrawlParseRequest(
            pdf_bytes=raw_pdf,
            filename=pdf_path.name,
            max_pages=max_pages,
            timeout_seconds=float(timeout_seconds),
            max_response_bytes=max_bytes,
            mode=mode,
            pages=True,
            blocks=True,
            page_markers=True,
        )
        is_live = isinstance(self.transport, FirecrawlParseHttpTransport)
        est_credits = parse_req.estimated_credits if is_live else 0
        fetch_req = FetchRequest(
            request_id=request_id,
            canonical_url=target.canonical_url,
            source_policy_id=policy.policy_id,
            evidence_kind="tnc_pdf",
            page_class=PageKind.TNC_PDF,
            max_bytes=max_bytes,
            max_pages=max_pages,
            timeout_seconds=timeout_seconds,
            run_id=self.run_id,
        )
        policy_hash = hashlib.sha256(
            json.dumps(
                {
                    "policy": policy.model_dump(mode="json"),
                    "pdf_sha256": pdf_sha,
                    "options": parse_req.options_payload(),
                },
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()

        if target.source_policy_id != policy.policy_id:
            return PdfParseRunOutcome(
                state="blocked",
                target_id=target.target_id,
                request_id=request_id,
                snapshot_id=None,
                original_pdf_sha256=pdf_sha,
                provider_envelope_sha256=None,
                num_pages_parsed=0,
                total_pages=None,
                truncated=False,
                incomplete_pages=(),
                table_count=0,
                credits_reserved=0,
                replayed=False,
                diagnostic="watch target does not reference the supplied source policy",
            )
        try:
            self.preflight.check_redirect(target.canonical_url, target.canonical_url, policy)
        except ValueError as error:
            return PdfParseRunOutcome(
                state="blocked",
                target_id=target.target_id,
                request_id=request_id,
                snapshot_id=None,
                original_pdf_sha256=pdf_sha,
                provider_envelope_sha256=None,
                num_pages_parsed=0,
                total_pages=None,
                truncated=False,
                incomplete_pages=(),
                table_count=0,
                credits_reserved=0,
                replayed=False,
                diagnostic=str(error),
            )
        if PageKind.TNC_PDF not in policy.allowed_page_classes and (
            PageKind.MANUAL_CAPTURE not in policy.allowed_page_classes
        ):
            return PdfParseRunOutcome(
                state="blocked",
                target_id=target.target_id,
                request_id=request_id,
                snapshot_id=None,
                original_pdf_sha256=pdf_sha,
                provider_envelope_sha256=None,
                num_pages_parsed=0,
                total_pages=None,
                truncated=False,
                incomplete_pages=(),
                table_count=0,
                credits_reserved=0,
                replayed=False,
                diagnostic="source policy does not permit PDF document parsing",
            )
        claim = self.control.claim(
            fetch_req,
            policy_hash=policy_hash,
            estimated_credits=est_credits,
            now=self.now(),
            allow_manual_policy=True,
        )
        if claim.state == "replay" and claim.replay_result is not None:
            replayed = claim.replay_result
            if replayed.failure is not None:
                return PdfParseRunOutcome(
                    state="failed",
                    target_id=target.target_id,
                    request_id=request_id,
                    snapshot_id=None,
                    original_pdf_sha256=pdf_sha,
                    provider_envelope_sha256=None,
                    num_pages_parsed=0,
                    total_pages=None,
                    truncated=False,
                    incomplete_pages=(),
                    table_count=0,
                    credits_reserved=0,
                    replayed=True,
                    diagnostic=replayed.failure.diagnostic,
                )
            env_ref = replayed.provider_envelope_artifact
            env_data = json.loads(self.artifacts.read(env_ref)) if env_ref is not None else {}
            norm_hash = (
                replayed.normalized_artifact.sha256
                if replayed.normalized_artifact is not None
                else ""
            )
            snap_id = f"snapshot:{target.target_id}:{norm_hash}:{pdf_sha}"
            if self.store.get_snapshot(snap_id) is None:
                replay_time = self.now()
                replay_attempt = FetchAttempt(
                    attempt_id=f"attempt:{request_id}",
                    request_id=request_id,
                    backend="firecrawl",
                    backend_version="v2-parse-pdf",
                    started_at=replay_time,
                    ended_at=replay_time,
                    final_url=replayed.final_url or target.canonical_url,
                    response_class="success",
                    retry_index=0,
                    credits_reserved=0,
                    credits_settled=0,
                )
                captured = SnapshotService(
                    store=self.store, artifacts=self.artifacts, now=lambda: replay_time
                ).capture(target_id=target.target_id, result=replayed, attempt=replay_attempt)
                if captured is not None:
                    snap_id = captured.snapshot_id
            return PdfParseRunOutcome(
                state="completed",
                target_id=target.target_id,
                request_id=request_id,
                snapshot_id=snap_id,
                original_pdf_sha256=pdf_sha,
                provider_envelope_sha256=None if env_ref is None else env_ref.sha256,
                num_pages_parsed=int(env_data.get("num_pages_parsed") or 0),
                total_pages=env_data.get("total_pages"),
                truncated=bool(env_data.get("truncated", False)),
                incomplete_pages=tuple(env_data.get("incomplete_pages") or ()),
                table_count=len(env_data.get("tables") or ()),
                credits_reserved=0,
                replayed=True,
                diagnostic="replayed retained Firecrawl /v2/parse snapshot",
            )
        if claim.state != "dispatch":
            state: Literal["blocked", "needs_reconciliation", "failed"] = (
                "blocked"
                if claim.state == "blocked"
                else ("needs_reconciliation" if claim.state == "pending" else "failed")
            )
            return PdfParseRunOutcome(
                state=state,
                target_id=target.target_id,
                request_id=request_id,
                snapshot_id=None,
                original_pdf_sha256=pdf_sha,
                provider_envelope_sha256=None,
                num_pages_parsed=0,
                total_pages=None,
                truncated=False,
                incomplete_pages=(),
                table_count=0,
                credits_reserved=0,
                replayed=False,
                diagnostic=claim.safe_diagnostic,
            )

        self.control.mark_dispatch_started(request_id, now=self.now())
        started_wall = self.now()
        started_mono = time.monotonic()
        charged: int | None = None
        parsed_doc: ParsedPdfDocument | None = None
        try:
            response = await asyncio.wait_for(
                self.transport.parse(parse_req), timeout=float(timeout_seconds)
            )
            parsed_doc = normalize_firecrawl_parse_response(
                raw_pdf,
                response,
                filename=pdf_path.name,
                max_chars=max_bytes,
                max_pages=max_pages,
            )
            raw_ref = self.artifacts.put(raw_pdf, media_type="application/pdf")
            norm_ref = self.artifacts.put(
                parsed_doc.canonical_markdown.encode("utf-8"), media_type="text/plain"
            )
            env_payload = parsed_doc.envelope_payload(
                raw_sha256=raw_ref.sha256, normalized_sha256=norm_ref.sha256
            )
            env_ref = self.artifacts.put(
                json.dumps(env_payload, sort_keys=True, separators=(",", ":")).encode("utf-8"),
                media_type="application/json",
            )
            if is_live:
                charged = (
                    parsed_doc.credits_cost
                    if parsed_doc.credits_cost is not None
                    else parsed_doc.num_pages_parsed * PDF_PARSE_CREDITS_PER_PAGE
                )
            else:
                charged = 0
            result = FetchResult(
                request_id=request_id,
                final_url=target.canonical_url,
                content_type="application/pdf",
                raw_artifact=raw_ref,
                provider_envelope_artifact=env_ref,
                normalized_artifact=norm_ref,
                evidence_fidelity="provider_rendered_html",
                normalized_text=parsed_doc.canonical_markdown,
                engine="firecrawl",
                engine_version="v2-parse-pdf",
                duration_ms=max(0, int((time.monotonic() - started_mono) * 1000)),
            )
        except TimeoutError:
            result = FetchResult(
                request_id=request_id,
                failure=FetchFailure(
                    kind=FetchFailureKind.TIMEOUT,
                    diagnostic="Firecrawl /v2/parse timed out",
                    retryable=True,
                ),
            )
        except FirecrawlTransportError as error:
            result = FetchResult(
                request_id=request_id,
                failure=FetchFailure(
                    kind=error.kind, diagnostic=error.diagnostic, retryable=error.retryable
                ),
            )
        except Exception as error:
            result = FetchResult(
                request_id=request_id,
                failure=FetchFailure(
                    kind=FetchFailureKind.INVALID_RESPONSE,
                    diagnostic=f"Firecrawl /v2/parse normalization failed: {error}"[:500],
                    retryable=False,
                ),
            )

        ended_wall = self.now()
        self.control.complete(request_id, result=result, charged_credits=charged, now=ended_wall)
        if result.failure is not None or parsed_doc is None:
            attempt = FetchAttempt(
                attempt_id=f"attempt:{request_id}",
                request_id=request_id,
                backend="firecrawl",
                backend_version="v2-parse-pdf",
                started_at=started_wall,
                ended_at=ended_wall,
                response_class="failure",
                failure=result.failure,
                retry_index=0,
                credits_reserved=est_credits,
                credits_settled=est_credits if charged is None else max(est_credits, charged),
            )
            self.store.put_fetch_attempt(attempt)
            return PdfParseRunOutcome(
                state="failed",
                target_id=target.target_id,
                request_id=request_id,
                snapshot_id=None,
                original_pdf_sha256=pdf_sha,
                provider_envelope_sha256=None,
                num_pages_parsed=0,
                total_pages=None,
                truncated=False,
                incomplete_pages=(),
                table_count=0,
                credits_reserved=est_credits,
                replayed=False,
                diagnostic=(
                    result.failure.diagnostic if result.failure is not None else "parse failed"
                ),
            )

        attempt = FetchAttempt(
            attempt_id=f"attempt:{request_id}",
            request_id=request_id,
            backend="firecrawl",
            backend_version="v2-parse-pdf",
            started_at=started_wall,
            ended_at=ended_wall,
            final_url=target.canonical_url,
            response_class="success",
            retry_index=0,
            credits_reserved=est_credits,
            credits_settled=0 if not is_live else max(est_credits, charged or 0),
        )
        snapshot: SnapshotBundle | None = SnapshotService(
            store=self.store, artifacts=self.artifacts, now=lambda: started_wall
        ).capture(target_id=target.target_id, result=result, attempt=attempt)
        assert snapshot is not None
        diag = (
            f"parsed {parsed_doc.num_pages_parsed} of {parsed_doc.total_pages} pages "
            f"(truncated={parsed_doc.truncated}, tables={len(parsed_doc.tables)})"
            if parsed_doc.total_pages is not None
            else f"parsed {parsed_doc.num_pages_parsed} pages (tables={len(parsed_doc.tables)})"
        )
        return PdfParseRunOutcome(
            state="completed",
            target_id=target.target_id,
            request_id=request_id,
            snapshot_id=snapshot.snapshot_id,
            original_pdf_sha256=pdf_sha,
            provider_envelope_sha256=(
                None
                if snapshot.provider_envelope_artifact is None
                else snapshot.provider_envelope_artifact.sha256
            ),
            num_pages_parsed=parsed_doc.num_pages_parsed,
            total_pages=parsed_doc.total_pages,
            truncated=parsed_doc.truncated,
            incomplete_pages=parsed_doc.incomplete_pages,
            table_count=len(parsed_doc.tables),
            credits_reserved=est_credits,
            replayed=False,
            diagnostic=diag,
        )

    def parse_retained_pdf_sync(
        self,
        *,
        pdf_path: Path,
        target: WatchTarget,
        policy: SourcePolicyRecord,
        client_event_id: str,
        max_pages: int = 10,
        max_bytes: int = 10_000_000,
        mode: Literal["auto", "fast", "ocr"] = "auto",
        timeout_seconds: int = 60,
    ) -> PdfParseRunOutcome:
        return asyncio.run(
            self.parse_retained_pdf(
                pdf_path=pdf_path,
                target=target,
                policy=policy,
                client_event_id=client_event_id,
                max_pages=max_pages,
                max_bytes=max_bytes,
                mode=mode,
                timeout_seconds=timeout_seconds,
            )
        )
