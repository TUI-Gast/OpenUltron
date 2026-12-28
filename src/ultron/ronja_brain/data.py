"""Dataset utilities for legacy text and structured prompt/response training."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable

import torch
from torch.utils.data import Dataset

from .tokenizer import ByteTokenizer, EOS_ID, PAD_ID


class TextWindowDataset(Dataset):
    """Legacy V0.1 next-byte windows. Retained for controlled comparison."""

    def __init__(self, text: str, tokenizer: ByteTokenizer, block_size: int) -> None:
        if block_size < 2:
            raise ValueError("block_size must be at least 2")
        self.tokens = torch.tensor(tokenizer.encode(text), dtype=torch.long)
        self.block_size = block_size
        if len(self.tokens) < 3:
            raise ValueError("training text must contain at least 3 UTF-8 bytes")

    def __len__(self) -> int:
        return max(1, len(self.tokens) - self.block_size)

    def __getitem__(self, index: int) -> tuple[torch.Tensor, torch.Tensor]:
        start = min(index, len(self.tokens) - 2)
        chunk = self.tokens[start : start + self.block_size + 1]
        x, y = chunk[:-1], chunk[1:]
        if len(x) < self.block_size:
            padding = self.block_size - len(x)
            x = torch.cat((x, torch.full((padding,), PAD_ID, dtype=torch.long)))
            y = torch.cat((y, torch.full((padding,), -100, dtype=torch.long)))
        return x, y


def load_text(path: str | Path) -> str:
    text = Path(path).read_text(encoding="utf-8")
    if len(text.encode("utf-8")) < 3:
        raise ValueError("dataset file must contain at least 3 UTF-8 bytes")
    return text


def load_prompt_response_jsonl(path: str | Path) -> list[dict[str, str]]:
    """Load one independent {"prompt": ..., "response": ...} record per JSONL row."""
    examples: list[dict[str, str]] = []
    for line_number, raw in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not raw.strip():
            continue
        try:
            row = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError(f"invalid JSON on line {line_number}: {exc.msg}") from exc
        if not isinstance(row, dict):
            raise ValueError(f"line {line_number} must contain a JSON object")
        prompt, response = row.get("prompt"), row.get("response")
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError(f"line {line_number} has no non-empty string prompt")
        if not isinstance(response, str) or not response:
            raise ValueError(f"line {line_number} has no non-empty string response")
        examples.append({"prompt": prompt, "response": response})
    if len(examples) < 2:
        raise ValueError("at least two prompt/response examples are required")
    return examples


def split_prompt_response_examples(
    examples: list[dict[str, str]], validation_fraction: float = 0.2, seed: int = 42
) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """Shuffle and split whole records; no prompt or response can cross the split."""
    import random

    if len(examples) < 2 or not 0 < validation_fraction < 1:
        raise ValueError("need at least two examples and a validation fraction in (0, 1)")
    indices = list(range(len(examples)))
    random.Random(seed).shuffle(indices)
    validation_count = min(len(examples) - 1, max(1, round(len(examples) * validation_fraction)))
    validation_indices = set(indices[:validation_count])
    train = [row for i, row in enumerate(examples) if i not in validation_indices]
    validation = [row for i, row in enumerate(examples) if i in validation_indices]
    return train, validation


class PromptResponseDataset(Dataset):
    """Fixed-size examples with optional prompt-token loss masking.

    The first response byte is predicted from the final prompt byte. Prompt
    positions are ignored when mask_prompt=True; response bytes remain trained.
    Padding is appended after the example and excluded from the loss.
    """

    def __init__(
        self,
        examples: Iterable[dict[str, str]],
        tokenizer: ByteTokenizer,
        block_size: int,
        *,
        mask_prompt: bool = True,
    ) -> None:
        if block_size < 2:
            raise ValueError("block_size must be at least 2")
        self.rows: list[tuple[torch.Tensor, torch.Tensor]] = []
        self.block_size = block_size
        for index, row in enumerate(examples):
            prompt_ids = tokenizer.encode(row["prompt"])
            response_ids = tokenizer.encode(row["response"]) + [EOS_ID]
            tokens = prompt_ids + response_ids
            if len(prompt_ids) < 1 or len(tokens) < 2:
                raise ValueError(f"example {index} must have a prompt and response")
            if len(tokens) - 1 > block_size:
                raise ValueError(
                    f"example {index} needs {len(tokens) - 1} context positions; "
                    f"block_size is {block_size}"
                )
            x = torch.tensor(tokens[:-1], dtype=torch.long)
            y = torch.tensor(tokens[1:], dtype=torch.long)
            if mask_prompt:
                y[: len(prompt_ids) - 1] = -100
            padding = block_size - len(x)
            if padding:
                x = torch.cat((x, torch.full((padding,), PAD_ID, dtype=torch.long)))
                y = torch.cat((y, torch.full((padding,), -100, dtype=torch.long)))
            self.rows.append((x, y))
        if not self.rows:
            raise ValueError("prompt/response dataset cannot be empty")

    def __len__(self) -> int:
        return len(self.rows)

    def __getitem__(self, index: int) -> tuple[torch.Tensor, torch.Tensor]:
        return self.rows[index]
