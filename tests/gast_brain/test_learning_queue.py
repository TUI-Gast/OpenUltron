import json

import pytest

from scripts.gast_brain.learning_queue import (
    add_candidate,
    export_approved,
    list_candidates,
    review_candidate,
)


def candidate(**overrides):
    value = {
        "learning_consent": True,
        "messages": [
            {"role": "user", "content": "Explain how photosynthesis works in plants."},
            {"role": "assistant", "content": (
                "Photosynthesis is the process plants use to convert light energy "
                "into chemical energy. Chlorophyll absorbs light, and the plant "
                "uses water and carbon dioxide to produce sugars and oxygen."
            )},
        ],
        "quality_review": {"accuracy_verified": True},
    }
    value.update(overrides)
    return value


def test_add_requires_explicit_consent(tmp_path):
    with pytest.raises(ValueError, match="learning_consent"):
        add_candidate(tmp_path / "queue.json", candidate(learning_consent=False))
    assert not (tmp_path / "queue.json").exists()


def test_add_is_pending_and_not_exported_until_human_approval(tmp_path):
    queue = tmp_path / "queue.json"
    output = tmp_path / "training.jsonl"
    record = add_candidate(queue, candidate())
    assert record["status"] == "pending"
    assert list_candidates(queue, "pending")[0]["id"] == record["id"]
    assert export_approved(queue, output) == 0
    assert output.read_text() == ""


def test_approval_requires_accuracy_verification(tmp_path):
    queue = tmp_path / "queue.json"
    item = candidate()
    item["quality_review"] = {}
    record = add_candidate(queue, item)
    with pytest.raises(ValueError, match="accuracy verification"):
        review_candidate(queue, record["id"], "approve", "reviewer")
    assert list_candidates(queue, "pending")


def test_approve_requires_reviewer_and_flagged_note(tmp_path):
    queue = tmp_path / "queue.json"
    item = candidate()
    item["quality_review"] = {}
    record = add_candidate(queue, item)
    with pytest.raises(ValueError, match="reviewer"):
        review_candidate(queue, record["id"], "approve", "")
    with pytest.raises(ValueError, match="accuracy verification"):
        review_candidate(queue, record["id"], "approve", "human-reviewer", "checked")


def test_reject_is_audited_and_cannot_be_reversed(tmp_path):
    queue = tmp_path / "queue.json"
    record = add_candidate(queue, candidate())
    rejected = review_candidate(queue, record["id"], "reject", "human-reviewer", "Not useful")
    assert rejected["status"] == "rejected"
    assert rejected["review"]["reviewer"] == "human-reviewer"
    with pytest.raises(ValueError, match="Only pending"):
        review_candidate(queue, record["id"], "approve", "human-reviewer")


def test_approved_export_contains_only_approved_consented_records(tmp_path):
    queue = tmp_path / "queue.json"
    output = tmp_path / "approved.jsonl"
    record = add_candidate(queue, candidate())
    approved = review_candidate(queue, record["id"], "approve", "human-reviewer")
    assert approved["status"] == "approved"
    assert export_approved(queue, output) == 1
    rows = [json.loads(line) for line in output.read_text().splitlines()]
    assert len(rows) == 1
    assert rows[0]["messages"] == record["messages"]


def test_duplicate_candidates_are_not_added_twice(tmp_path):
    queue = tmp_path / "queue.json"
    add_candidate(queue, candidate())
    with pytest.raises(ValueError, match="already exists"):
        add_candidate(queue, candidate())
    assert len(list_candidates(queue)) == 1


def test_rejected_quality_candidate_never_enters_pending(tmp_path):
    queue = tmp_path / "queue.json"
    unsafe = candidate(messages=[
        {"role": "user", "content": "What is this key?"},
        {"role": "assistant", "content": "Use this key sk-ABCDEFGHIJKLMNOPQRSTUVWXYZ123456."},
    ])
    record = add_candidate(queue, unsafe)
    assert record["status"] == "rejected"
    assert record["quality"]["decision"] == "reject"
    assert list_candidates(queue, "pending") == []


def test_queue_rejects_corrupt_or_unknown_schema(tmp_path):
    queue = tmp_path / "queue.json"
    queue.write_text('{"schema_version":"999","items":[]}')
    with pytest.raises(ValueError, match="schema"):
        list_candidates(queue)
