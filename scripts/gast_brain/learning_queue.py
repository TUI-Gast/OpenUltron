"""Consent-gated, human-reviewed queue for Gast training candidates.

The queue is a local JSON document. Adding a candidate never approves it;
only an explicit reviewer action can approve a candidate for export.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from scripts.gast_brain.candidate_quality import (
    fingerprint,
    parse_example,
    score_candidate,
)

SCHEMA_VERSION = "1.0"
MAX_QUEUE_ITEMS = 10_000


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _read_queue(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Cannot read queue file: {exc}") from exc
    if not isinstance(data, dict) or data.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("Unsupported or invalid queue schema.")
    items = data.get("items")
    if not isinstance(items, list) or len(items) > MAX_QUEUE_ITEMS:
        raise ValueError("Queue items must be a bounded list.")
    for item in items:
        if not isinstance(item, dict) or item.get("status") not in {
            "pending", "approved", "rejected"
        }:
            raise ValueError("Queue contains an invalid item or status.")
    return items


def _write_queue(path: Path, items: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"schema_version": SCHEMA_VERSION, "updated_at": _now(), "items": items}
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp",
                                     dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, path)
    except Exception:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise


def add_candidate(path: Path, candidate: dict[str, Any]) -> dict[str, Any]:
    """Store an explicitly consented candidate in pending/rejected state."""
    if candidate.get("learning_consent") is not True:
        raise ValueError("Explicit learning_consent=true is required.")
    prompt, answer, review = parse_example(candidate, 1)
    items = _read_queue(path)
    if len(items) >= MAX_QUEUE_ITEMS:
        raise ValueError("Learning queue is full.")
    candidate_id = fingerprint(prompt, answer)
    if any(item.get("id") == candidate_id for item in items):
        raise ValueError("Candidate already exists in the learning queue.")
    prior = [
        (item["messages"][0]["content"], item["messages"][1]["content"])
        for item in items
    ]
    quality = score_candidate(prompt, answer, review, prior)
    status = "rejected" if quality["decision"] == "reject" else "pending"
    record = {
        "id": candidate_id,
        "created_at": _now(),
        "updated_at": _now(),
        "status": status,
        "learning_consent": True,
        "messages": [
            {"role": "user", "content": prompt},
            {"role": "assistant", "content": answer},
        ],
        "quality": quality,
        "review": None,
        "history": [{"action": "added", "at": _now(), "status": status}],
    }
    items.append(record)
    _write_queue(path, items)
    return record


def list_candidates(path: Path, status: str | None = None) -> list[dict[str, Any]]:
    if status is not None and status not in {"pending", "approved", "rejected"}:
        raise ValueError("status must be pending, approved, or rejected.")
    items = _read_queue(path)
    return [item for item in items if status is None or item["status"] == status]


def review_candidate(path: Path, candidate_id: str, action: str,
                     reviewer: str, note: str = "") -> dict[str, Any]:
    """Approve or reject with an auditable human reviewer identity."""
    if action not in {"approve", "reject"}:
        raise ValueError("action must be approve or reject.")
    if not isinstance(reviewer, str) or not reviewer.strip():
        raise ValueError("A non-empty reviewer identity is required.")
    items = _read_queue(path)
    target = next((item for item in items if item["id"] == candidate_id), None)
    if target is None:
        raise ValueError("Candidate not found.")
    if target["status"] != "pending":
        raise ValueError("Only pending candidates can be reviewed.")
    if target.get("learning_consent") is not True:
        raise ValueError("Candidate does not have recorded learning consent.")
    if action == "approve":
        if target["quality"].get("decision") == "reject":
            raise ValueError("Rejected candidates cannot be approved.")
        if target["quality"].get("accuracy_status") != "verified":
            raise ValueError("Human accuracy verification is required before approval.")
        if target["quality"].get("human_review_required") and not note.strip():
            raise ValueError("A review note is required for flagged candidates.")
    status = "approved" if action == "approve" else "rejected"
    event = {
        "action": action,
        "at": _now(),
        "reviewer": reviewer.strip()[:120],
        "note": note.strip()[:1000],
        "status": status,
    }
    target["status"] = status
    target["updated_at"] = event["at"]
    target["review"] = event
    target.setdefault("history", []).append(event)
    _write_queue(path, items)
    return target


def export_approved(path: Path, destination: Path) -> int:
    """Export only consented, explicitly approved candidates as training JSONL."""
    items = _read_queue(path)
    approved = [
        item for item in items
        if item.get("status") == "approved"
        and item.get("learning_consent") is True
        and isinstance(item.get("review"), dict)
        and item["review"].get("action") == "approve"
        and item.get("quality", {}).get("accuracy_status") == "verified"
    ]
    destination.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(json.dumps({"messages": item["messages"]}, ensure_ascii=False) + "\n"
                   for item in approved)
    destination.write_text(text, encoding="utf-8")
    return len(approved)


def main() -> int:
    parser = argparse.ArgumentParser(description="Manage Gast's consent-gated learning queue.")
    parser.add_argument("--queue", required=True, type=Path, help="Local queue JSON path.")
    commands = parser.add_subparsers(dest="command", required=True)
    add = commands.add_parser("add", help="Add one consented candidate from a JSON file.")
    add.add_argument("--candidate", required=True, type=Path)
    listing = commands.add_parser("list", help="List queued candidates.")
    listing.add_argument("--status", choices=("pending", "approved", "rejected"))
    for name in ("approve", "reject"):
        review = commands.add_parser(name, help=f"Human {name} a pending candidate.")
        review.add_argument("--id", required=True)
        review.add_argument("--reviewer", required=True)
        review.add_argument("--note", default="")
    export = commands.add_parser("export-approved", help="Export approved training JSONL.")
    export.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.command == "add":
            candidate = json.loads(args.candidate.read_text(encoding="utf-8"))
            result = add_candidate(args.queue, candidate)
            print(json.dumps({"id": result["id"], "status": result["status"],
                              "quality_decision": result["quality"]["decision"]}))
        elif args.command == "list":
            print(json.dumps(list_candidates(args.queue, args.status), ensure_ascii=False, indent=2))
        elif args.command in {"approve", "reject"}:
            result = review_candidate(args.queue, args.id, args.command,
                                      args.reviewer, args.note)
            print(json.dumps({"id": result["id"], "status": result["status"]}))
        else:
            count = export_approved(args.queue, args.output)
            print(json.dumps({"exported": count, "output": str(args.output)}))
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
