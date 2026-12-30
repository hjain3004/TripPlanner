"""Controlled publication of approved operational award reality profiles.

Mirrors ``ingestion.welcome_publication`` narrowly for ``award_reality_profiles``:
a proposal reaches the published operator file (``TRIPWISE_AWARD_PROFILES_PATH``)
only after a registered curator approves it through the existing review workflow.

Never approves anything and never writes inside the repository. Uses the same
journaled ``SeedWriter`` and insert-only ``FinancialIngestionStore`` audit log so
publications are idempotent, traceable, and cleanly reversible via rollback.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from core.awards.reality_profiles import (
    AWARD_PROFILES_FILENAME,
    AWARD_PROFILES_MANIFEST_FILENAME,
    AWARD_PROFILES_MANIFEST_SCHEMA,
    AWARD_REALITY_PROFILES,
    AwardRealityProfile,
    canonical_award_profile_sha256,
)
from ingestion.artifacts import ContentAddressedStore
from ingestion.contracts import ChangeProposal, ProposalStatus, ReviewDecision, ReviewDecisionStatus
from ingestion.evidence import EvidenceVerificationError, verify_evidence_span
from ingestion.seed_writer import SeedWriteError, SeedWriter, sha256_file
from ingestion.storage import FinancialIngestionStore
from ingestion.validation import canonical_row_hash
from ingestion.verification import canonical_value, evaluate_row
from ingestion.welcome_publication import PublicationRefused

CATALOG_FILE = AWARD_PROFILES_FILENAME
MANIFEST_FILE = AWARD_PROFILES_MANIFEST_FILENAME
TARGET_TABLE = "award_reality_profiles"
PUBLICATION_ENTITY_TYPE = "award_profile_publication"
_REPO_ROOT = Path(__file__).resolve().parents[2]
_HEADER = (
    "# Published operational award reality profiles. Written only by the controlled\n"
    "# publisher after a registered curator approved each row; every row carries provenance.\n"
)


@dataclass(frozen=True)
class AwardProfilePublicationRecord:
    publication_id: str
    proposal_id: str
    program_id: str
    intent: str
    curator_id: str
    needs_verification: bool
    catalog_sha256_before: str
    catalog_sha256_after: str
    already_published: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _validate_catalog_dir(
    catalog_dir: Path,
    *,
    protected_roots: tuple[Path, ...] = (_REPO_ROOT,),
) -> Path:
    if catalog_dir.is_symlink():
        raise PublicationRefused("catalog_is_symlink", f"{catalog_dir} is a symbolic link")
    resolved = catalog_dir.resolve()
    for root in (r.resolve() for r in protected_roots):
        if resolved == root or root in resolved.parents:
            raise PublicationRefused(
                "protected_catalog",
                f"{resolved} is inside the repository; the publisher writes only an "
                "operator catalog outside it (repository files change through git review)",
            )
    for parent in (resolved, *resolved.parents):
        if (parent / ".git").exists():
            raise PublicationRefused(
                "inside_git_checkout", f"{resolved} is inside a git checkout ({parent})"
            )
    return resolved


def _render_manifest(
    catalog_bytes: bytes, entries: dict[str, dict[str, Any]]
) -> bytes:
    payload = {
        "schema": AWARD_PROFILES_MANIFEST_SCHEMA,
        "catalog_sha256": hashlib.sha256(catalog_bytes).hexdigest(),
        "profiles": {key: entries[key] for key in sorted(entries)},
    }
    return (json.dumps(payload, sort_keys=True, indent=2) + "\n").encode("utf-8")


def _read_manifest_entries(catalog_dir: Path) -> dict[str, dict[str, Any]]:
    path = catalog_dir / MANIFEST_FILE
    if not path.is_file():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or raw.get("schema") != AWARD_PROFILES_MANIFEST_SCHEMA:
        raise PublicationRefused("invalid_manifest", f"{path} has invalid manifest schema")
    profiles = raw.get("profiles")
    if not isinstance(profiles, dict):
        raise PublicationRefused("invalid_manifest", f"{path} has invalid profiles map")
    return {str(k): dict(v) for k, v in profiles.items() if isinstance(v, dict)}


def init_award_profile_catalog(
    catalog_dir: Path,
    *,
    protected_roots: tuple[Path, ...] = (_REPO_ROOT,),
) -> Path:
    """Create an empty published operational-profiles catalog and manifest; refuses unsafe paths."""
    resolved = _validate_catalog_dir(catalog_dir, protected_roots=protected_roots)
    path = resolved / CATALOG_FILE
    manifest_path = resolved / MANIFEST_FILE
    if path.is_symlink() or manifest_path.is_symlink():
        raise PublicationRefused("catalog_is_symlink", f"{resolved} contains a symbolic link")
    if path.exists() or manifest_path.exists():
        raise PublicationRefused("catalog_exists", f"{path} already exists")
    resolved.mkdir(parents=True, exist_ok=True)
    initial_bytes = (_HEADER + "[]\n").encode("utf-8")
    try:
        path.write_bytes(initial_bytes)
        manifest_path.write_bytes(_render_manifest(initial_bytes, {}))
    except BaseException:
        for written in (path, manifest_path):  # neither existed a moment ago
            written.unlink(missing_ok=True)
        raise
    return path


def _render(rows: list[dict[str, Any]]) -> bytes:
    body = yaml.safe_dump(rows, sort_keys=False, allow_unicode=True, default_flow_style=False)
    return (_HEADER + body).encode("utf-8")


def read_award_profile_rows(catalog_dir: Path) -> dict[str, dict[str, Any]]:
    """Published operational profiles keyed by ``program_id`` (empty if no file)."""
    path = catalog_dir / CATALOG_FILE
    if not path.is_file():
        return {}
    return _parse_rows(path.read_bytes())


def _parse_rows(content: bytes) -> dict[str, dict[str, Any]]:
    raw = yaml.safe_load(content) or []
    rows: dict[str, dict[str, Any]] = {}
    for item in raw:
        typed = AwardRealityProfile.model_validate(item)
        rows[typed.program_id] = typed.model_dump(mode="json")
    return rows


class AwardProfilePublisher:
    def __init__(
        self,
        *,
        store: FinancialIngestionStore,
        artifacts: ContentAddressedStore,
        catalog_dir: Path,
        state_dir: Path,
        now: Callable[[], datetime],
        protected_roots: tuple[Path, ...] = (_REPO_ROOT,),
    ) -> None:
        self.store = store
        self.artifacts = artifacts
        self.catalog_dir = catalog_dir
        self.writer = SeedWriter(state_dir=state_dir, now=now)
        self.now = now
        self.protected_roots = tuple(root.resolve() for root in protected_roots)

    def _check_destination(self) -> Path:
        resolved = _validate_catalog_dir(
            self.catalog_dir, protected_roots=self.protected_roots
        )
        target = resolved / CATALOG_FILE
        manifest = resolved / MANIFEST_FILE
        if target.is_symlink() or manifest.is_symlink():
            raise PublicationRefused("catalog_is_symlink", f"{resolved} contains a symbolic link")
        if not target.is_file() or not manifest.is_file():
            raise PublicationRefused(
                "no_catalog",
                f"{target} or {manifest} does not exist; run init-award-profiles-catalog first",
            )
        return resolved

    def publish(self, proposal_id: str) -> AwardProfilePublicationRecord:
        existing = self._published(proposal_id)
        if existing is not None:
            return AwardProfilePublicationRecord(**{**existing, "already_published": True})
        proposal = self.store.get_proposal(proposal_id)
        if proposal is None:
            raise PublicationRefused("unknown_proposal", f"no proposal {proposal_id!r}")
        if proposal.target_table != TARGET_TABLE:
            raise PublicationRefused(
                "wrong_table", "only award_reality_profiles proposals publish here"
            )
        if proposal.status is not ProposalStatus.APPROVED:
            raise PublicationRefused(
                "not_approved", f"proposal is {proposal.status.value}; a curator must approve it"
            )
        decisions = self.store.list_decisions(proposal_id)
        decision = decisions[-1] if decisions else None
        if decision is None or decision.status is not ReviewDecisionStatus.APPROVED:
            raise PublicationRefused("no_approval", "the latest decision is not an approval")
        if proposal.version != decision.proposal_version + 1:
            raise PublicationRefused(
                "stale_decision", "the proposal changed after the approval; it needs a new decision"
            )
        if self.store.get_curator(decision.reviewer_id) is None:
            raise PublicationRefused(
                "unknown_curator", f"{decision.reviewer_id!r} is not a registered curator"
            )
        if decision.curator_confidence is None:
            raise PublicationRefused(
                "no_confidence", "an approval must state the curator's confidence to be published"
            )

        catalog_dir = self._check_destination()
        publication_id = (
            "pub-awp-"
            + hashlib.sha256(f"{proposal_id}:{decision.decision_id}".encode()).hexdigest()[:18]
        )
        unrecorded = self._finish_unrecorded(publication_id, proposal, decision)
        if unrecorded is not None:
            return unrecorded
        rows = read_award_profile_rows(catalog_dir)
        manifest_entries = _read_manifest_entries(catalog_dir)
        before_sha = sha256_file(catalog_dir / CATALOG_FILE)
        manifest_before_sha = sha256_file(catalog_dir / MANIFEST_FILE)

        evidenced: dict[str, str] = {}
        fidelities: set[str] = set()
        for field in proposal.field_proposals:
            for span in field.evidence_spans:
                snapshot = self.store.get_snapshot(span.snapshot_id)
                if snapshot is None:
                    raise PublicationRefused("evidence_missing", f"snapshot {span.snapshot_id}")
                try:
                    verify_evidence_span(span, snapshot=snapshot, artifacts=self.artifacts)
                except EvidenceVerificationError as error:
                    raise PublicationRefused("evidence_invalid", str(error)) from error
                if snapshot.evidence_fidelity is not None:
                    fidelities.add(snapshot.evidence_fidelity)
            evidenced[field.field_path] = canonical_value(field.parsed_value)

        fidelity_note = (
            "a quote from retained original issuer bytes"
            if fidelities == {"original_http_bytes"}
            else "a quote from a retained manual issuer capture"
            if fidelities == {"manual_capture"}
            else "a quote from retained issuer capture evidence"
        )

        program_id = proposal.target_id
        prior_row = rows.get(program_id)
        builtin_default = (
            AWARD_REALITY_PROFILES[program_id].model_dump(mode="json")
            if program_id in AWARD_REALITY_PROFILES
            else None
        )
        baseline_row = prior_row if prior_row is not None else builtin_default
        if proposal.intent == "insert":
            if prior_row is not None:
                raise PublicationRefused(
                    "id_exists", f"{program_id} is already published; this insert is stale"
                )
        elif baseline_row is None or canonical_row_hash(baseline_row) != proposal.current_row_hash:
            raise PublicationRefused(
                "stale_row",
                "the published operational profile changed since this proposal was made",
            )

        row = json.loads(json.dumps(proposal.proposed_row))
        verification = evaluate_row(row, now_evidence=evidenced, earlier=())
        needs_verification = not verification.satisfied
        row["provenance"] = {
            **row["provenance"],
            "source_type": "official_page",
            "last_verified": decision.decided_at.date().isoformat(),
            "verified_by": decision.reviewer_id,
            "needs_verification": needs_verification,
            "confidence": decision.curator_confidence,
            "notes": (
                f"published from {proposal_id} after approval {decision.decision_id}; evidence is "
                f"{fidelity_note}"
                + (
                    f"; fields without quoted evidence: {', '.join(verification.missing)}"
                    if verification.missing
                    else ""
                )
            ),
        }
        try:
            typed = AwardRealityProfile.model_validate(row)
        except ValidationError as error:
            raise PublicationRefused(
                "invalid_row", f"invalid published profile: {error}"
            ) from error
        rows[program_id] = typed.model_dump(mode="json")
        content = _render([rows[key] for key in sorted(rows)])
        manifest_entries[program_id] = {
            "publication_id": publication_id,
            "proposal_id": proposal_id,
            "decision_id": decision.decision_id,
            "curator_id": decision.reviewer_id,
            "row_sha256": canonical_award_profile_sha256(typed),
            "published_at": self.now().isoformat(),
        }
        manifest_bytes = _render_manifest(content, manifest_entries)
        try:
            self.writer.apply(
                seeds_dir=catalog_dir,
                apply_id=publication_id,
                bundle_sha256=hashlib.sha256(content + manifest_bytes).hexdigest(),
                contents={CATALOG_FILE: content, MANIFEST_FILE: manifest_bytes},
                expected_priors={
                    CATALOG_FILE: before_sha,
                    MANIFEST_FILE: manifest_before_sha,
                },
            )
        except SeedWriteError as error:
            raise PublicationRefused(error.code, str(error)) from error

        record = AwardProfilePublicationRecord(
            publication_id=publication_id,
            proposal_id=proposal_id,
            program_id=program_id,
            intent=proposal.intent,
            curator_id=decision.reviewer_id,
            needs_verification=needs_verification,
            catalog_sha256_before=before_sha,
            catalog_sha256_after=sha256_file(catalog_dir / CATALOG_FILE),
        )
        self.store.record_publication_event(
            publication_id=publication_id,
            event_type="published",
            entity_type=PUBLICATION_ENTITY_TYPE,
            payload={
                **record.to_dict(),
                "manifest_sha256_before": manifest_before_sha,
                "manifest_sha256_after": sha256_file(catalog_dir / MANIFEST_FILE),
                "decision_id": decision.decision_id,
                "published_at": self.now().isoformat(),
                "row": rows[program_id],
                "prior_row": prior_row,
            },
        )
        return record

    def _finish_unrecorded(
        self, publication_id: str, proposal: ChangeProposal, decision: ReviewDecision
    ) -> AwardProfilePublicationRecord | None:
        """Record a publication whose files were written but whose event was not.

        The disk can fill, or the process can die, between the two writes. The approved row is
        then live but has no history and no way back; running publish again completes it.
        """
        found = self.writer.finished(publication_id)
        if found is None or found[0].state != "committed":
            return None
        summary, before = found
        if any(e["publication_id"] == publication_id for e in self.history()):
            return None
        files = {change.filename: change for change in summary.files}
        rows = read_award_profile_rows(self.catalog_dir)
        row = rows.get(proposal.target_id)
        source = f"published from {proposal.proposal_id} after approval {decision.decision_id};"
        if row is None or not str(row["provenance"].get("notes") or "").startswith(source):
            raise PublicationRefused(
                "catalog_changed", "the catalog changed after this unfinished publication"
            )
        record = AwardProfilePublicationRecord(
            publication_id=publication_id,
            proposal_id=proposal.proposal_id,
            program_id=proposal.target_id,
            intent=proposal.intent,
            curator_id=decision.reviewer_id,
            needs_verification=bool(row["provenance"]["needs_verification"]),
            catalog_sha256_before=files[CATALOG_FILE].prior_sha256,
            catalog_sha256_after=files[CATALOG_FILE].new_sha256,
        )
        self.store.record_publication_event(
            publication_id=publication_id,
            event_type="published",
            entity_type=PUBLICATION_ENTITY_TYPE,
            payload={
                **record.to_dict(),
                "manifest_sha256_before": files[MANIFEST_FILE].prior_sha256,
                "manifest_sha256_after": files[MANIFEST_FILE].new_sha256,
                "decision_id": decision.decision_id,
                "published_at": self.now().isoformat(),
                "row": row,
                "prior_row": _parse_rows(before[CATALOG_FILE]).get(proposal.target_id),
            },
        )
        return record

    def _published(self, proposal_id: str) -> dict[str, Any] | None:
        events = self.store.list_publication_events(entity_type=PUBLICATION_ENTITY_TYPE)
        rolled_back = {e["publication_id"] for e in events if e["event_type"] == "rolled_back"}
        names = [
            name
            for name in AwardProfilePublicationRecord.__dataclass_fields__
            if name != "already_published"
        ]
        for event in events:
            if (
                event["event_type"] == "published"
                and event["proposal_id"] == proposal_id
                and event["publication_id"] not in rolled_back
            ):
                return {name: event[name] for name in names}
        return None

    def history(self) -> list[dict[str, Any]]:
        return self.store.list_publication_events(entity_type=PUBLICATION_ENTITY_TYPE)

    def rollback(self, publication_id: str) -> AwardProfilePublicationRecord:
        events = self.store.list_publication_events(entity_type=PUBLICATION_ENTITY_TYPE)
        published = next(
            (
                e
                for e in events
                if e["publication_id"] == publication_id and e["event_type"] == "published"
            ),
            None,
        )
        if published is None:
            raise PublicationRefused("unknown_publication", f"no publication {publication_id!r}")
        if any(
            e["publication_id"] == publication_id and e["event_type"] == "rolled_back"
            for e in events
        ):
            raise PublicationRefused("already_rolled_back", "this publication was rolled back")
        catalog_dir = self._check_destination()
        done = self.writer.finished(publication_id)
        # Restored already, but the process stopped before recording it: only record it now.
        if done is None or done[0].state != "rolled_back":
            expected_manifest_after = published.get("manifest_sha256_after")
            if sha256_file(catalog_dir / CATALOG_FILE) != published["catalog_sha256_after"] or (
                isinstance(expected_manifest_after, str)
                and sha256_file(catalog_dir / MANIFEST_FILE) != expected_manifest_after
            ):
                raise PublicationRefused(
                    "catalog_changed",
                    "the catalog changed after this publication; roll back later ones first",
                )
            try:
                self.writer.rollback(apply_id=publication_id)
            except SeedWriteError as error:
                raise PublicationRefused(error.code, str(error)) from error
        restored = sha256_file(catalog_dir / CATALOG_FILE)
        self.store.record_publication_event(
            publication_id=publication_id,
            event_type="rolled_back",
            entity_type=PUBLICATION_ENTITY_TYPE,
            payload={"restored_sha256": restored, "rolled_back_at": self.now().isoformat()},
        )
        return AwardProfilePublicationRecord(
            publication_id=publication_id,
            proposal_id=str(published["proposal_id"]),
            program_id=str(published["program_id"]),
            intent=str(published["intent"]),
            curator_id=str(published["curator_id"]),
            needs_verification=bool(published["needs_verification"]),
            catalog_sha256_before=str(published["catalog_sha256_after"]),
            catalog_sha256_after=restored,
        )
