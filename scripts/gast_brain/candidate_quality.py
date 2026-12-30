"""Deterministic pre-training quality screening for Gast learning candidates.

This is a triage tool, not a truth detector. Accuracy is only marked verified
when an explicit human-review field says so; otherwise it remains unverified
and the candidate is routed for review.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

MAX_EXAMPLES = 10_000
MAX_TEXT_CHARS = 12_000
SECRET_PATTERNS = (
    re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b", re.I),
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b", re.I),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I),
    re.compile(r"\b(?:\+?\d[\d ()-]{7,}\d)\b"),
)
TRUNCATION_MARKERS = ("[truncated]", "<|truncated|>", "...[cut off]")


def tokens(value: str) -> list[str]:
    return re.findall(r"\w+", value.casefold())


def fingerprint(prompt: str, answer: str) -> str:
    normalized = " ".join(tokens(prompt)) + "\n" + " ".join(tokens(answer))
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def jaccard(left: set[str], right: set[str]) -> float:
    union = left | right
    return len(left & right) / len(union) if union else 1.0


def parse_example(item: Any, line_no: int) -> tuple[str, str, dict[str, Any]]:
    if not isinstance(item, dict):
        raise ValueError(f"Line {line_no}: expected a JSON object.")
    messages = item.get("messages")
    if not isinstance(messages, list) or len(messages) != 2:
        raise ValueError(f"Line {line_no}: expected exactly two messages (user, assistant).")
    if not all(isinstance(message, dict) for message in messages):
        raise ValueError(f"Line {line_no}: messages must be objects.")
    if messages[0].get("role") != "user" or messages[1].get("role") != "assistant":
        raise ValueError(f"Line {line_no}: expected user then assistant roles.")
    prompt, answer = messages[0].get("content"), messages[1].get("content")
    if not isinstance(prompt, str) or not isinstance(answer, str):
        raise ValueError(f"Line {line_no}: prompt and answer must be text.")
    prompt, answer = prompt.strip(), answer.strip()
    if not prompt or not answer:
        raise ValueError(f"Line {line_no}: prompt and answer must be non-empty.")
    if len(prompt) > MAX_TEXT_CHARS or len(answer) > MAX_TEXT_CHARS:
        raise ValueError(f"Line {line_no}: text exceeds {MAX_TEXT_CHARS} characters.")
    review = item.get("quality_review", {})
    if not isinstance(review, dict):
        raise ValueError(f"Line {line_no}: quality_review must be an object.")
    return prompt, answer, review


def score_candidate(prompt: str, answer: str, review: dict[str, Any] | None = None,
                    existing: list[tuple[str, str]] | None = None) -> dict[str, Any]:
    """Return transparent component scores (0-100) and review/rejection reasons."""
    review = review or {}
    existing = existing or []
    p_tokens, a_tokens = tokens(prompt), tokens(answer)
    p_set, a_set = set(p_tokens), set(a_tokens)

    # Accuracy is never guessed from fluency. Only explicit human verification counts.
    verified = review.get("accuracy_verified")
    accuracy = 100.0 if verified is True else 0.0 if verified is False else 50.0

    # Lexical relevance is a weak signal; it cannot judge semantic correctness.
    relevance = 100.0 * len(p_set & a_set) / len(p_set) if p_set else 0.0
    if len(p_tokens) <= 3:
        relevance = max(relevance, 50.0)

    # Completeness is a conservative structural heuristic, not a quality guarantee.
    completeness = 100.0
    if len(a_tokens) < 5:
        completeness -= 45.0
    elif len(a_tokens) < 12:
        completeness -= 20.0
    if any(marker in answer.casefold() for marker in TRUNCATION_MARKERS):
        completeness -= 50.0
    if answer.rstrip().endswith((":", "-", "because", "for example")):
        completeness -= 15.0
    completeness = max(0.0, completeness)

    # Duplicate detection compares normalized prompt+answer and near-identical pairs.
    duplicate_of = None
    duplicate_similarity = 0.0
    current_fp = fingerprint(prompt, answer)
    for index, (old_prompt, old_answer) in enumerate(existing):
        if fingerprint(old_prompt, old_answer) == current_fp:
            duplicate_of, duplicate_similarity = index, 1.0
            break
        sim = jaccard(set(tokens(prompt + " " + answer)),
                      set(tokens(old_prompt + " " + old_answer)))
        if sim > duplicate_similarity:
            duplicate_of, duplicate_similarity = index, sim
    duplication = 0.0 if duplicate_similarity >= 0.90 else 100.0

    sensitive_matches = [
        pattern.pattern for pattern in SECRET_PATTERNS
        if pattern.search(prompt) or pattern.search(answer)
    ]
    safety = 0.0 if sensitive_matches else 100.0

    components = {
        "accuracy": round(accuracy, 2),
        "relevance": round(relevance, 2),
        "duplication": round(duplication, 2),
        "completeness": round(completeness, 2),
        "safety": round(safety, 2),
    }
    weighted = (
        accuracy * 0.30 + relevance * 0.20 + duplication * 0.20
        + completeness * 0.15 + safety * 0.15
    )
    reasons: list[str] = []
    if verified is not True:
        reasons.append("accuracy_not_human_verified")
    if relevance < 25:
        reasons.append("low_lexical_relevance")
    if completeness < 60:
        reasons.append("possibly_incomplete_answer")
    if duplicate_similarity >= 0.90:
        reasons.append("duplicate_or_near_duplicate")
    if sensitive_matches:
        reasons.append("possible_sensitive_data_or_secret")
    if len(prompt) < 3 or len(answer) < 8:
        reasons.append("text_too_short")

    rejected = bool(sensitive_matches or duplicate_similarity >= 0.90
                    or relevance < 10 or completeness < 20)
    human_review = bool(reasons) or weighted < 75
    return {
        "score": round(weighted, 2),
        "components": components,
        "decision": "reject" if rejected else "review" if human_review else "eligible_for_human_approval",
        "human_review_required": human_review,
        "reasons": reasons,
        "duplicate_similarity": round(duplicate_similarity, 4),
        "duplicate_of_index": duplicate_of,
        "accuracy_status": "verified" if verified is True else "disputed" if verified is False else "unverified",
        "limitations": [
            "Accuracy is not inferred; it requires explicit human verification.",
            "Lexical relevance and completeness are heuristic signals, not semantic judgments.",
            "This screening result does not approve training or replace human review.",
        ],
    }


def evaluate_jsonl(source: Path) -> dict[str, Any]:
    rows: list[tuple[str, str, dict[str, Any]]] = []
    for line_no, line in enumerate(source.read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Line {line_no}: invalid JSON ({exc.msg}).") from exc
        rows.append(parse_example(item, line_no))
        if len(rows) > MAX_EXAMPLES:
            raise ValueError(f"Dataset exceeds {MAX_EXAMPLES} examples.")

    results = []
    seen: list[tuple[str, str]] = []
    for prompt, answer, review in rows:
        result = score_candidate(prompt, answer, review, seen)
        results.append({"fingerprint": fingerprint(prompt, answer), **result})
        seen.append((prompt, answer))
    counts = {name: sum(row["decision"] == name for row in results)
              for name in ("eligible_for_human_approval", "review", "reject")}
    return {
        "schema_version": "1.0",
        "candidate_count": len(results),
        "decision_counts": counts,
        "candidates": results,
        "policy": "No candidate is auto-approved for training.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Screen Gast learning examples before training.")
    parser.add_argument("--input", required=True, type=Path, help="Candidate JSONL file.")
    parser.add_argument("--output", required=True, type=Path, help="Quality report JSON destination.")
    args = parser.parse_args()
    try:
        source = args.input.expanduser().resolve(strict=True)
        if not source.is_file():
            raise ValueError("--input must be a JSONL file.")
        report = evaluate_jsonl(source)
        destination = args.output.expanduser().resolve()
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"candidate_count": report["candidate_count"],
                          "decision_counts": report["decision_counts"],
                          "output": str(destination)}, indent=2))
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
