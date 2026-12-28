"""Fast correctness tests for the standalone Ronja Brain V0.1 model."""

import pytest
import torch

from ultron.learning.ronja_brain.config import BrainConfig
from ultron.learning.ronja_brain.data import TextWindowDataset
from ultron.learning.ronja_brain.evaluate import load_checkpoint
from ultron.learning.ronja_brain.model import RonjaGPT
from ultron.learning.ronja_brain.tokenizer import ByteTokenizer
from ultron.learning.ronja_brain.trainer import train


def tiny_config() -> BrainConfig:
    return BrainConfig(block_size=16, n_layer=1, n_head=2, n_embd=16, dropout=0.0)


def test_byte_tokenizer_round_trip_unicode() -> None:
    tokenizer = ByteTokenizer()
    text = "Ronja — hej 世界"
    assert tokenizer.decode(tokenizer.encode(text)) == text


def test_causal_model_shapes_and_loss() -> None:
    model = RonjaGPT(tiny_config())
    x = torch.randint(0, 256, (2, 8))
    logits, loss = model(x, x)
    assert logits.shape == (2, 8, 259)
    assert loss is not None and torch.isfinite(loss)


def test_model_rejects_context_overflow() -> None:
    model = RonjaGPT(tiny_config())
    with pytest.raises(ValueError, match="block_size"):
        model(torch.ones((1, 17), dtype=torch.long))


def test_dataset_returns_shifted_fixed_windows() -> None:
    dataset = TextWindowDataset("abcdefghijklmnopqrstuvwxyz", ByteTokenizer(), 8)
    x, y = dataset[0]
    assert x.shape == y.shape == (8,)
    assert torch.equal(x[1:], y[:-1])


def test_tiny_training_writes_loadable_checkpoint(tmp_path) -> None:
    corpus = tmp_path / "tiny.txt"
    corpus.write_text(("Ronja learns language. " * 80), encoding="utf-8")
    result = train(
        str(corpus), str(tmp_path / "out"), steps=3, batch_size=2,
        config=tiny_config(), device_name="cpu",
    )
    checkpoint = tmp_path / "out" / "ronja-brain-v0.1.pt"
    assert checkpoint.exists()
    assert len(result["history"]) >= 1
    model, metadata = load_checkpoint(str(checkpoint))
    assert isinstance(model, RonjaGPT)
    assert metadata["initialization"] == "random"
    generated = model.generate(torch.tensor([[82, 111, 110, 106, 97]]), max_new_tokens=2)
    assert generated.shape == (1, 7)
