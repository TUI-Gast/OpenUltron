"""Tests for LoRATrainer — LoRA/QLoRA fine-tuning from trace-derived SFT pairs."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from ultron.learning.training.lora import HAS_TORCH, LoRATrainer, LoRATrainingConfig

# ---------------------------------------------------------------------------
# Config tests (no torch required)
# ---------------------------------------------------------------------------


class TestLoRATrainingConfig:
    def test_default_config(self) -> None:
        """Verify default values of LoRATrainingConfig."""
        cfg = LoRATrainingConfig()

        # LoRA params
        assert cfg.lora_rank == 16
        assert cfg.lora_alpha == 32
        assert cfg.lora_dropout == 0.05
        assert cfg.target_modules == ["q_proj", "v_proj"]

        # Training params
        assert cfg.num_epochs == 3
        assert cfg.batch_size == 4
        assert cfg.learning_rate == 2e-5
        assert cfg.weight_decay == 0.01
        assert cfg.warmup_ratio == 0.1
        assert cfg.max_grad_norm == 1.0
        assert cfg.max_seq_length == 2048

        # QLoRA
        assert cfg.use_4bit is False

        # Output
        assert cfg.output_dir == "checkpoints/lora"
        assert cfg.save_every_n_epochs == 1

        # Memory
        assert cfg.gradient_checkpointing is True

    def test_custom_config(self) -> None:
        """Verify custom values are stored correctly."""
        cfg = LoRATrainingConfig(
            lora_rank=8,
            lora_alpha=16,
            lora_dropout=0.1,
            target_modules=["q_proj", "k_proj", "v_proj"],
            num_epochs=5,
            batch_size=8,
            learning_rate=1e-4,
            weight_decay=0.05,
            warmup_ratio=0.2,
            max_grad_norm=0.5,
            max_seq_length=4096,
            use_4bit=True,
            output_dir="/tmp/lora_test",
            save_every_n_epochs=2,
            gradient_checkpointing=False,
        )

        assert cfg.lora_rank == 8
        assert cfg.lora_alpha == 16
        assert cfg.lora_dropout == 0.1
        assert cfg.target_modules == ["q_proj", "k_proj", "v_proj"]
        assert cfg.num_epochs == 5
        assert cfg.batch_size == 8
        assert cfg.learning_rate == 1e-4
        assert cfg.weight_decay == 0.05
        assert cfg.warmup_ratio == 0.2
        assert cfg.max_grad_norm == 0.5
        assert cfg.max_seq_length == 4096
        assert cfg.use_4bit is True
        assert cfg.output_dir == "/tmp/lora_test"
        assert cfg.save_every_n_epochs == 2
        assert cfg.gradient_checkpointing is False

    def test_config_validates_lora_rank(self) -> None:
        """lora_rank=0 raises ValueError."""
        with pytest.raises(ValueError, match="lora_rank"):
            LoRATrainingConfig(lora_rank=0)

    def test_config_validates_num_epochs(self) -> None:
        """num_epochs=0 raises ValueError."""
        with pytest.raises(ValueError, match="num_epochs"):
            LoRATrainingConfig(num_epochs=0)


# ---------------------------------------------------------------------------
# Trainer tests (require torch)
# ---------------------------------------------------------------------------


class TestLoRATrainerNoTorch:
    def test_init_without_torch_raises(self) -> None:
        """If HAS_TORCH is False, constructing LoRATrainer raises ImportError."""
        if HAS_TORCH:
            pytest.skip("torch is installed; cannot test missing-torch path")

        cfg = LoRATrainingConfig()
        with pytest.raises(ImportError, match="torch"):
            LoRATrainer(cfg)


@pytest.mark.skipif(not HAS_TORCH, reason="torch not installed")
class TestLoRATrainerWithTorch:
    def test_prepare_dataset_from_pairs(self) -> None:
        """prepare_dataset converts SFT pairs to tokenized examples."""
        cfg = LoRATrainingConfig()
        trainer = LoRATrainer(cfg, model_name="Qwen/Qwen3-0.6B")

        pairs = [
            {
                "input": "What is 2+2?",
                "output": "4",
                "query_class": "math",
                "model": "qwen3:8b",
                "feedback": 0.9,
            },
            {
                "input": "Write hello world in Python",
                "output": "print('hello world')",
                "query_class": "code",
                "model": "qwen3:8b",
                "feedback": 0.85,
            },
        ]

        dataset = trainer.prepare_dataset(pairs)

        assert len(dataset) == 2
        for item in dataset:
            assert "input_ids" in item
            assert "attention_mask" in item
            assert "text" in item

    def test_train_empty_pairs_returns_skipped(self) -> None:
        """train() with empty pairs returns skipped status."""
        cfg = LoRATrainingConfig()
        trainer = LoRATrainer(cfg, model_name="Qwen/Qwen3-0.6B")

        result = trainer.train([])

        assert result["status"] == "skipped"
        assert "reason" in result


@pytest.mark.skipif(not HAS_TORCH, reason="torch not installed")
class TestLoRATrainStepMasking:
    """Regression for #521: _train_step must exclude padding from the loss labels.

    The pre-fix code passed ``labels=input_ids`` (the *same* tensor), so the loss
    counted every padded EOS position and an in-place mask would also corrupt
    ``input_ids``. ``_train_step`` must build a masked clone: ``-100`` wherever
    ``attention_mask == 0``, equal to ``input_ids`` elsewhere, leaving
    ``input_ids`` untouched.
    """

    def test_train_step_masks_padding_in_labels(self) -> None:
        import torch

        # Bypass __init__ (which loads a real model) and inject the minimal
        # attributes _train_step touches before the forward pass.
        trainer = LoRATrainer.__new__(LoRATrainer)
        trainer.device = "cpu"

        captured: dict = {}

        class _StopForward(Exception):
            pass

        def _capture_model(*, input_ids, attention_mask, labels):
            captured["labels"] = labels
            raise _StopForward  # stop before backward()/optimizer.step()

        trainer.model = _capture_model

        batch_items = [
            {
                "input_ids": torch.tensor([11, 12, 0, 0]),
                "attention_mask": torch.tensor([1, 1, 0, 0]),
            },
            {
                "input_ids": torch.tensor([13, 14, 15, 0]),
                "attention_mask": torch.tensor([1, 1, 1, 0]),
            },
        ]
        with pytest.raises(_StopForward):
            trainer._train_step(batch_items, optimizer=MagicMock())

        ids = torch.stack([b["input_ids"] for b in batch_items])
        mask = torch.stack([b["attention_mask"] for b in batch_items])
        labels = captured["labels"]

        assert (labels[mask == 0] == -100).all()  # padded -> ignored by loss
        assert (labels[mask == 1] == ids[mask == 1]).all()  # real -> unchanged
        assert (ids[mask == 0] != -100).all()  # input_ids not mutated in place


@pytest.mark.skipif(not HAS_TORCH, reason="torch not installed")
class TestAssistantOnlyLabels:
    def test_prepare_dataset_masks_prompt_tokens(self) -> None:
        trainer = LoRATrainer.__new__(LoRATrainer)
        trainer.config = LoRATrainingConfig(max_seq_length=64)
        trainer.tokenizer = _CharacterTokenizer()

        pair = {"input": "question", "output": "answer"}
        item = trainer.prepare_dataset([pair])[0]
        prompt_length = len(trainer._format_prompt(pair))

        assert (item["labels"][:prompt_length] == -100).all()
        assert (item["labels"][prompt_length:] != -100).any()

    def test_prepare_dataset_masks_token_spanning_prompt_answer_boundary(self) -> None:
        trainer = LoRATrainer.__new__(LoRATrainer)
        trainer.config = LoRATrainingConfig(max_seq_length=64)
        trainer.tokenizer = _BoundarySpanningTokenizer()

        pair = {"input": "question", "output": "answer"}
        item = trainer.prepare_dataset([pair])[0]
        prompt_length = len(trainer._format_prompt(pair))

        # The token beginning before the boundary contains both prompt and
        # answer characters, so it must be ignored rather than trained on.
        assert item["offset_mapping"][prompt_length - 1].tolist() == [
            prompt_length - 1, prompt_length + 1
        ]
        assert item["labels"][prompt_length - 1].item() == -100
        # The next token starts wholly inside the assistant answer and remains.
        assert item["labels"][prompt_length].item() != -100

    def test_prepare_dataset_explains_slow_tokenizer_offset_failure(self) -> None:
        trainer = LoRATrainer.__new__(LoRATrainer)
        trainer.config = LoRATrainingConfig(max_seq_length=64)
        trainer.tokenizer = _UnsupportedOffsetsTokenizer()

        with pytest.raises(ValueError, match="requires a fast tokenizer"):
            trainer.prepare_dataset([{"input": "question", "output": "answer"}])


class _BoundarySpanningTokenizer:
    pad_token = "<pad>"
    eos_token = "<eos>"

    def apply_chat_template(self, messages, *, tokenize, add_generation_prompt):
        prompt = f"USER:{messages[0]['content']}\\nASSISTANT:"
        if len(messages) == 1 or add_generation_prompt:
            return prompt
        return prompt + messages[1]["content"] + self.eos_token

    def __call__(
        self, text, *, truncation, max_length, padding=None,
        return_tensors=None, return_offsets_mapping=False,
    ):
        import torch

        boundary = len(f"USER:question\\nASSISTANT:")
        offsets = [(index, index + 1) for index in range(boundary - 1)]
        offsets.append((boundary - 1, boundary + 1))
        offsets.extend(
            (index, index + 1) for index in range(boundary + 1, len(text))
        )
        offsets = offsets[:max_length]
        ids = list(range(1, len(offsets) + 1))
        mask = [1] * len(ids)
        if padding == "max_length":
            pad = max_length - len(ids)
            ids += [0] * pad
            mask += [0] * pad
            offsets += [(0, 0)] * pad
        result = {
            "input_ids": torch.tensor([ids], dtype=torch.long),
            "attention_mask": torch.tensor([mask], dtype=torch.long),
        }
        if return_offsets_mapping:
            result["offset_mapping"] = torch.tensor([offsets], dtype=torch.long)
        return result


class _UnsupportedOffsetsTokenizer(_CharacterTokenizer):
    def __call__(self, *args, **kwargs):
        raise NotImplementedError("offset mapping is unavailable")


class _CharacterTokenizer:
    pad_token = "<pad>"
    eos_token = "<eos>"

    def apply_chat_template(self, messages, *, tokenize, add_generation_prompt):
        prompt = f"USER:{messages[0]['content']}\\nASSISTANT:"
        if len(messages) == 1 or add_generation_prompt:
            return prompt
        return prompt + messages[1]["content"] + self.eos_token

    def __call__(
        self, text, *, truncation, max_length, padding=None,
        return_tensors=None, return_offsets_mapping=False,
    ):
        import torch

        ids = [ord(char) for char in text][:max_length]
        mask = [1] * len(ids)
        offsets = [(index, index + 1) for index in range(len(ids))]
        if padding == "max_length":
            pad = max_length - len(ids)
            ids += [0] * pad
            mask += [0] * pad
            offsets += [(0, 0)] * pad
        result = {
            "input_ids": torch.tensor([ids], dtype=torch.long),
            "attention_mask": torch.tensor([mask], dtype=torch.long),
        }
        if return_offsets_mapping:
            result["offset_mapping"] = torch.tensor([offsets], dtype=torch.long)
        return result
