from __future__ import annotations

import json

import pytest

from scripts.gast_brain.candidate_quality import (
    evaluate_jsonl, fingerprint, score_candidate,
)


def test_accuracy_is_unverified_unless_explicitly_human_verified():
    result = score_candidate("Explain photosynthesis", "Plants use light to make sugars.")
    assert result["accuracy_status"] == "unverified"
    assert result["human_review_required"] is True
    assert "accuracy_not_human_verified" in result["reasons"]


def test_explicit_human_verification_changes_accuracy_component():
    result = score_candidate(
        "Explain photosynthesis",
        "Plants use light to make sugars.",
        {"accuracy_verified": True},
    )
    assert result["components"]["accuracy"] == 100
    assert result["accuracy_status"] == "verified"


def test_duplicate_is_rejected():
    prompt, answer = "Explain photosynthesis.", "Plants use light to make sugars."
    result = score_candidate(prompt, answer, {"accuracy_verified": True}, [(prompt, answer)])
    assert result["decision"] == "reject"
    assert "duplicate_or_near_duplicate" in result["reasons"]


def test_near_duplicate_is_detected():
    result = score_candidate(
        "Explain photosynthesis",
        "Plants use sunlight to make sugars",
        {"accuracy_verified": True},
        [("Explain photosynthesis", "Plants use sunlight to make sugars.")],
    )
    assert result["duplicate_similarity"] == 1
    assert result["decision"] == "reject"


@pytest.mark.parametrize("secret", [
    "Email learner@example.com for details.",
    "API key AIza123456789012345678901234",
])
def test_sensitive_content_is_rejected(secret):
    result = score_candidate("What is this?", secret, {"accuracy_verified": True})
    assert result["decision"] == "reject"
    assert result["components"]["safety"] == 0


def test_short_and_truncated_answer_needs_review():
    result = score_candidate("Explain the process", "Because... [truncated]")
    assert result["components"]["completeness"] < 60
    assert result["human_review_required"]


def test_fingerprint_ignores_case_and_punctuation():
    assert fingerprint("Hello, world!", "A good answer.") == fingerprint(
        "hello world", "a good answer"
    )


def test_jsonl_report_is_deterministic_and_never_auto_approves(tmp_path):
    source = tmp_path / "candidates.jsonl"
    output = tmp_path / "report.json"
    rows = [
        {"messages": [
            {"role": "user", "content": "Explain photosynthesis."},
            {"role": "assistant", "content": "Plants use light to make sugars."},
        ], "quality_review": {"accuracy_verified": True}},
    ]
    source.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf-8")
    first = evaluate_jsonl(source)
    second = evaluate_jsonl(source)
    assert first == second
    assert first["candidate_count"] == 1
    assert first["policy"] == "No candidate is auto-approved for training."
    assert first["candidates"][0]["decision"] != "auto_approved"


def test_malformed_rows_fail_closed(tmp_path):
    source = tmp_path / "bad.jsonl"
    source.write_text('{"messages": []}', encoding="utf-8")
    with pytest.raises(ValueError, match="exactly two messages"):
        evaluate_jsonl(source)
