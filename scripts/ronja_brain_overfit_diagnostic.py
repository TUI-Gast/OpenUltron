"""Small-set overfit diagnostic for Ronja Brain optimization.

Uses the existing tiny architecture and eight fixed examples. It sweeps learning
rates without increasing model size to test whether the model can memorize a
small, fixed prompt/response set.
"""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

import torch

from ultron.ronja_brain.config import BrainConfig
from ultron.ronja_brain.tokenizer import ByteTokenizer
from ultron.ronja_brain.trainer import train_prompt_response


def make_examples() -> list[dict[str, str]]:
    pairs = [(1, 1), (1, 4), (2, 3), (3, 5), (4, 4), (5, 2), (6, 3), (7, 1)]
    return [
        {
            "prompt": f"Question: What is {a} plus {b}? Answer:",
            "response": f" {a + b}." + chr(10),
        }
        for a, b in pairs
    ]


def score(model, examples, tokenizer):
    rows = []
    model.eval()
    for example in examples:
        prompt_ids = tokenizer.encode(example["prompt"])
        with torch.no_grad():
            output = model.generate(
                torch.tensor([prompt_ids], dtype=torch.long), max_new_tokens=8
            )[0].tolist()
        continuation = tokenizer.decode(output)[len(example["prompt"]):]
        actual = continuation.splitlines()[0].strip() if continuation.strip() else ""
        expected = example["response"].strip()
        rows.append({
            "prompt": example["prompt"],
            "expected": expected,
            "generated": continuation,
            "exact_match": actual == expected,
        })
    return rows


def main() -> None:
    examples = make_examples()
    config = BrainConfig(block_size=64, n_layer=1, n_head=2, n_embd=32, dropout=0.0)
    tokenizer = ByteTokenizer()
    results = {}
    with tempfile.TemporaryDirectory(prefix="ronja-brain-overfit-") as tmp:
        for learning_rate in (3e-4, 1e-3, 3e-3):
            run = train_prompt_response(
                examples,
                examples,
                str(Path(tmp) / str(learning_rate)),
                steps=1500,
                batch_size=8,
                learning_rate=learning_rate,
                seed=42,
                config=config,
                mask_prompt=True,
            )
            rows = score(run["model"], examples, tokenizer)
            results[str(learning_rate)] = {
                "learning_rate": learning_rate,
                "training_steps": 1500,
                "training_examples": len(examples),
                "exact_matches": sum(row["exact_match"] for row in rows),
                "exact_match_count": len(rows),
                "final_training_loss": run["history"][-1]["train_loss"],
                "examples": rows,
            }

    report = {
        "experiment": "Ronja Brain V0.2 eight-example memorization / learning-rate sweep",
        "model_config": config.to_dict(),
        "seed": 42,
        "same_examples_and_architecture_for_all_rates": True,
        "results": results,
        "interpretation": (
            "This isolates small-set memorization from held-out generalization. "
            "It is an optimization diagnostic, not a capability or intelligence benchmark."
        ),
    }
    out = Path("artifacts/ronja-brain-overfit")
    out.mkdir(parents=True, exist_ok=True)
    (out / "overfit.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
