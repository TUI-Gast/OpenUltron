"""Controlled V0.2 comparison: all-token vs response-only loss.

Both runs use identical record-level splits, model dimensions, seed, optimizer,
steps, and batches. This is a small pipeline diagnostic, not an intelligence test.
"""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

import torch
from torch.utils.data import DataLoader

from ultron.ronja_brain.config import BrainConfig
from ultron.ronja_brain.data import (
    PromptResponseDataset,
    split_prompt_response_examples,
)
from ultron.ronja_brain.tokenizer import ByteTokenizer
from ultron.ronja_brain.trainer import evaluate_loss, train_prompt_response


def make_examples() -> list[dict[str, str]]:
    return [
        {
            "prompt": f"Question: What is {a} plus {b}? Answer:",
            "response": f" {a + b}.\n",
        }
        for a in range(1, 9)
        for b in range(1, 9)
    ]


def score_generation(model, examples, tokenizer):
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
    train_rows, validation_rows = split_prompt_response_examples(
        examples, validation_fraction=0.2, seed=42
    )
    config = BrainConfig(block_size=64, n_layer=1, n_head=2, n_embd=32, dropout=0.0)
    tokenizer = ByteTokenizer()
    response_validation = DataLoader(
        PromptResponseDataset(validation_rows, tokenizer, config.block_size, mask_prompt=True),
        batch_size=8,
    )
    results = {}
    with tempfile.TemporaryDirectory(prefix="ronja-brain-v02-") as tmp:
        for label, mask_prompt in (
            ("all_tokens", False),
            ("response_only", True),
        ):
            run = train_prompt_response(
                train_rows,
                validation_rows,
                str(Path(tmp) / label),
                steps=2000,
                batch_size=8,
                learning_rate=3e-4,
                seed=42,
                config=config,
                mask_prompt=mask_prompt,
            )
            model = run["model"]
            # Both models are evaluated on exactly the response-token positions.
            response_loss = evaluate_loss(
                model, response_validation, torch.device("cpu")
            )
            generated = score_generation(model, validation_rows, tokenizer)
            train_generated = score_generation(model, train_rows, tokenizer)
            results[label] = {
                "objective": label,
                "train_records": len(train_rows),
                "validation_records": len(validation_rows),
                "training_steps": 2000,
                "response_only_validation_loss": response_loss,
                "validation_exact_matches": sum(row["exact_match"] for row in generated),
                "validation_exact_match_count": len(generated),
                "training_exact_matches": sum(row["exact_match"] for row in train_generated),
                "training_exact_match_count": len(train_generated),
                "training_examples": train_generated,
                "validation_examples": generated,
                "final_training_loss": run["history"][-1]["train_loss"],
            }

    report = {
        "experiment": "Ronja Brain V0.2 controlled objective comparison",
        "model_config": config.to_dict(),
        "seed": 42,
        "split_method": "shuffled complete prompt/response records before tokenization",
        "train_records": len(train_rows),
        "validation_records": len(validation_rows),
        "same_split_and_model_settings": True,
        "results": results,
        "interpretation": (
            "Compare response-only validation loss and exact generated answers. "
            "The dataset is synthetic and small; this experiment checks the data "
            "pipeline and objective, not broad language competence or arithmetic reasoning."
        ),
    }
    out = Path("artifacts/ronja-brain-v0.2")
    out.mkdir(parents=True, exist_ok=True)
    (out / "comparison.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
