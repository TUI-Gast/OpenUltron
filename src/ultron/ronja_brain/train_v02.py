"""Command-line entry point for structured Ronja Brain V0.2 training."""

from __future__ import annotations

import argparse
import json

from .config import BrainConfig
from .data import load_prompt_response_jsonl, split_prompt_response_examples
from .trainer import train_prompt_response


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Train Ronja Brain V0.2 from JSONL prompt/response records."
    )
    parser.add_argument("--data", required=True, help="JSONL file with prompt and response fields")
    parser.add_argument("--output", default="artifacts/ronja-brain-v0.2")
    parser.add_argument("--steps", type=int, default=400)
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--learning-rate", type=float, default=3e-4)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--validation-fraction", type=float, default=0.2)
    parser.add_argument(
        "--objective", choices=["response-only", "all-tokens"], default="response-only"
    )
    args = parser.parse_args()
    examples = load_prompt_response_jsonl(args.data)
    train_rows, validation_rows = split_prompt_response_examples(
        examples, validation_fraction=args.validation_fraction, seed=args.seed
    )
    result = train_prompt_response(
        train_rows,
        validation_rows,
        args.output,
        steps=args.steps,
        batch_size=args.batch_size,
        learning_rate=args.learning_rate,
        seed=args.seed,
        config=BrainConfig(),
        mask_prompt=args.objective == "response-only",
    )
    print(json.dumps({
        "checkpoint": result["checkpoint"],
        "train_examples": len(train_rows),
        "validation_examples": len(validation_rows),
        "objective": args.objective,
        "final_metrics": result["history"][-1],
    }, indent=2))


if __name__ == "__main__":
    main()
