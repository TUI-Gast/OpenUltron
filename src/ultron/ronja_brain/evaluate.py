"""Checkpoint evaluation and simple text generation."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import torch

from .config import BrainConfig
from .model import RonjaGPT
from .tokenizer import ByteTokenizer


def load_checkpoint(path: str, device: str = "cpu") -> tuple[RonjaGPT, dict]:
    # Checkpoints are locally generated trusted artifacts; weights_only avoids
    # arbitrary Python object deserialization.
    payload = torch.load(path, map_location=device, weights_only=True)
    if payload.get("format_version") != 1:
        raise ValueError("unsupported or invalid Ronja Brain checkpoint")
    config = BrainConfig.from_dict(payload["model_config"])
    model = RonjaGPT(config).to(device)
    model.load_state_dict(payload["model_state_dict"])
    model.eval()
    return model, payload.get("training", {})


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate a Ronja Brain checkpoint.")
    parser.add_argument("--checkpoint", required=True)
    parser.add_argument("--prompt", default="Ronja")
    parser.add_argument("--tokens", type=int, default=80)
    parser.add_argument("--device", default="cpu")
    args = parser.parse_args()
    model, training = load_checkpoint(args.checkpoint, args.device)
    tokenizer = ByteTokenizer()
    prompt = tokenizer.encode(args.prompt)
    if not prompt:
        prompt = [tokenizer.bos_id]
    input_ids = torch.tensor([prompt], dtype=torch.long, device=args.device)
    output = model.generate(input_ids, max_new_tokens=args.tokens)
    print(json.dumps({
        "training": training,
        "prompt": args.prompt,
        "generated_text": tokenizer.decode(output[0].tolist()),
        "note": "Generation is a smoke test, not proof of language competence.",
    }, indent=2))


if __name__ == "__main__":
    main()
