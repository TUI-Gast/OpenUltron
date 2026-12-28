"""A deterministic UTF-8 byte tokenizer; no training or external files required."""

from __future__ import annotations

BOS_ID = 256
EOS_ID = 257
PAD_ID = 258


class ByteTokenizer:
    """Maps UTF-8 bytes directly to token IDs, preserving any Unicode text."""

    vocab_size = 259
    bos_id = BOS_ID
    eos_id = EOS_ID
    pad_id = PAD_ID

    def encode(self, text: str, *, add_bos: bool = False, add_eos: bool = False) -> list[int]:
        ids = list(text.encode("utf-8"))
        if add_bos:
            ids.insert(0, BOS_ID)
        if add_eos:
            ids.append(EOS_ID)
        return ids

    def decode(self, ids: list[int]) -> str:
        data = bytes(token for token in ids if 0 <= token <= 255)
        return data.decode("utf-8", errors="replace")
