"""Generation diagnostics with a genuinely separate held-out example set.

This experiment checks both byte-level loss and answer-specific behavior.
It is a diagnostic on synthetic arithmetic strings, not a reasoning benchmark.
"""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

import torch
from torch.utils.data import DataLoader

from ultron.ronja_brain.config import BrainConfig
from ultron.ronja_brain.data import TextWindowDataset
from ultron.ronja_brain.evaluate import load_checkpoint
from ultron.ronja_brain.model import RonjaGPT
from ultron.ronja_brain.tokenizer import ByteTokenizer
from ultron.ronja_brain.trainer import evaluate_loss, train


def score_examples(model, pairs, tokenizer, max_new_tokens=8):
    """Measure answer-only teacher-forced loss, first-byte rank, and greedy output."""
    results = []
    model.eval()
    for a, b in pairs:
        prompt = f"Question: What is {a} plus {b}? Answer:"
        expected = f" {a + b}."
        prompt_ids = tokenizer.encode(prompt)
        full_ids = prompt_ids + tokenizer.encode(expected)
        input_ids = torch.tensor([full_ids[:-1]], dtype=torch.long)
        targets = torch.tensor([full_ids[1:]], dtype=torch.long)
        answer_start = len(prompt_ids) - 1
        leading_space_bytes = len(expected) - len(expected.lstrip())
        content_target_index = len(prompt_ids) + leading_space_bytes
        content_logit_index = content_target_index - 1
        targets[:, :content_logit_index] = -100

        with torch.no_grad():
            logits, content_loss = model(input_ids, targets)
            content_logits = logits[0, content_logit_index]
            content_target = full_ids[content_target_index]
            content_rank = int((content_logits > content_logits[content_target]).sum().item()) + 1
            top_values, top_ids = torch.softmax(content_logits, dim=-1).topk(5)
            generated_ids = model.generate(
                torch.tensor([prompt_ids], dtype=torch.long),
                max_new_tokens=max_new_tokens,
            )[0].tolist()

        generated = tokenizer.decode(generated_ids)[len(prompt):]
        generated_first_line = generated.strip().splitlines()[0] if generated.strip() else ""
        results.append({
            "prompt": prompt,
            "expected_answer": expected,
            "generated_continuation": generated,
            "exact_answer_match": generated_first_line.strip() == expected.strip(),
            "answer_content_cross_entropy": float(content_loss.item()),
            "first_non_space_answer_byte_rank": content_rank,
            "first_non_space_answer_byte_top5": [
                {"byte": tokenizer.decode([int(token_id)]), "probability": float(probability)}
                for token_id, probability in zip(top_ids, top_values)
            ],
        })
    return results


