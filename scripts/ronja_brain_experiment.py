"""Reproducible tiny-corpus baseline comparison for Ronja Brain V0.1.

This is a pipeline experiment, not a capability benchmark. The synthetic corpus
is deliberately small and the generated continuations require human review.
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


def main() -> None:
    # Entirely synthetic arithmetic examples; no external or personal data.
    train_rows = [
        f"Question: What is {a} plus {b}? Answer: {a + b}.\n"
        for a, b in ((i, (i * 3) % 17 + 1) for i in range(1, 55))
    ]
    held_out = [(91, 8), (73, 19), (64, 27), (88, 6), (57, 34), (96, 3)]
    held_out_rows = [
        f"Question: What is {a} plus {b}? Answer: {a + b}.\n"
        for a, b in held_out
    ]
    corpus = "".join(train_rows + held_out_rows)
    split_at = int(len(corpus) * 0.9)
    validation_text = corpus[split_at:]

    config = BrainConfig(block_size=64, n_layer=1, n_head=2, n_embd=32, dropout=0.0)
    tokenizer = ByteTokenizer()
    validation = TextWindowDataset(validation_text, tokenizer, config.block_size)
    validation_loader = DataLoader(validation, batch_size=8)

    # Match the trainer's seed so the baseline has the exact initial weights
    # from which the trained model starts.
    torch.manual_seed(42)
    baseline = RonjaGPT(config)
    baseline_loss = evaluate_loss(baseline, validation_loader, torch.device("cpu"))

    with tempfile.TemporaryDirectory(prefix="ronja-brain-exp-") as tmp:
        data_path = Path(tmp) / "synthetic.txt"
        output_dir = Path(tmp) / "artifacts"
        data_path.write_text(corpus, encoding="utf-8")
        result = train(
            str(data_path), str(output_dir), steps=60, batch_size=8,
            learning_rate=3e-4, seed=42, device_name="cpu", config=config,
        )
        trained, metadata = load_checkpoint(result["checkpoint"])
        trained_loss = evaluate_loss(trained, validation_loader, torch.device("cpu"))

        generations = []
        for a, b in held_out:
            prompt = f"Question: What is {a} plus {b}? Answer:"
            input_ids = torch.tensor([tokenizer.encode(prompt)], dtype=torch.long)
            continuation = trained.generate(input_ids, max_new_tokens=8)
            generated = tokenizer.decode(continuation[0].tolist())[len(prompt):]
            generations.append({
                "prompt": prompt,
                "expected_answer": f" {a + b}.",
                "generated_continuation": generated,
            })

        report = {
            "experiment": "synthetic held-out arithmetic pattern; CPU; seed 42",
            "training_steps": metadata["steps"],
            "training_examples": len(train_rows),
            "held_out_examples": len(held_out),
            "baseline_held_out_cross_entropy": baseline_loss,
            "trained_held_out_cross_entropy": trained_loss,
            "relative_held_out_loss_change_percent": (
                (trained_loss - baseline_loss) / baseline_loss * 100
            ),
            "held_out_generations": generations,
            "interpretation": (
                "Lower held-out cross-entropy indicates better next-byte prediction "
                "on this tiny synthetic distribution only. It does not establish "
                "general reasoning, instruction following, or assistant quality. "
                "Generated answers require human review."
            ),
        }
        report_dir = Path("artifacts/ronja-brain-experiment")
        report_dir.mkdir(parents=True, exist_ok=True)
        (report_dir / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(json.dumps(report, indent=2))
        if not torch.isfinite(torch.tensor(trained_loss)):
            raise RuntimeError("trained held-out loss is not finite")


if __name__ == "__main__":
    main()
