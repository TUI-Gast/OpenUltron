from __future__ import annotations

import json

import pytest

from scripts.gast_brain.train_lora import read_approved_jsonl


def write_jsonl(tmp_path, rows):
    path = tmp_path / "approved.jsonl"
    path.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")
    return path


def example(prompt="Explain photosynthesis.", answer="Plants use light to make sugars."):
    return {
        "messages": [
            {"role": "user", "content": prompt},
            {"role": "assistant", "content": answer},
        ],
        "source_model": "local-test-model",
    }


def test_reads_exported_gast_jsonl_and_deduplicates(tmp_path):
    path = write_jsonl(tmp_path, [example(), example()])
    rows, digest = read_approved_jsonl(path)
    assert rows == [{"prompt": "Explain photosynthesis.", "answer": "Plants use light to make sugars."}]
    assert len(digest) == 64


def test_rejects_wrong_message_roles(tmp_path):
    row = example()
    row["messages"][0]["role"] = "assistant"
    with pytest.raises(ValueError, match="user message followed"):
        read_approved_jsonl(write_jsonl(tmp_path, [row]))


def test_rejects_malformed_message_objects(tmp_path):
    row = {"messages": ["not an object", {"role": "assistant", "content": "A sufficiently long answer."}]}
    with pytest.raises(ValueError, match="each message must be an object"):
        read_approved_jsonl(write_jsonl(tmp_path, [row]))


@pytest.mark.parametrize("private_text", [
    "Contact me at learner@example.com",
    "Here is an API key: AIza123456789012345678901234",
])
def test_rejects_likely_private_data(tmp_path, private_text):
    with pytest.raises(ValueError, match="likely private data"):
        read_approved_jsonl(write_jsonl(tmp_path, [example(prompt=private_text)]))


def test_rejects_empty_dataset(tmp_path):
    path = tmp_path / "empty.jsonl"
    path.write_text("", encoding="utf-8")
    with pytest.raises(ValueError, match="No valid approved examples"):
        read_approved_jsonl(path)
