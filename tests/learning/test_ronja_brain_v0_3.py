"""Integrity tests for the curated V0.3 natural-language data and benchmark."""
import json
from pathlib import Path

import pytest

from ultron.ronja_brain.config import BrainConfig
from ultron.ronja_brain.data import PromptResponseDataset, load_prompt_response_jsonl
from ultron.ronja_brain.tokenizer import ByteTokenizer

ROOT = Path(__file__).resolve().parents[2]
TRAIN = ROOT / "data/ronja-brain/v0.3/train.jsonl"
BENCHMARK = ROOT / "data/ronja-brain/v0.3/benchmark.jsonl"


def read_benchmark():
    return [json.loads(line) for line in BENCHMARK.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_v03_datasets_are_varied_and_have_no_exact_prompt_or_response_overlap():
    training = load_prompt_response_jsonl(TRAIN)
    benchmark = read_benchmark()
    def norm(value):
        return " ".join(value.casefold().split())
    assert len(training) >= 30
    assert len(benchmark) >= 20
    assert len({norm(row["prompt"]) for row in training}).is_disjoint(
        {norm(row["prompt"]) for row in benchmark}
    )
    assert len({norm(row["response"]) for row in training}).is_disjoint(
        {norm(row["response"]) for row in benchmark}
    )
    assert len({row["category"] for row in benchmark}) >= 6
    assert len({row["id"] for row in benchmark}) == len(benchmark)


def test_all_v03_records_fit_the_unchanged_model_context():
    tokenizer = ByteTokenizer()
    config = BrainConfig()
    training = load_prompt_response_jsonl(TRAIN)
    benchmark = read_benchmark()
    PromptResponseDataset(training, tokenizer, config.block_size, mask_prompt=True)
    PromptResponseDataset(benchmark, tokenizer, config.block_size, mask_prompt=True)


def test_benchmark_schema_is_explicit_and_nonempty():
    required = {"id", "category", "prompt", "response"}
    for row in read_benchmark():
        assert set(row) == required
        assert all(isinstance(row[key], str) and row[key].strip() for key in required)
