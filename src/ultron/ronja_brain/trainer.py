"""Reproducible CPU/GPU training entry point for Ronja Brain V0.1."""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

import torch
from torch.utils.data import DataLoader

from .config import BrainConfig
from .data import TextWindowDataset, load_text
from .model import RonjaGPT
from .tokenizer import ByteTokenizer


def evaluate_loss(model: RonjaGPT, loader: DataLoader, device: torch.device) -> float:
    model.eval()
    weighted_loss = 0.0
    valid_tokens = 0
    with torch.no_grad():
        for x, y in loader:
            targets = y.to(device)
            _, loss = model(x.to(device), targets)
            count = int((targets != -100).sum().item())
            if loss is not None and count:
                weighted_loss += float(loss.item()) * count
                valid_tokens += count
    model.train()
    return weighted_loss / valid_tokens if valid_tokens else float("inf")


def train(
    dataset_path: str,
    output_dir: str,
    *,
    steps: int = 200,
    batch_size: int = 16,
    learning_rate: float = 3e-4,
    seed: int = 42,
    device_name: str = "auto",
    config: BrainConfig | None = None,
) -> dict:
    if steps < 1 or batch_size < 1 or learning_rate <= 0:
        raise ValueError("steps, batch_size, and learning_rate must be positive")
    random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)
    device = torch.device(
        "cuda" if device_name == "auto" and torch.cuda.is_available()
        else "cpu" if device_name == "auto" else device_name
    )
    config = config or BrainConfig()
    tokenizer = ByteTokenizer()
    text = load_text(dataset_path)
    # Split the raw corpus before windowing. Randomly splitting overlapping
    # windows would leak near-identical passages into validation.
    split_at = int(len(text) * 0.9)
    if split_at <= config.block_size or len(text) - split_at <= config.block_size:
        raise ValueError(
            "dataset must be longer than 2 * block_size bytes for a separate validation split"
        )
    train_set = TextWindowDataset(text[:split_at], tokenizer, config.block_size)
    val_set = TextWindowDataset(text[split_at:], tokenizer, config.block_size)
    train_loader = DataLoader(train_set, batch_size=batch_size, shuffle=True)
    val_loader = DataLoader(val_set, batch_size=batch_size)
    model = RonjaGPT(config).to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=learning_rate)
    history: list[dict] = []
    iterator = iter(train_loader)
    for step in range(1, steps + 1):
        try:
            x, y = next(iterator)
        except StopIteration:
            iterator = iter(train_loader)
            x, y = next(iterator)
        x, y = x.to(device), y.to(device)
        model.train()
        _, loss = model(x, y)
        if loss is None:
            raise RuntimeError("model did not return a training loss")
        optimizer.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        optimizer.step()
        if step == 1 or step % max(1, steps // 10) == 0 or step == steps:
            val_loss = evaluate_loss(model, val_loader, device)
            history.append({"step": step, "train_loss": float(loss.item()), "val_loss": val_loss})
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    checkpoint = {
        "format_version": 1,
        "model_config": config.to_dict(),
        "model_state_dict": model.cpu().state_dict(),
        "training": {
            "steps": steps, "seed": seed, "learning_rate": learning_rate,
            "batch_size": batch_size, "device": str(device), "history": history,
            "initialization": "random",
        },
    }
    torch.save(checkpoint, output / "ronja-brain-v0.1.pt")
    (output / "training-metrics.json").write_text(
        json.dumps(history, indent=2), encoding="utf-8"
    )
    return {"checkpoint": str(output / "ronja-brain-v0.1.pt"), "history": history}


def main() -> None:
    parser = argparse.ArgumentParser(description="Train Ronja Brain V0.1 from random weights.")
    parser.add_argument("--data", required=True, help="UTF-8 plain-text training corpus")
    parser.add_argument("--output", default="artifacts/ronja-brain-v0.1")
    parser.add_argument("--steps", type=int, default=200)
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--learning-rate", type=float, default=3e-4)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--device", default="auto", choices=["auto", "cpu", "cuda"])
    args = parser.parse_args()
    result = train(
        args.data, args.output, steps=args.steps, batch_size=args.batch_size,
        learning_rate=args.learning_rate, seed=args.seed, device_name=args.device,
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()


def train_prompt_response(
    train_examples: list[dict[str, str]],
    validation_examples: list[dict[str, str]],
    output_dir: str,
    *,
    steps: int = 200,
    batch_size: int = 8,
    learning_rate: float = 3e-4,
    seed: int = 42,
    config: BrainConfig | None = None,
    mask_prompt: bool = True,
) -> dict:
    """Train on independent prompt/response records with a selectable loss mask."""
    from .data import PromptResponseDataset

    if steps < 1 or batch_size < 1 or learning_rate <= 0:
        raise ValueError("steps, batch_size, and learning_rate must be positive")
    random.seed(seed)
    torch.manual_seed(seed)
    config = config or BrainConfig()
    tokenizer = ByteTokenizer()
    train_set = PromptResponseDataset(
        train_examples, tokenizer, config.block_size, mask_prompt=mask_prompt
    )
    val_set = PromptResponseDataset(
        validation_examples, tokenizer, config.block_size, mask_prompt=mask_prompt
    )
    train_loader = DataLoader(train_set, batch_size=batch_size, shuffle=True)
    val_loader = DataLoader(val_set, batch_size=batch_size)
    model = RonjaGPT(config)
    optimizer = torch.optim.AdamW(model.parameters(), lr=learning_rate)
    history: list[dict] = []
    iterator = iter(train_loader)
    for step in range(1, steps + 1):
        try:
            x, y = next(iterator)
        except StopIteration:
            iterator = iter(train_loader)
            x, y = next(iterator)
        model.train()
        _, loss = model(x, y)
        if loss is None or not torch.isfinite(loss):
            raise RuntimeError("model returned an invalid training loss")
        optimizer.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        optimizer.step()
        if step == 1 or step % max(1, steps // 10) == 0 or step == steps:
            val_loss = evaluate_loss(model, val_loader, torch.device("cpu"))
            history.append({
                "step": step,
                "train_loss": float(loss.item()),
                "validation_loss": val_loss,
            })
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    checkpoint_path = output / "ronja-brain-v0.2.pt"
    torch.save({
        "format_version": 2,
        "model_config": config.to_dict(),
        "model_state_dict": model.state_dict(),
        "training": {
            "steps": steps, "seed": seed, "learning_rate": learning_rate,
            "batch_size": batch_size, "initialization": "random",
            "objective": "response_only" if mask_prompt else "all_tokens",
            "train_examples": len(train_examples),
            "validation_examples": len(validation_examples),
            "history": history,
        },
    }, checkpoint_path)
    (output / "training-metrics.json").write_text(
        json.dumps(history, indent=2), encoding="utf-8"
    )
    return {"checkpoint": str(checkpoint_path), "history": history, "model": model}
