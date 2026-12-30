"""Tests for structured, answer-focused V0.2 data handling."""

import json

import pytest
import torch

from ultron.ronja_brain.config import BrainConfig
from ultron.ronja_brain.data import (
    PromptResponseDataset,
    load_prompt_response_jsonl,
    split_prompt_response_examples,
)
from ultron.ronja_brain.tokenizer import ByteTokenizer


def test_prompt_tokens_are_masked_but_response_tokens_are_trained():
    rows = [{"prompt": "Question:", "response": " hello"}]
    tokenizer = ByteTokenizer()
    dataset = PromptResponseDataset(rows, tokenizer, 32, mask_prompt=True)
    x, y = dataset[0]
    prompt_len = len(tokenizer.encode("Question:"))
    assert torch.all(y[: prompt_len - 1] == -100)
    assert y[prompt_len - 1].item() == ord(" ")
    assert y[len(rows[0]["prompt"] + rows[0]["response"]) - 1].item() == 257
    assert torch.all(y[len(rows[0]["prompt"] + rows[0]["response"]):] == -100)
    assert x.shape == y.shape == (32,)


def test_all_token_mode_keeps_prompt_targets():
    rows = [{"prompt": "Q:", "response": " A"}]
    dataset = PromptResponseDataset(rows, ByteTokenizer(), 8, mask_prompt=False)
    _, targets = dataset[0]
    assert torch.all(targets[:2] != -100)


def test_record_split_keeps_whole_examples_and_is_deterministic():
    rows = [{"prompt": f"Q{i}", "response": f"A{i}"} for i in range(10)]
    train, validation = split_prompt_response_examples(rows, seed=7)
    train_again, validation_again = split_prompt_response_examples(rows, seed=7)
    assert train == train_again
    assert validation == validation_again
    assert set(map(lambda r: r["prompt"], train)).isdisjoint(
        set(map(lambda r: r["prompt"], validation))
    )
    assert len(train) + len(validation) == len(rows)


def test_jsonl_loader_validates_records(tmp_path):
    path = tmp_path / "examples.jsonl"
    path.write_text(
        json.dumps({"prompt": "Q:", "response": " A"}) + "\n"
        + json.dumps({"prompt": "Q2:", "response": " B"}) + "\n",
        encoding="utf-8",
    )
    assert len(load_prompt_response_jsonl(path)) == 2
    path.write_text('{"prompt": "missing response"}\n', encoding="utf-8")
    with pytest.raises(ValueError, match="response"):
        load_prompt_response_jsonl(path)


def test_prompt_response_dataset_teaches_explicit_end_of_response():
    rows = [{"prompt": "Q:", "response": " A"}]
    _, targets = PromptResponseDataset(rows, ByteTokenizer(), 8)[0]
    assert targets[3].item() == 257


def test_prompt_response_dataset_rejects_context_overflow():
    rows = [{"prompt": "a prompt that is too long", "response": "answer"}]
    with pytest.raises(ValueError, match="block_size"):
        PromptResponseDataset(rows, ByteTokenizer(), 8)
