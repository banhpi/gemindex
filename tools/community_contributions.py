#!/usr/bin/env python3
"""
K26 Community Data Contribution Prototype — isolated prototype.

Provides a read-only-by-default, local-only system for players to submit
corrections or observations about GEM Index information.

Design constraints (all enforced):
  * No public submission service is deployed.
  * No external account integrations.
  * No automatic modification of canonical game data.
  * No passwords or credentials are collected.
  * User-submitted evidence is never trusted without independent review.
  * Submitted paths/filenames cannot access arbitrary local files.
  * User-submitted text is HTML-escaped before any rendering.

Storage:
  * Submissions are stored in data/community_contributions.json (isolated
    from canonical game data files).
  * Exports are written to a caller-specified directory only.

Usage:
    python tools/community_contributions.py --help
    python tools/community_contributions.py submit --type monster_location_observation --entity 10001 --info "Seen in X map"
    python tools/community_contributions.py list --status PENDING
    python tools/community_contributions.py review <id> --status ACCEPTED --notes "Verified against patch table"
    python tools/community_contributions.py export --output /tmp/export.json
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
SUBMISSIONS_FILE = DATA_DIR / "community_contributions.json"

SCHEMA_VERSION = 1
TOOL_VERSION = "k31-community-contribution-integration 1.0"

# ---------------------------------------------------------------------------
# Contribution types (Phase 1)
# ---------------------------------------------------------------------------
TYPE_MONSTER_LOCATION = "monster_location_observation"
TYPE_INCORRECT_MONSTER_MAP = "incorrect_monster_map_association"
TYPE_MISSING_ITEM_DROP = "missing_item_drop_information"
TYPE_INCORRECT_ITEM_RELATIONSHIP = "incorrect_item_relationship"
TYPE_CHARACTER_CORRECTION = "character_information_correction"
TYPE_GENERAL_CORRECTION = "general_game_data_correction"

CONTRIBUTION_TYPES = frozenset({
    TYPE_MONSTER_LOCATION,
    TYPE_INCORRECT_MONSTER_MAP,
    TYPE_MISSING_ITEM_DROP,
    TYPE_INCORRECT_ITEM_RELATIONSHIP,
    TYPE_CHARACTER_CORRECTION,
    TYPE_GENERAL_CORRECTION,
})

# ---------------------------------------------------------------------------
# Review workflow statuses (Phase 3)
# ---------------------------------------------------------------------------
STATUS_PENDING = "PENDING"
STATUS_UNDER_REVIEW = "UNDER_REVIEW"
STATUS_ACCEPTED = "ACCEPTED"
STATUS_REJECTED = "REJECTED"
STATUS_NEEDS_EVIDENCE = "NEEDS_EVIDENCE"

STATUSES = frozenset({
    STATUS_PENDING,
    STATUS_UNDER_REVIEW,
    STATUS_ACCEPTED,
    STATUS_REJECTED,
    STATUS_NEEDS_EVIDENCE,
})

# Transitions allowed: current -> set of next
ALLOWED_TRANSITIONS = {
    STATUS_PENDING: {
        STATUS_UNDER_REVIEW,
        STATUS_REJECTED,
        STATUS_NEEDS_EVIDENCE,
    },
    STATUS_UNDER_REVIEW: {
        STATUS_ACCEPTED,
        STATUS_REJECTED,
        STATUS_NEEDS_EVIDENCE,
        STATUS_PENDING,
    },
    STATUS_NEEDS_EVIDENCE: {
        STATUS_UNDER_REVIEW,
        STATUS_REJECTED,
    },
    STATUS_ACCEPTED: set(),  # terminal
    STATUS_REJECTED: set(),  # terminal
}

# ---------------------------------------------------------------------------
# Security limits
# ---------------------------------------------------------------------------
MAX_ENTITY_ID_LEN = 128
MAX_PROPOSED_INFO_LEN = 4000
MAX_EVIDENCE_DESC_LEN = 2000
MAX_EVIDENCE_REF_LEN = 512
MAX_REVIEW_NOTES_LEN = 2000

# Patterns that indicate an attempt to reference local filesystem paths.
PATH_LIKE_PATTERNS = [
    re.compile(r"^[A-Za-z]:[\\/]"),          # C:\ or C:/
    re.compile(r"^[\\/]"),                   # absolute / or \
    re.compile(r"\.\.[\\/]"),                # ..\ or ../
    re.compile(r"[\\/]\.\.[\\/]"),           # /..\ or \../
]

# Naïve URL scheme allow-list for evidence references (only http/https).
ALLOWED_REF_SCHEMES = ("http://", "https://")

# ---------------------------------------------------------------------------
# Canonical dataset paths for entity validation (K31)
# ---------------------------------------------------------------------------
CANONICAL_ENTITY_FILES = [
    ROOT / "gem_entities.json",
    ROOT / "data" / "gem_loot_finder.json",
    ROOT / "data" / "monster_map_complete.json",
    ROOT / "data" / "monster_map_exact.json",
]

# ---------------------------------------------------------------------------
# Audit trail (append-only JSONL) — K31
# ---------------------------------------------------------------------------
AUDIT_TRAIL_FILE = DATA_DIR / "community_contributions_audit.jsonl"

# ---------------------------------------------------------------------------
# Evidence candidate output (isolated, never modifies canonical data) — K31
# ---------------------------------------------------------------------------
EVIDENCE_CANDIDATE_DIR = DATA_DIR / "community_evidence_candidates"


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _new_id() -> str:
    return f"contrib-{uuid.uuid4().hex[:12]}"


def _is_path_like(value: str) -> bool:
    """Return True if value looks like a local filesystem path reference."""
    for pat in PATH_LIKE_PATTERNS:
        if pat.search(value):
            return True
    return False


def _validate_evidence_reference(value: str | None) -> None:
    """Reject evidence references that look like local file paths."""
    if value is None:
        return
    if not isinstance(value, str):
        raise ValueError("evidence_reference must be a string or null")
    if len(value) > MAX_EVIDENCE_REF_LEN:
        raise ValueError(f"evidence_reference exceeds {MAX_EVIDENCE_REF_LEN} characters")
    if _is_path_like(value):
        raise ValueError("evidence_reference must not reference local filesystem paths")
    if not any(value.startswith(s) for s in ALLOWED_REF_SCHEMES):
        raise ValueError("evidence_reference must use http:// or https:// scheme")


def _escape_html(value: str) -> str:
    """HTML-escape user-submitted text to prevent unsafe rendering."""
    return html.escape(value, quote=True)


def _validate_submission_fields(
    entity_identifier: str,
    contribution_type: str,
    proposed_information: str,
    evidence_description: str | None,
    evidence_reference: str | None,
) -> None:
    """Validate all submission input fields (Phase 5)."""
    if not isinstance(entity_identifier, str) or not entity_identifier.strip():
        raise ValueError("entity_identifier is required and must be non-empty")
    if len(entity_identifier) > MAX_ENTITY_ID_LEN:
        raise ValueError(f"entity_identifier exceeds {MAX_ENTITY_ID_LEN} characters")
    if _is_path_like(entity_identifier):
        raise ValueError("entity_identifier must not reference local filesystem paths")

    if contribution_type not in CONTRIBUTION_TYPES:
        raise ValueError(f"invalid contribution_type: {contribution_type}")

    if not isinstance(proposed_information, str) or not proposed_information.strip():
        raise ValueError("proposed_information is required and must be non-empty")
    if len(proposed_information) > MAX_PROPOSED_INFO_LEN:
        raise ValueError(f"proposed_information exceeds {MAX_PROPOSED_INFO_LEN} characters")

    if evidence_description is not None:
        if not isinstance(evidence_description, str):
            raise ValueError("evidence_description must be a string or null")
        if len(evidence_description) > MAX_EVIDENCE_DESC_LEN:
            raise ValueError(f"evidence_description exceeds {MAX_EVIDENCE_DESC_LEN} characters")

    _validate_evidence_reference(evidence_reference)


# ---------------------------------------------------------------------------
# K31: Entity validation — validate against canonical datasets
# ---------------------------------------------------------------------------

def _load_canonical_entity_ids() -> set[str]:
    """Load all entity IDs from canonical datasets for validation.

    Reads gem_entities.json, gem_loot_finder.json, monster_map_complete.json,
    and monster_map_exact.json. Returns a set of string IDs. Read-only:
    never modifies canonical data.
    """
    entity_ids: set[str] = set()
    for path in CANONICAL_ENTITY_FILES:
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            continue

        # Extract IDs from known collection shapes
        for key in ("items", "monsters", "maps", "monster_codex", "regions"):
            if isinstance(data, dict) and isinstance(data.get(key), list):
                for record in data[key]:
                    if isinstance(record, dict):
                        rid = record.get("id") or record.get("world_key")
                        if rid is not None:
                            entity_ids.add(str(rid))
        # Also handle top-level list shape
        if isinstance(data, list):
            for record in data:
                if isinstance(record, dict):
                    rid = record.get("id") or record.get("world_key")
                    if rid is not None:
                        entity_ids.add(str(rid))

    return entity_ids


_CANONICAL_ENTITY_IDS: set[str] | None = None


def validate_entity(entity_identifier: str) -> dict[str, Any]:
    """Validate an entity identifier against canonical datasets.

    Returns a dict with:
      - "valid": bool — whether the entity ID was found in canonical data
      - "entity_id": str — the input identifier
      - "sources": list[str] — which canonical datasets contain the ID
      - "suggestion": str | None — optional suggestion for invalid IDs

    Read-only: never modifies canonical data.
    """
    global _CANONICAL_ENTITY_IDS
    if _CANONICAL_ENTITY_IDS is None:
        _CANONICAL_ENTITY_IDS = _load_canonical_entity_ids()

    result: dict[str, Any] = {
        "valid": False,
        "entity_id": entity_identifier,
        "sources": [],
        "suggestion": None,
    }

    if entity_identifier in _CANONICAL_ENTITY_IDS:
        result["valid"] = True
        result["sources"] = ["canonical_dataset"]
    else:
        # Provide a helpful suggestion: check if it looks like a map world_key
        if entity_identifier.isupper() and "_" in entity_identifier:
            result["suggestion"] = (
                "Entity ID resembles a map world_key but was not found in "
                "canonical datasets. Verify the spelling against zone maps."
            )
        elif entity_identifier.isdigit():
            result["suggestion"] = (
                "Numeric entity ID not found in canonical datasets. "
                "Verify it is a valid monster ID, item ID, or map ID."
            )

    return result


# ---------------------------------------------------------------------------
# K31: Append-only review audit trail
# ---------------------------------------------------------------------------

def record_audit_entry(
    contribution_id: str,
    action: str,
    old_status: str | None,
    new_status: str | None,
    reviewer_id: str | None,
    notes: str | None,
    details: dict[str, Any] | None = None,
) -> None:
    """Append an immutable audit entry to the review audit trail.

    Entries are write-once, append-only JSONL. Each entry records who performed
    what action on which submission, when, and with what result. This provides
    a tamper-evident history of all review decisions.

    Read-only with respect to canonical data: writes only to the isolated
    audit trail file under data/.
    """
    _ensure_data_dir()
    EVIDENCE_CANDIDATE_DIR.mkdir(parents=True, exist_ok=True)

    entry: dict[str, Any] = {
        "audit_id": f"audit-{uuid.uuid4().hex[:12]}",
        "timestamp": _utc_now(),
        "contribution_id": contribution_id,
        "action": action,
        "old_status": old_status,
        "new_status": new_status,
        "reviewer_id": reviewer_id,
        "notes": notes,
        "details": details or {},
    }
    with open(AUDIT_TRAIL_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def load_audit_trail(contribution_id: str | None = None) -> list[dict[str, Any]]:
    """Load audit trail entries, optionally filtered by contribution ID."""
    if not AUDIT_TRAIL_FILE.is_file():
        return []
    entries: list[dict[str, Any]] = []
    with open(AUDIT_TRAIL_FILE, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if contribution_id is None or entry.get("contribution_id") == contribution_id:
                entries.append(entry)
    entries.sort(key=lambda e: e.get("timestamp", ""))
    return entries


# ---------------------------------------------------------------------------
# K31: Isolated evidence candidate generation
# ---------------------------------------------------------------------------

def generate_evidence_candidate(submission: dict[str, Any]) -> dict[str, Any] | None:
    """Generate an isolated evidence candidate from an accepted submission.

    The candidate is written to data/community_evidence_candidates/ as an
    isolated JSON file. It does NOT modify canonical datasets or the evidence
    registry directly — it is a candidate for manual review and potential
    future inclusion.

    Returns the candidate dict, or None if the submission is not ACCEPTED.
    """
    if submission.get("submission_status") != "ACCEPTED":
        return None

    _ensure_data_dir()
    EVIDENCE_CANDIDATE_DIR.mkdir(parents=True, exist_ok=True)

    entity_validation = validate_entity(submission.get("entity_identifier", ""))

    candidate: dict[str, Any] = {
        "candidate_id": f"evc-{uuid.uuid4().hex[:12]}",
        "source": "community_contribution",
        "contribution_id": submission.get("contribution_id"),
        "entity_identifier": submission.get("entity_identifier"),
        "contribution_type": submission.get("contribution_type"),
        "proposed_information": submission.get("proposed_information"),
        "evidence_description": submission.get("evidence_description"),
        "evidence_reference": submission.get("evidence_reference"),
        "review_notes": submission.get("review_notes"),
        "reviewer_id": submission.get("reviewer_id"),
        "reviewed_at": submission.get("reviewed_at"),
        "entity_validation": entity_validation,
        "entity_valid": entity_validation.get("valid", False),
        "generated_at": _utc_now(),
        "schema_version": SCHEMA_VERSION,
        "safety_notice": "Isolated evidence candidate — does not modify canonical datasets",
        "provenance_preserved": True,
    }

    candidate_path = EVIDENCE_CANDIDATE_DIR / f"{candidate['candidate_id']}.json"
    candidate_path.write_text(
        json.dumps(candidate, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return candidate


# ---------------------------------------------------------------------------
# Storage
# ---------------------------------------------------------------------------
def _ensure_data_dir() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)


def load_submissions() -> list[dict[str, Any]]:
    """Load all submissions from the isolated storage file."""
    _ensure_data_dir()
    if not SUBMISSIONS_FILE.exists():
        return []
    try:
        with open(SUBMISSIONS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, OSError):
        return []
    if not isinstance(data, dict):
        return []
    subs = data.get("submissions")
    if not isinstance(subs, list):
        return []
    return subs


def _save_submissions(submissions: list[dict[str, Any]]) -> None:
    """Atomically write submissions to the isolated storage file."""
    _ensure_data_dir()
    tmp = SUBMISSIONS_FILE.with_suffix(".json.tmp")
    payload = {
        "schema_version": SCHEMA_VERSION,
        "tool_version": TOOL_VERSION,
        "submissions": submissions,
    }
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    os.replace(tmp, SUBMISSIONS_FILE)


def create_submission(
    entity_identifier: str,
    contribution_type: str,
    proposed_information: str,
    evidence_description: str | None = None,
    evidence_reference: str | None = None,
) -> dict[str, Any]:
    """Create a new PENDING submission (Phase 2 & 5)."""
    _validate_submission_fields(
        entity_identifier,
        contribution_type,
        proposed_information,
        evidence_description,
        evidence_reference,
    )
    now = _utc_now()
    submission: dict[str, Any] = {
        "contribution_id": _new_id(),
        "entity_identifier": entity_identifier.strip(),
        "contribution_type": contribution_type,
        "proposed_information": proposed_information.strip(),
        "evidence_description": evidence_description.strip() if evidence_description else None,
        "evidence_reference": evidence_reference.strip() if evidence_reference else None,
        "submission_status": STATUS_PENDING,
        "review_notes": None,
        "reviewer_id": None,
        "reviewed_at": None,
        "created_at": now,
        "updated_at": now,
        "schema_version": SCHEMA_VERSION,
    }
    submissions = load_submissions()
    submissions.append(submission)
    _save_submissions(submissions)

    # K31: Record audit entry for submission creation
    record_audit_entry(
        contribution_id=submission["contribution_id"],
        action="submission_created",
        old_status=None,
        new_status=STATUS_PENDING,
        reviewer_id=None,
        notes=None,
        details={
            "contribution_type": submission["contribution_type"],
            "entity_identifier": submission["entity_identifier"],
        },
    )
    return submission


def get_submission(contribution_id: str) -> dict[str, Any] | None:
    """Retrieve a single submission by ID."""
    for s in load_submissions():
        if s.get("contribution_id") == contribution_id:
            return s
    return None


def list_submissions(status: str | None = None) -> list[dict[str, Any]]:
    """List submissions, optionally filtered by status."""
    subs = load_submissions()
    if status is not None:
        subs = [s for s in subs if s.get("submission_status") == status]
    return subs


def update_review_status(
    contribution_id: str,
    new_status: str,
    review_notes: str | None = None,
    reviewer_id: str | None = None,
) -> dict[str, Any] | None:
    """Transition a submission to a new review status (Phase 3).

    K31 integration: records an append-only audit entry for every status
    transition, and generates an isolated evidence candidate when a submission
    is ACCEPTED. Canonical data is never modified.
    """
    if new_status not in STATUSES:
        raise ValueError(f"invalid status: {new_status}")
    submissions = load_submissions()
    for s in submissions:
        if s.get("contribution_id") == contribution_id:
            current = s.get("submission_status")
            if new_status != current and new_status not in ALLOWED_TRANSITIONS.get(current, set()):
                raise ValueError(
                    f"invalid transition {current} -> {new_status}"
                )
            # Record audit entry before changing state
            record_audit_entry(
                contribution_id=contribution_id,
                action="status_transition",
                old_status=current,
                new_status=new_status,
                reviewer_id=reviewer_id,
                notes=review_notes,
                details={"review_notes": review_notes},
            )
            if new_status in (STATUS_ACCEPTED, STATUS_REJECTED, STATUS_UNDER_REVIEW, STATUS_NEEDS_EVIDENCE):
                s["reviewed_at"] = _utc_now()
            if new_status == STATUS_PENDING:
                s["reviewed_at"] = None
            s["submission_status"] = new_status
            s["review_notes"] = review_notes.strip() if review_notes else None
            s["reviewer_id"] = reviewer_id.strip() if reviewer_id else None
            s["updated_at"] = _utc_now()
            _save_submissions(submissions)

            # K31: Generate isolated evidence candidate on ACCEPTED
            if new_status == STATUS_ACCEPTED:
                generate_evidence_candidate(s)

            return s
    return None


def reject_submission(
    contribution_id: str,
    review_notes: str,
    reviewer_id: str | None = None,
) -> dict[str, Any] | None:
    """Reject a submission; review_notes required (Phase 4)."""
    if not review_notes or not review_notes.strip():
        raise ValueError("review_notes are required to reject a submission")
    return update_review_status(
        contribution_id,
        STATUS_REJECTED,
        review_notes=review_notes,
        reviewer_id=reviewer_id,
    )


def export_reviewed(
    output_path: str | Path,
    statuses: tuple[str, ...] | None = None,
) -> list[dict[str, Any]]:
    """Export reviewed candidate submissions to a JSON file (Phase 4).

    Only submissions with a terminal review status (ACCEPTED/REJECTED) or
    the caller-specified statuses are exported. Canonical data is never
    modified by this operation.
    """
    if statuses is None:
        statuses = (STATUS_ACCEPTED, STATUS_REJECTED)
    subs = load_submissions()
    reviewed = [s for s in subs if s.get("submission_status") in statuses]
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + ".tmp")
    payload = {
        "schema_version": SCHEMA_VERSION,
        "tool_version": TOOL_VERSION,
        "exported_at": _utc_now(),
        "statuses": list(statuses),
        "count": len(reviewed),
        "submissions": reviewed,
    }
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    os.replace(tmp, out)
    return reviewed


# ---------------------------------------------------------------------------
# HTML-safe rendering helpers (Phase 5)
# ---------------------------------------------------------------------------
def render_submission_row(submission: dict[str, Any]) -> str:
    """Render a single submission as HTML-safe text (escaped)."""
    eid = _escape_html(str(submission.get("entity_identifier", "")))
    ctype = _escape_html(str(submission.get("contribution_type", "")))
    info = _escape_html(str(submission.get("proposed_information", "")))
    status = _escape_html(str(submission.get("submission_status", ""))
                          )
    cid = _escape_html(str(submission.get("contribution_id", "")))
    notes = _escape_html(str(submission.get("review_notes") or ""))
    created = _escape_html(str(submission.get("created_at", "")))
    return (
        f"<div class='contribution-row' data-id='{cid}'>"
        f"<span class='contrib-id'>{cid}</span>"
        f"<span class='contrib-type'>{ctype}</span>"
        f"<span class='contrib-entity'>{eid}</span>"
        f"<span class='contrib-status'>{status}</span>"
        f"<span class='contrib-info'>{info}</span>"
        f"<span class='contrib-notes'>{notes}</span>"
        f"<span class='contrib-created'>{created}</span>"
        f"</div>"
    )


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def _cmd_submit(args: argparse.Namespace) -> int:
    sub = create_submission(
        entity_identifier=args.entity,
        contribution_type=args.type,
        proposed_information=args.info,
        evidence_description=args.evidence_desc,
        evidence_reference=args.evidence_ref,
    )
    print(json.dumps(sub, ensure_ascii=False, indent=2))
    return 0


def _cmd_list(args: argparse.Namespace) -> int:
    subs = list_submissions(status=args.status)
    print(json.dumps(subs, ensure_ascii=False, indent=2))
    return 0


def _cmd_review(args: argparse.Namespace) -> int:
    sub = update_review_status(
        contribution_id=args.id,
        new_status=args.status,
        review_notes=args.notes,
        reviewer_id=args.reviewer,
    )
    if sub is None:
        print(f"submission not found: {args.id}", file=sys.stderr)
        return 1
    print(json.dumps(sub, ensure_ascii=False, indent=2))
    return 0


def _cmd_reject(args: argparse.Namespace) -> int:
    sub = reject_submission(
        contribution_id=args.id,
        review_notes=args.notes,
        reviewer_id=args.reviewer,
    )
    if sub is None:
        print(f"submission not found: {args.id}", file=sys.stderr)
        return 1
    print(json.dumps(sub, ensure_ascii=False, indent=2))
    return 0


def _cmd_export(args: argparse.Namespace) -> int:
    statuses = tuple(s.strip() for s in args.statuses.split(",")) if args.statuses else None
    reviewed = export_reviewed(args.output, statuses=statuses)
    print(json.dumps({
        "exported": len(reviewed),
        "output": str(args.output),
        "statuses": list(statuses) if statuses else ["ACCEPTED", "REJECTED"],
    }, ensure_ascii=False, indent=2))
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="K26 Community Data Contribution Prototype (local, isolated)."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_submit = sub.add_parser("submit", help="Create a new contribution submission.")
    p_submit.add_argument("--type", required=True, choices=sorted(CONTRIBUTION_TYPES),
                          help="Contribution type.")
    p_submit.add_argument("--entity", required=True,
                          help="Entity identifier (monster ID, item ID, map world_key, etc.).")
    p_submit.add_argument("--info", required=True, dest="info",
                          help="Proposed information / correction text.")
    p_submit.add_argument("--evidence-desc", default=None,
                          help="Optional evidence description.")
    p_submit.add_argument("--evidence-ref", default=None,
                          help="Optional evidence reference (http:// or https:// only).")
    p_submit.set_defaults(func=_cmd_submit)

    p_list = sub.add_parser("list", help="List submissions.")
    p_list.add_argument("--status", default=None, choices=sorted(STATUSES),
                        help="Filter by review status.")
    p_list.set_defaults(func=_cmd_list)

    p_review = sub.add_parser("review", help="Update a submission's review status.")
    p_review.add_argument("id", help="Contribution ID.")
    p_review.add_argument("--status", required=True, choices=sorted(STATUSES),
                          help="New review status.")
    p_review.add_argument("--notes", default=None, help="Review notes.")
    p_review.add_argument("--reviewer", default=None, help="Reviewer identifier.")
    p_review.set_defaults(func=_cmd_review)

    p_reject = sub.add_parser("reject", help="Reject a submission (notes required).")
    p_reject.add_argument("id", help="Contribution ID.")
    p_reject.add_argument("--notes", required=True, help="Rejection notes.")
    p_reject.add_argument("--reviewer", default=None, help="Reviewer identifier.")
    p_reject.set_defaults(func=_cmd_reject)

    p_export = sub.add_parser("export", help="Export reviewed submissions to JSON.")
    p_export.add_argument("--output", required=True, help="Output JSON file path.")
    p_export.add_argument("--statuses", default=None,
                          help="Comma-separated statuses to export (default: ACCEPTED,REJECTED).")
    p_export.set_defaults(func=_cmd_export)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
