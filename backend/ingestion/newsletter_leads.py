"""Reuse existing Card-Radar newsletter proposals as attributed discovery leads.

The external Gmail collector (``Daily TripWise Card-Radar Digest``) writes daily JSON files
to ``~/tripwise-ingestion-data/card-radar-proposals/YYYY-MM-DD.json``. This module ingests
those proposals into ``FinancialIngestionStore`` as ``DiscoveryCandidate`` leads without
modifying the mailbox collector, adding a new OAuth/IMAP client, or allowing newsletter
claims to bypass issuer verification.

Trust boundaries:
* Newsletter claims stay attributed to the newsletter (``source_email_id``, ``source_sender``,
  ``source_subject``, ``message_date``, ``exact_quote``, ``hint_source="card-radar:..."``).
* A linked official issuer URL is recorded only in ``issuer_url_to_verify`` after checking
  that its host is not an aggregator; newsletter URLs stay in ``hint_url`` / ``linked_url``.
* Repeated messages and previously investigated issuer URLs are deduplicated against durable
  SQLite storage (``discovery_candidates`` and ``watch_targets``).
* Following an issuer URL happens only through explicit curator promotion (``promote-lead``)
  and ``DurableAcquisitionService``, producing separately attributed issuer snapshots.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

from ingestion.config_loaders import host_of, is_aggregator_host
from ingestion.contracts import DiscoveryCandidate, _https_url
from ingestion.preflight import canonicalize_url
from ingestion.storage import ConflictingWriteError, FinancialIngestionStore

_URL_RE = re.compile(r"https?://[^\s<>\"'\)\]]+", re.IGNORECASE)
_CATEGORY_TO_KIND: dict[str, Literal["card", "offer", "welcome_bonus"]] = {
    "card_welcome_offer": "welcome_bonus",
    "transfer_bonus": "offer",
    "buy_points": "offer",
    "devaluation_or_partner_change": "card",
    "award_booking_trap": "card",
}


@dataclass(frozen=True)
class ImportedNewsletterLead:
    lead_id: str
    state: Literal["stored", "duplicate_message", "duplicate_link", "skipped"]
    source_email_id: str
    sender: str
    issuer_url_to_verify: str | None
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "lead_id": self.lead_id,
            "state": self.state,
            "source_email_id": self.source_email_id,
            "sender": self.sender,
            "issuer_url_to_verify": self.issuer_url_to_verify,
            "reason": self.reason,
        }


@dataclass(frozen=True)
class NewsletterImportSummary:
    proposals_file: str
    run_date: str
    total_proposals: int
    stored: int
    duplicate_message: int
    duplicate_link: int
    skipped: int
    leads: tuple[ImportedNewsletterLead, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "proposals_file": self.proposals_file,
            "run_date": self.run_date,
            "total_proposals": self.total_proposals,
            "stored": self.stored,
            "duplicate_message": self.duplicate_message,
            "duplicate_link": self.duplicate_link,
            "skipped": self.skipped,
            "leads": [item.to_dict() for item in self.leads],
        }


def _safe_https(raw: object) -> str | None:
    if not isinstance(raw, str):
        return None
    candidate = raw.strip().rstrip(".,;:")
    if not candidate:
        return None
    try:
        return _https_url(candidate)
    except ValueError:
        return None


def _corridor_from_region(raw: object) -> Literal["IN", "AE", "US"]:
    text = str(raw or "").upper()
    tokens = [tok for tok in re.split(r"[^A-Z]+", text) if tok]
    if "IN" in tokens or "INDIA" in tokens:
        return "IN"
    if "AE" in tokens or "UAE" in tokens:
        return "AE"
    return "US"


def _parse_iso_date(raw: object, *, fallback: date) -> date:
    if isinstance(raw, str) and raw.strip():
        try:
            return date.fromisoformat(raw.strip()[:10])
        except ValueError:
            pass
    return fallback


def _sender_domain(sender: str) -> str:
    match = re.search(r"@([A-Za-z0-9.-]+)", sender)
    if match:
        return match.group(1).lower().strip(".")
    cleaned = re.sub(r"[^a-z0-9]+", "-", sender.lower()).strip("-")
    return cleaned[:48] or "newsletter"


def _extract_urls(proposal: Mapping[str, Any]) -> tuple[str | None, str | None]:
    """Return ``(linked_url, official_issuer_url)`` without trusting aggregators as issuers."""
    sf = proposal.get("structured_fields")
    fields = sf if isinstance(sf, Mapping) else {}

    explicit_issuer: str | None = None
    for key in ("issuer_url", "official_url", "issuer_url_to_verify"):
        url = _safe_https(fields.get(key) or proposal.get(key))
        if url is not None:
            explicit_issuer = url
            break

    linked: str | None = None
    for key in ("source_url", "linked_url", "article_url", "url", "link"):
        url = _safe_https(fields.get(key) or proposal.get(key))
        if url is not None:
            linked = url
            break

    if linked is None:
        for text_key in ("exact_quote", "summary"):
            text = proposal.get(text_key)
            if isinstance(text, str):
                for match in _URL_RE.findall(text):
                    url = _safe_https(match)
                    if url is not None:
                        linked = url
                        break
            if linked is not None:
                break

    return linked, explicit_issuer


def _guess_issuer_and_product(proposal: Mapping[str, Any]) -> tuple[str, str]:
    sf = proposal.get("structured_fields")
    fields = sf if isinstance(sf, Mapping) else {}
    issuer = str(
        fields.get("issuer")
        or fields.get("source_currency")
        or fields.get("program")
        or fields.get("from_program_name")
        or "Unknown Issuer"
    ).strip()
    card_names = fields.get("card_names")
    if isinstance(card_names, list) and card_names:
        product = str(card_names[0]).strip()
    else:
        product = str(
            fields.get("card_name")
            or fields.get("partner")
            or fields.get("program")
            or fields.get("to_program_name")
            or proposal.get("subject")
            or "Unknown Product"
        ).strip()
    return issuer[:80] or "Unknown Issuer", product[:80] or "Unknown Product"


def lead_id_for_proposal(proposal: Mapping[str, Any]) -> str:
    email_id = str(proposal.get("source_email_id") or "").strip()
    category = str(proposal.get("category") or "").strip().lower()
    quote = " ".join(str(proposal.get("exact_quote") or "").split())
    summary = " ".join(str(proposal.get("summary") or "").split())
    key = f"{email_id}|{category}|{quote or summary}"
    return f"nl-{hashlib.sha256(key.encode('utf-8')).hexdigest()[:16]}"


def _canonical_or_none(url: str | None) -> str | None:
    if url is None:
        return None
    try:
        return canonicalize_url(url)
    except ValueError:
        return url


_NON_ISSUER_HOST_TOKENS = (
    "list-manage.com",
    "click.",
    "mail.",
    "newsletter.",
    "thriftytraveler.com",
    "dailydrop.com",
    "frequentmiler.com",
    "doctorofcredit.com",
    "headforpoints.com",
    "loyaltylobby.com",
    "onemileatatime.com",
    "livefromalounge.com",
    "cardexpert.in",
    "beehiiv.com",
    "youtube.com",
    "instagram.com",
)


def _apex_domain(host: str) -> str:
    parts = [p for p in host.lower().strip(".").split(".") if p]
    if len(parts) <= 2:
        return ".".join(parts)
    if parts[-1] in {"uk", "in", "au", "jp", "ae", "sg"} and parts[-2] in {
        "co",
        "com",
        "org",
        "gov",
        "ac",
    }:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def _is_non_issuer_host(
    host: str, *, sender_domain: str, extra_aggs: tuple[str, ...]
) -> bool:
    clean = host.lower().strip(".")
    if not clean:
        return True
    if is_aggregator_host(clean, extra_domains=extra_aggs):
        return True
    if sender_domain and _apex_domain(clean) == _apex_domain(sender_domain):
        return True
    return any(token in clean for token in _NON_ISSUER_HOST_TOKENS)


def build_newsletter_candidate(
    proposal: Mapping[str, Any],
    *,
    run_date: date,
    aggregator_domains: Iterable[str] = (),
    issuer_url_override: str | None = None,
) -> DiscoveryCandidate:
    """Convert one Card-Radar JSON proposal into an attributed ``DiscoveryCandidate`` lead."""
    email_id = str(proposal.get("source_email_id") or "").strip()
    if not email_id:
        raise ValueError("newsletter proposal is missing source_email_id")
    sender = str(proposal.get("sender") or "unknown-sender").strip()
    subject = str(proposal.get("subject") or "").strip() or None
    msg_date = _parse_iso_date(proposal.get("received_date"), fallback=run_date)
    quote = str(proposal.get("exact_quote") or "").strip() or None
    summary = str(proposal.get("summary") or "").strip()
    if not summary:
        raise ValueError("newsletter proposal is missing summary")

    linked_url, explicit_issuer_url = _extract_urls(proposal)
    candidate_issuer_url = _safe_https(issuer_url_override) or explicit_issuer_url
    extra_aggs = tuple(aggregator_domains)
    sender_dom = _sender_domain(sender)
    if candidate_issuer_url is not None and _is_non_issuer_host(
        host_of(candidate_issuer_url), sender_domain=sender_dom, extra_aggs=extra_aggs
    ):
        # Never treat an aggregator, newsletter, or redirect URL as an official issuer URL.
        if linked_url is None:
            linked_url = candidate_issuer_url
        candidate_issuer_url = None
    elif (
        candidate_issuer_url is None
        and linked_url is not None
        and not _is_non_issuer_host(
            host_of(linked_url), sender_domain=sender_dom, extra_aggs=extra_aggs
        )
    ):
        candidate_issuer_url = linked_url

    # Always keep hint_url clearly attributable to the newsletter/message, never an issuer claim.
    hint_url = f"https://mail.google.com/mail/u/0/?message_id={email_id}"
    if linked_url is not None and linked_url != candidate_issuer_url:
        parsed_link = urlsplit(linked_url)
        if parsed_link.scheme in {"http", "https"} and parsed_link.netloc:
            hint_url = linked_url

    issuer_guess, product_guess = _guess_issuer_and_product(proposal)
    category = str(proposal.get("category") or "").strip()
    kind = _CATEGORY_TO_KIND.get(category, "offer")

    return DiscoveryCandidate(
        id=lead_id_for_proposal(proposal),
        found_at=run_date,
        hint_url=hint_url,
        hint_source=f"card-radar:{_sender_domain(sender)}",
        corridor=_corridor_from_region(proposal.get("region")),
        kind=kind,
        issuer_guess=issuer_guess,
        product_guess=product_guess,
        claim_summary=f"[newsletter:{category or 'update'}] {summary[:500]}",
        issuer_url_to_verify=candidate_issuer_url,
        status="pending",
        source_email_id=email_id,
        source_sender=sender,
        source_subject=subject,
        message_date=msg_date,
        exact_quote=quote,
        linked_url=linked_url,
    )


def import_card_radar_proposals(
    proposals_path: Path,
    *,
    store: FinancialIngestionStore,
    aggregator_domains: Iterable[str] = (),
    issuer_url_overrides: Mapping[str, str] | None = None,
) -> NewsletterImportSummary:
    """Import a Card-Radar JSON digest into ``FinancialIngestionStore`` with durable dedup."""
    raw = json.loads(proposals_path.read_text(encoding="utf-8"))
    if not isinstance(raw, Mapping):
        raise ValueError(f"{proposals_path}: expected a JSON object with a 'proposals' list")
    proposals = raw.get("proposals")
    if not isinstance(proposals, list):
        raise ValueError(f"{proposals_path}: missing 'proposals' list")
    run_date_str = str(raw.get("run_date") or "").strip()
    run_date = _parse_iso_date(run_date_str, fallback=date.today())

    existing_leads = store.list_discovery_candidates()
    seen_ids = {lead.id for lead in existing_leads}
    seen_email_quotes = {
        (lead.source_email_id, " ".join((lead.exact_quote or "").split()))
        for lead in existing_leads
        if lead.source_email_id and lead.exact_quote
    }
    investigated_urls: set[str] = set()
    for lead in existing_leads:
        canon = _canonical_or_none(lead.issuer_url_to_verify)
        if canon is not None:
            investigated_urls.add(canon)
    for target in store.list_watch_targets():
        canon = _canonical_or_none(target.canonical_url)
        if canon is not None:
            investigated_urls.add(canon)

    overrides = dict(issuer_url_overrides or {})
    results: list[ImportedNewsletterLead] = []
    stored_count = 0
    dup_msg_count = 0
    dup_link_count = 0
    skipped_count = 0

    for item in proposals:
        if not isinstance(item, Mapping):
            skipped_count += 1
            continue
        email_id = str(item.get("source_email_id") or "").strip()
        sender = str(item.get("sender") or "unknown-sender").strip()
        if not email_id:
            skipped_count += 1
            results.append(
                ImportedNewsletterLead(
                    lead_id="",
                    state="skipped",
                    source_email_id="",
                    sender=sender,
                    issuer_url_to_verify=None,
                    reason="missing source_email_id",
                )
            )
            continue
        lid = lead_id_for_proposal(item)
        override = overrides.get(lid) or overrides.get(email_id)
        try:
            candidate = build_newsletter_candidate(
                item,
                run_date=run_date,
                aggregator_domains=aggregator_domains,
                issuer_url_override=override,
            )
        except ValueError as error:
            skipped_count += 1
            results.append(
                ImportedNewsletterLead(
                    lead_id=lid,
                    state="skipped",
                    source_email_id=email_id,
                    sender=sender,
                    issuer_url_to_verify=None,
                    reason=str(error),
                )
            )
            continue

        norm_quote = " ".join((candidate.exact_quote or "").split())
        if candidate.id in seen_ids or (
            candidate.source_email_id
            and norm_quote
            and (candidate.source_email_id, norm_quote) in seen_email_quotes
        ):
            dup_msg_count += 1
            results.append(
                ImportedNewsletterLead(
                    lead_id=candidate.id,
                    state="duplicate_message",
                    source_email_id=email_id,
                    sender=sender,
                    issuer_url_to_verify=candidate.issuer_url_to_verify,
                    reason="repeated newsletter message/quote already stored",
                )
            )
            continue

        canon_issuer = _canonical_or_none(candidate.issuer_url_to_verify)
        if canon_issuer is not None and canon_issuer in investigated_urls:
            dup_link_count += 1
            results.append(
                ImportedNewsletterLead(
                    lead_id=candidate.id,
                    state="duplicate_link",
                    source_email_id=email_id,
                    sender=sender,
                    issuer_url_to_verify=candidate.issuer_url_to_verify,
                    reason="issuer URL was already filed or is already watched",
                )
            )
            continue

        try:
            store.put_discovery_candidate(candidate)
        except ConflictingWriteError:
            dup_msg_count += 1
            results.append(
                ImportedNewsletterLead(
                    lead_id=candidate.id,
                    state="duplicate_message",
                    source_email_id=email_id,
                    sender=sender,
                    issuer_url_to_verify=candidate.issuer_url_to_verify,
                    reason="lead id already stored",
                )
            )
            continue

        seen_ids.add(candidate.id)
        if candidate.source_email_id and norm_quote:
            seen_email_quotes.add((candidate.source_email_id, norm_quote))
        if canon_issuer is not None:
            investigated_urls.add(canon_issuer)
        stored_count += 1
        results.append(
            ImportedNewsletterLead(
                lead_id=candidate.id,
                state="stored",
                source_email_id=email_id,
                sender=sender,
                issuer_url_to_verify=candidate.issuer_url_to_verify,
            )
        )

    return NewsletterImportSummary(
        proposals_file=str(proposals_path),
        run_date=run_date.isoformat(),
        total_proposals=len(proposals),
        stored=stored_count,
        duplicate_message=dup_msg_count,
        duplicate_link=dup_link_count,
        skipped=skipped_count,
        leads=tuple(results),
    )
