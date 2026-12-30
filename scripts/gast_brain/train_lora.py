#!/usr/bin/env python3
"""Offline, local-only LoRA trainer for Gast Brain.

The runner reads only the explicit JSONL file passed by the user. It never
downloads a base model, uploads data, or modifies an existing model checkpoint.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

MAX_EXAMPLES = 10_000
MAX_TEXT_CHARS = 12_000
SENSITIVE_PATTERNS = (
    re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b", re.I),
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b", re.I),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I),
    re.compile(r"\b(?:\+?\d[\d ()-]{7,}\d)\b"),
)


def contains_sensitive_text(value: str) -> bool:
    return any(pattern.search(value) for pattern in SENSITIVE_PATTERNS)


def read_training_jsonl(path: Path) -> tuple[list[dict[str, str]], str]:
    if not path.is_file():
        raise ValueError(f"Dataset file does not exist: {path}")
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    rows: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()

    for line_number, raw_line in enumerate(raw.decode("utf-8-sig").splitlines(), 1):
        if not raw_line.strip():
            continue
        try:
            item: Any = json.loads(raw_line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Line {line_number}: invalid JSON ({exc.msg}).") from exc

        messages = item.get("messages") if isinstance(item, dict) else None
        if not isinstance(messages, list) or len(messages) != 2:
            raise ValueError(f"Line {line_number}: expected exactly two messages (user, assistant).")
        if not all(isinstance(message, dict) for message in messages):
            raise ValueError(f"Line {line_number}: each message must be an object.")
        if messages[0].get("role") != "user" or messages[1].get("role") != "assistant":
            raise ValueError(f"Line {line_number}: expected user message followed by assistant message.")
        prompt = messages[0].get("content")
        answer = messages[1].get("content")
        if not isinstance(prompt, str) or not isinstance(answer, str):
            raise ValueError(f"Line {line_number}: message content must be text.")
        prompt, answer = prompt.strip(), answer.strip()
        if len(prompt) < 3 or len(answer) < 8:
            raise ValueError(f"Line {line_number}: prompt or answer is too short.")
        if len(prompt) > MAX_TEXT_CHARS or len(answer) > MAX_TEXT_CHARS:
            raise ValueError(f"Line {line_number}: text exceeds {MAX_TEXT_CHARS} characters.")
        if contains_sensitive_text(prompt) or contains_sensitive_text(answer):
            raise ValueError(f"Line {line_number}: likely private data or a secret detected; remove it before training.")
        key = (prompt, answer)
        if key in seen:
            continue
        seen.add(key)
        rows.append({"prompt": prompt, "answer": answer})
        if len(rows) > MAX_EXAMPLES:
            raise ValueError(f"Dataset exceeds the {MAX_EXAMPLES}-example safety limit.")

    if not rows:
        raise ValueError("No valid training examples were found.")
    return rows, digest


def read_approved_jsonl(path: Path) -> tuple[list[dict[str, str]], str]:
    """Backward-compatible alias used by the V0.2 tests and scripts."""
    return read_training_jsonl(path)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Train a new local Gast LoRA adapter from the worker's local batch.")
    parser.add_argument("--data", required=True, type=Path, help="Local Gast training JSONL file.")
    parser.add_argument("--model", required=True, type=Path, help="Existing local Hugging Face model directory; remote IDs are not accepted.")
    parser.add_argument("--output", required=True, type=Path, help="New output directory. It must not already exist.")
    parser.add_argument("--validate-only", action="store_true", help="Validate data and local paths without importing ML libraries.")
    parser.add_argument("--epochs", type=float, default=2.0)
    parser.add_argument("--learning-rate", type=float, default=2e-4)
    parser.add_argument("--max-length", type=int, default=1024)
    parser.add_argument("--batch-size", type=int, default=1)
    parser.add_argument("--gradient-accumulation", type=int, default=8)
    parser.add_argument("--rank", type=int, default=8, help="LoRA rank.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        model_path = args.model.expanduser().resolve(strict=True)
        data_path = args.data.expanduser().resolve(strict=True)
        output_path = args.output.expanduser().resolve()
        if not model_path.is_dir():
            raise ValueError("--model must be a local directory, not a remote model name.")
        if output_path.exists():
            raise ValueError("--output already exists. Choose a new versioned directory; existing checkpoints are never overwritten.")
        if output_path == data_path or data_path.is_relative_to(output_path):
            raise ValueError("Output directory must not contain or replace the dataset.")
        if args.epochs <= 0 or args.learning_rate <= 0 or args.max_length < 64:
            raise ValueError("epochs and learning rate must be positive; max length must be at least 64.")
        if args.batch_size < 1 or args.gradient_accumulation < 1 or args.rank < 1:
            raise ValueError("batch size, gradient accumulation, and LoRA rank must be positive.")

        examples, dataset_hash = read_training_jsonl(data_path)
        print(f"Validated {len(examples)} unique training examples.")
        print(f"Dataset SHA-256: {dataset_hash}")
        print(f"Local base model: {model_path}")
        print(f"New adapter destination: {output_path}")
        if args.validate_only:
            print("Validation only: no model was loaded and no files were written.")
            return 0

        try:
            import torch
            from peft import LoraConfig, TaskType, get_peft_model
            from transformers import (
                AutoModelForCausalLM,
                AutoTokenizer,
                Trainer,
                TrainingArguments,
            )
        except ImportError as exc:
            raise RuntimeError(
                "Training dependencies are missing. Install the optional 'gast-training' extra."
            ) from exc

        tokenizer = AutoTokenizer.from_pretrained(str(model_path), local_files_only=True, trust_remote_code=False)
        model = AutoModelForCausalLM.from_pretrained(
            str(model_path),
            local_files_only=True,
            trust_remote_code=False,
            torch_dtype="auto",
        )
        if tokenizer.pad_token is None:
            tokenizer.pad_token = tokenizer.eos_token
        model.config.use_cache = False

        candidate_suffixes = ("q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj")
        available = {name.rsplit(".", 1)[-1] for name, _ in model.named_modules()}
        target_modules = [name for name in candidate_suffixes if name in available]
        if not target_modules:
            raise RuntimeError("No supported transformer projection layers found; inspect this model before training.")

        model = get_peft_model(model, LoraConfig(
            task_type=TaskType.CAUSAL_LM,
            r=args.rank,
            lora_alpha=args.rank * 2,
            lora_dropout=0.05,
            target_modules=target_modules,
            bias="none",
        ))
        model.print_trainable_parameters()

        features: list[dict[str, list[int]]] = []
        for example in examples:
            messages = [
                {"role": "user", "content": example["prompt"]},
                {"role": "assistant", "content": example["answer"]},
            ]
            if getattr(tokenizer, "chat_template", None):
                prompt_ids = tokenizer.apply_chat_template(
                    messages[:1], tokenize=True, add_generation_prompt=True
                )
                full_ids = tokenizer.apply_chat_template(
                    messages, tokenize=True, add_generation_prompt=False
                )
            else:
                prompt_text = f"User: {example['prompt']}\nAssistant:"
                full_text = f"User: {example['prompt']}\nAssistant: {example['answer']}{tokenizer.eos_token or ''}"
                prompt_ids = tokenizer(prompt_text, add_special_tokens=True)["input_ids"]
                full_ids = tokenizer(full_text, add_special_tokens=True)["input_ids"]
            full_ids = full_ids[:args.max_length]
            prompt_length = min(len(prompt_ids), len(full_ids))
            labels = [-100] * prompt_length + full_ids[prompt_length:]
            if not any(label != -100 for label in labels):
                continue
            features.append({
                "input_ids": full_ids,
                "attention_mask": [1] * len(full_ids),
                "labels": labels,
            })
        if len(features) < 2:
            raise ValueError("Too few examples retain assistant tokens after truncation.")

        class TrainingRows(torch.utils.data.Dataset):
            def __len__(self) -> int:
                return len(features)
            def __getitem__(self, index: int) -> dict[str, list[int]]:
                return features[index]

        class AssistantOnlyCollator:
            def __call__(self, batch: list[dict[str, list[int]]]) -> dict[str, Any]:
                width = max(len(row["input_ids"]) for row in batch)
                input_ids = torch.full((len(batch), width), tokenizer.pad_token_id, dtype=torch.long)
                attention_mask = torch.zeros((len(batch), width), dtype=torch.long)
                labels = torch.full((len(batch), width), -100, dtype=torch.long)
                for index, row in enumerate(batch):
                    length = len(row["input_ids"])
                    input_ids[index, :length] = torch.tensor(row["input_ids"], dtype=torch.long)
                    attention_mask[index, :length] = 1
                    labels[index, :length] = torch.tensor(row["labels"], dtype=torch.long)
                return {"input_ids": input_ids, "attention_mask": attention_mask, "labels": labels}

        output_path.mkdir(parents=True, exist_ok=False)
        training_args = TrainingArguments(
            output_dir=str(output_path / "trainer-state"),
            num_train_epochs=args.epochs,
            learning_rate=args.learning_rate,
            per_device_train_batch_size=args.batch_size,
            gradient_accumulation_steps=args.gradient_accumulation,
            logging_steps=1,
            save_strategy="no",
            report_to="none",
            remove_unused_columns=False,
            fp16=bool(torch.cuda.is_available()),
        )
        trainer = Trainer(
            model=model,
            args=training_args,
            train_dataset=TrainingRows(),
            data_collator=AssistantOnlyCollator(),
        )
        trainer.train()
        model.save_pretrained(str(output_path / "adapter"))
        tokenizer.save_pretrained(str(output_path / "adapter"))
        manifest = {
            "name": "Gast Brain local LoRA adapter",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "base_model_local_path": str(model_path),
            "dataset_sha256": dataset_hash,
            "training_example_count": len(examples),
            "epochs": args.epochs,
            "learning_rate": args.learning_rate,
            "max_length": args.max_length,
            "lora_rank": args.rank,
            "target_modules": target_modules,
            "adapter_path": "adapter",
            "promotion_status": "not-evaluated",
            "notes": "Local adapter only. No base weights changed. Benchmark before any promotion.",
        }
        (output_path / "gast-run-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        print(f"Adapter saved to: {output_path / 'adapter'}")
        print("Promotion blocked by default: run the benchmark and review results before selecting this adapter.")
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
