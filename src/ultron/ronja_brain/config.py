"""Small, explicit configuration for the first Ronja Brain model."""

from dataclasses import asdict, dataclass


@dataclass
class BrainConfig:
    vocab_size: int = 259
    block_size: int = 128
    n_layer: int = 2
    n_head: int = 2
    n_embd: int = 64
    dropout: float = 0.1

    def __post_init__(self) -> None:
        if self.vocab_size < 259:
            raise ValueError("vocab_size must include all 256 byte values and 3 special tokens")
        if self.block_size < 2:
            raise ValueError("block_size must be at least 2")
        if self.n_layer < 1 or self.n_head < 1 or self.n_embd < 1:
            raise ValueError("layer, head, and embedding dimensions must be positive")
        if self.n_embd % self.n_head:
            raise ValueError("n_embd must be divisible by n_head")
        if not 0 <= self.dropout < 1:
            raise ValueError("dropout must be in [0, 1)")

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, values: dict) -> "BrainConfig":
        return cls(**values)
