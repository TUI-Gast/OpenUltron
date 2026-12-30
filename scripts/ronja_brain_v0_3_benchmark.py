"""Reproducible V0.3 natural-language benchmark for Ronja Brain.

CPU CI trigger: rerun the isolated V0.3 evaluation after the workflow was installed on main.

The training pool and fixed benchmark are separate files. The benchmark is never
passed to the trainer. This measures a tiny randomly initialized model's current
instruction-pattern learning; it is not a general intelligence evaluation.
"""
from __future__ import annotations

import json
import random
from collections import defaultdict
from pathlib import Path

import torch

from ultron.ronja_brain.config import BrainConfig
from ultron.ronja_brain.data import (
    PromptResponseDataset,
    load_prompt_response_jsonl,
    split_prompt_response_examples,
)
from ultron.ronja_brain.model import RonjaGPT
from ultron.ronja_brain.tokenizer import ByteTokenizer
from ultron.ronja_brain.trainer import train_prompt_response

ROOT = Path(__file__).resolve().parents[1]
TRAIN_PATH = ROOT / "data/ronja-brain/v0.3/train.jsonl"
BENCHMARK_PATH = ROOT / "data/ronja-brain/v0.3/benchmark.jsonl"


def normalized(value: str) -> str:
    return " ".join(value.casefold().split())


def validate_separation(training: list[dict[str, str]], benchmark: list[dict[str, str]]) -> None:
    train_prompts = {normalized(row["prompt"]) for row in training}
    eval_prompts = {normalized(row["prompt"]) for row in benchmark}
    train_responses = {normalized(row["response"]) for row in training}
    eval_responses = {normalized(row["response"]) for row in benchmark}
    if train_prompts & eval_prompts:
        raise ValueError("benchmark contains a prompt duplicated in the training pool")
    if train_responses & eval_responses:
        raise ValueError("benchmark contains a response duplicated in the training pool")


def score(model: RonjaGPT, rows: list[dict[str, str]], tokenizer: ByteTokenizer) -> dict:
    model.eval()
    category_rows: dict[str, list[dict]] = defaultdict(list)
    all_rows = []
    for row in rows:
        dataset = PromptResponseDataset([row], tokenizer, model.config.block_size, mask_prompt=True)
        x, targets = dataset[0]
        with torch.no_grad():
            _, loss = model(x.unsqueeze(0), targets.unsqueeze(0))
            generated_ids = model.generate(
                torch.tensor([tokenizer.encode(row["prompt"])], dtype=torch.long),
                max_new_tokens=48,
            )[0].tolist()
        generated = tokenizer.decode(generated_ids)[len(row["prompt"]):].strip()
        expected = row["response"].strip()
        result = {
            "id": row["id"],
            "category": row["category"],
            "prompt": row["prompt"],
            "expected": expected,
            "generated": generated,
            "exact_match": normalized(generated) == normalized(expected),
            "response_loss": float(loss.item()) if loss is not None else None,
        }
        all_rows.append(result)
        category_rows[row["category"]].append(result)

    def aggregate(items: list[dict]) -> dict:
        return {
            "count": len(items),
            "exact_matches": sum(item["exact_match"] for item in items),
            "exact_match_rate": sum(item["exact_match"] for item in items) / len(items),
            "mean_response_loss": sum(item["response_loss"] for item in items) / len(items),
        }

    return {
        "overall": aggregate(all_rows),
        "by_category": {key: aggregate(value) for key, value in sorted(category_rows.items())},
        "examples": all_rows,
    }


def main() -> None:
    seed = 42
    steps = 160
    batch_size = 8
    learning_rate = 1e-3
    config = BrainConfig()  # V0.2 dimensions and context: no capacity increase.
    random.seed(seed)
    torch.manual_seed(seed)
    if hasattr(torch, "use_deterministic_algorithms"):
        torch.use_deterministic_algorithms(True)

    training_pool = load_prompt_response_jsonl(TRAIN_PATH)
    benchmark = [
        json.loads(line)
        for line in BENCHMARK_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if len(benchmark) < 12:
        raise ValueError("fixed benchmark must contain at least 12 examples")
    required = {"id", "category", "prompt", "response"}
    if any(not isinstance(row, dict) or set(row) != required for row in benchmark):
        raise ValueError("benchmark rows must contain exactly id, category, prompt, response")
    if len({row["id"] for row in benchmark}) != len(benchmark):
        raise ValueError("benchmark IDs must be unique")
    validate_separation(training_pool, benchmark)

    # Fail early with a clear message if any complete record exceeds the existing context.
    tokenizer = ByteTokenizer()
    PromptResponseDataset(training_pool, tokenizer, config.block_size, mask_prompt=True)
    PromptResponseDataset(benchmark, tokenizer, config.block_size, mask_prompt=True)
    train_rows, validation_rows = split_prompt_response_examples(
        training_pool, validation_fraction=0.2, seed=seed
    )

    torch.manual_seed(seed)
    baseline = RonjaGPT(config)
    baseline_metrics = score(baseline, benchmark, tokenizer)

    output = Path("artifacts/ronja-brain-v0.3")
    result = train_prompt_response(
        train_rows, validation_rows, str(output), steps=steps,
        batch_size=batch_size, learning_rate=learning_rate, seed=seed,
        config=config, mask_prompt=True,
    )
    trained_metrics = score(result["model"], benchmark, tokenizer)

    report = {
        "experiment": "Ronja Brain V0.3 curated natural-language benchmark",
        "seed": seed,
        "training": {
            "training_pool_examples": len(training_pool),
            "optimization_examples": len(train_rows),
            "internal_validation_examples": len(validation_rows),
            "steps": steps,
            "batch_size": batch_size,
            "learning_rate": learning_rate,
            "objective": "response_only",
            "model_config": config.to_dict(),
            "initialization": "random",
        },
        "benchmark": {
            "examples": len(benchmark),
            "categories": sorted({row["category"] for row in benchmark}),
            "excluded_from_training": True,
            "prompt_and_response_exact_overlap_check": "passed",
        },
        "baseline_untrained": baseline_metrics,
        "trained": trained_metrics,
        "interpretation": (
            "Exact match is strict and does not award partial credit. Response loss is "
            "teacher-forced and is not equivalent to generated-answer quality. This small, "
            "curated benchmark measures only these examples and categories. A result does "
            "not establish broad language ability, reasoning, safety, or production readiness. "
            "Model dimensions were held constant; capacity changes are not part of V0.3."
        ),
    }
    output.mkdir(parents=True, exist_ok=True)
    (output / "benchmark-report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
