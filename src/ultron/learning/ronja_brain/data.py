"""Text dataset utilities for next-token language-model training."""

from __future__ import annotations

from pathlib import Path

import torch
from torch.utils.data import Dataset

from .tokenizer import ByteTokenizer


class TextWindowDataset(Dataset):
    def __init__(self, text: str, tokenizer: ByteTokenizer, block_size: int) -> None:
        if block_size < 2:
            raise ValueError("block_size must be at least 2")
        self.tokens = torch.tensor(tokenizer.encode(text), dtype=torch.long)
        self.block_size = block_size
        if len(self.tokens) < 3:
            raise ValueError("training text must contain at least 3 UTF-8 bytes")

    def __len__(self) -> int:
        return max(1, len(self.tokens) - 1 - self.block_size + 1)

    def __getitem__(self, index: int) -> tuple[torch.Tensor, torch.Tensor]:
        start = min(index, len(self.tokens) - 2)
        chunk = self.tokens[start : start + self.block_size + 1]
        x, y = chunk[:-1], chunk[1:]
        if len(x) < self.block_size:
            padding = self.block_size - len(x)
            x = torch.cat((x, torch.zeros(padding, dtype=torch.long)))
            y = torch.cat((y, torch.full((padding,), -100, dtype=torch.long)))
        return x, y


def load_text(path: str | Path) -> str:
    text = Path(path).read_text(encoding="utf-8")
    if len(text.encode("utf-8")) < 3:
        raise ValueError("dataset file must contain at least 3 UTF-8 bytes")
    return text