def main() -> None:
    # Training and held-out examples are separate complete rows. The held-out
    # questions never enter the training file, avoiding the previous byte-split
    # boundary problem where test rows could partly leak into training.
    train_pairs = [(i, (i * 3) % 17 + 1) for i in range(1, 55)]
    held_out_pairs = [(91, 8), (73, 19), (64, 27), (88, 6), (57, 34), (96, 3)]
    train_text = "".join(
        f"Question: What is {a} plus {b}? Answer: {a + b}.\n"
        for a, b in train_pairs
    )

    config = BrainConfig(block_size=64, n_layer=1, n_head=2, n_embd=32, dropout=0.0)
    tokenizer = ByteTokenizer()
    internal_validation = train_text[int(len(train_text) * 0.9):]
    validation = TextWindowDataset(internal_validation, tokenizer, config.block_size)
    validation_loader = DataLoader(validation, batch_size=8)

    # train() resets the same seed, so this is the exact untrained starting point.
    torch.manual_seed(42)
    baseline = RonjaGPT(config)
    baseline_validation_loss = evaluate_loss(baseline, validation_loader, torch.device("cpu"))
    baseline_held_out = score_examples(baseline, held_out_pairs, tokenizer)

    with tempfile.TemporaryDirectory(prefix="ronja-brain-diagnostic-") as tmp:
        data_path = Path(tmp) / "train.txt"
        output_dir = Path(tmp) / "checkpoint"
        data_path.write_text(train_text, encoding="utf-8")
        training = train(
            str(data_path), str(output_dir), steps=60, batch_size=8,
            learning_rate=3e-4, seed=42, device_name="cpu", config=config,
        )
        trained, metadata = load_checkpoint(training["checkpoint"])
        trained_validation_loss = evaluate_loss(trained, validation_loader, torch.device("cpu"))
        trained_held_out = score_examples(trained, held_out_pairs, tokenizer)
        trained_seen_examples = score_examples(trained, train_pairs[:6], tokenizer)

        # Separate generation-path sanity check: can this same tiny architecture
        # learn and reproduce one repeated continuation when given enough updates?
        sanity_text = "Question: say hello. Answer: hello!\\n" * 80
        sanity_path = Path(tmp) / "generation-sanity.txt"
        sanity_path.write_text(sanity_text, encoding="utf-8")
        sanity_training = train(
            str(sanity_path), str(Path(tmp) / "sanity-checkpoint"),
            steps=1000, batch_size=8, learning_rate=3e-4,
            seed=42, device_name="cpu", config=config,
        )
        sanity_model, _ = load_checkpoint(sanity_training["checkpoint"])
        sanity_prompt = "Question: say hello. Answer:"
        sanity_expected = " hello!\\n"
        sanity_ids = tokenizer.encode(sanity_prompt)
        sanity_output = sanity_model.generate(
            torch.tensor([sanity_ids], dtype=torch.long), max_new_tokens=8
        )[0].tolist()
        sanity_generated = tokenizer.decode(sanity_output)[len(sanity_prompt):]
        sanity_match = sanity_generated == sanity_expected

        report = {
            "experiment": "generation diagnostic; synthetic arithmetic strings; CPU; seed 42",
            "training_steps": metadata["steps"],
            "training_examples": len(train_pairs),
            "held_out_examples": len(held_out_pairs),
            "held_out_excluded_from_training": True,
            "baseline_internal_validation_loss": baseline_validation_loss,
            "trained_internal_validation_loss": trained_validation_loss,
            "internal_validation_loss_change_percent": (
                (trained_validation_loss - baseline_validation_loss)
                / baseline_validation_loss * 100
            ),
            "baseline_held_out_answer_content_loss": sum(
                row["answer_content_cross_entropy"] for row in baseline_held_out
            ) / len(baseline_held_out),
            "trained_held_out_answer_content_loss": sum(
                row["answer_content_cross_entropy"] for row in trained_held_out
            ) / len(trained_held_out),
            "trained_held_out_exact_matches": sum(
                row["exact_answer_match"] for row in trained_held_out
            ),
            "trained_seen_example_exact_matches": sum(
                row["exact_answer_match"] for row in trained_seen_examples
            ),
            "generation_pipeline_sanity": {
                "training_steps": 1000,
                "training_examples": 80,
                "prompt": sanity_prompt,
                "expected_continuation": sanity_expected,
                "generated_continuation": sanity_generated,
                "exact_match": sanity_match,
            },
            "held_out_is_out_of_training_operand_range": True,
            "baseline_held_out_details": baseline_held_out,
            "trained_held_out_details": trained_held_out,
            "trained_seen_example_details": trained_seen_examples,
            "interpretation": (
                "The held-out rows are now completely excluded from training. "
                "Internal byte-level loss is not a measure of answer correctness. "
                "Answer-content loss, first non-space byte rank, and exact generated matches are "
                "reported separately. The held-out operands are outside the training "
                "operand range, so this is an out-of-distribution diagnostic, not a "
                "fair test of learned arithmetic. No assistant competence is implied."
            ),
        }
        report_dir = Path("artifacts/ronja-brain-experiment")
        report_dir.mkdir(parents=True, exist_ok=True)
        (report_dir / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report, indent=2))
        if not torch.isfinite(torch.tensor(trained_validation_loss)):
            raise RuntimeError("trained validation loss is not finite")
        if not sanity_match:
            raise RuntimeError("tiny repeated-text generation sanity check failed")


if __name__ == "__main__":
    main()
