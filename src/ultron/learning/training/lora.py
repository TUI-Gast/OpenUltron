"""LoRATrainer — fine-tune local models via LoRA/QLoRA from trace-derived SFT pairs.

All ``torch``, ``transformers``, and ``peft`` imports are guarded so the
module can be imported without GPU dependencies.  The :class:`LoRATrainingConfig`
dataclass works without any optional deps; :class:`LoRATrainer` raises
``ImportError`` at construction time when ``torch`` is unavailable.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

# Optional imports -----------------------------------------------------------
try:
    import torch

    HAS_TORCH = True
except ImportError:
    HAS_TORCH = False
    torch = None  # type: ignore[assignment]

try:
    from transformers import AutoModelForCausalLM, AutoTokenizer

    HAS_TRANSFORMERS = True
except ImportError:
    HAS_TRANSFORMERS = False
    AutoModelForCausalLM = None  # type: ignore[assignment,misc]
    AutoTokenizer = None  # type: ignore[assignment,misc]

try:
    from peft import LoraConfig, TaskType, get_peft_model

    HAS_PEFT = True
except ImportError:
    HAS_PEFT = False
    LoraConfig = None  # type: ignore[assignment,misc]
    TaskType = None  # type: ignore[assignment,misc]
    get_peft_model = None  # type: ignore[assignment,misc]


# ---------------------------------------------------------------------------
# Device selection (shared with orchestrator sft_trainer)
# ---------------------------------------------------------------------------


def _select_device(hint: Optional[str] = None) -> str:
    """Select the best available PyTorch device.

    Priority: explicit *hint* > cuda > mps > cpu.
    """
    if hint is not None:
        return hint
    if not HAS_TORCH or torch is None:
        return "cpu"
    if torch.cuda.is_available():
        return "cuda"
    if hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
        return "mps"
    return "cpu"


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------


@dataclass
class LoRATrainingConfig:
    """Configuration for LoRA / QLoRA fine-tuning."""

    # LoRA params
    lora_rank: int = 16
    lora_alpha: int = 32
    lora_dropout: float = 0.05
    target_modules: List[str] = field(default_factory=lambda: ["q_proj", "v_proj"])

    # Training params
    num_epochs: int = 3
    batch_size: int = 4
    learning_rate: float = 2e-5
    weight_decay: float = 0.01
    warmup_ratio: float = 0.1
    max_grad_norm: float = 1.0
    max_seq_length: int = 2048

    # QLoRA
    use_4bit: bool = False

    # Output
    output_dir: str = "checkpoints/lora"
    save_every_n_epochs: int = 1

    # Memory
    gradient_checkpointing: bool = True

    def __post_init__(self) -> None:
        if self.lora_rank < 1:
            raise ValueError(f"lora_rank must be >= 1, got {self.lora_rank}")
        if self.num_epochs < 1:
            raise ValueError(f"num_epochs must be >= 1, got {self.num_epochs}")


# ---------------------------------------------------------------------------
# Trainer
# ---------------------------------------------------------------------------


class LoRATrainer:
    """Fine-tune a local causal LM with LoRA (or QLoRA) adapters.

    Parameters
    ----------
    config:
        LoRA training configuration.
    model_name:
        HuggingFace model identifier or local path.
    device:
        PyTorch device string.  ``None`` auto-detects (cuda > mps > cpu).

    Raises
    ------
    ImportError
        If ``torch`` is not installed.
    """

    def __init__(
        self,
        config: LoRATrainingConfig,
        *,
        model_name: str = "Qwen/Qwen3-0.6B",
        device: Optional[str] = None,
    ) -> None:
        if not HAS_TORCH:
            raise ImportError(
                "torch is required for LoRATrainer. "
                "Install with: pip install torch transformers peft"
            )

        self.config = config
        self.model_name = model_name
        self.device = _select_device(device)
        self.tokenizer: Any = None
        self.model: Any = None

    # -- Public API ----------------------------------------------------------

    def prepare_dataset(self, pairs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Convert SFT pairs to tokenized examples.

        Each returned dict contains ``input_ids``, ``attention_mask``,
        and ``text`` (the raw formatted string before tokenization).

        Parameters
        ----------
        pairs:
            List of dicts with at least ``input`` and ``output`` keys,
            as produced by :class:`TrainingDataMiner.extract_sft_pairs`.
        """
        self._ensure_tokenizer()

        dataset: List[Dict[str, Any]] = []
        for pair in pairs:
            text = self._format_pair(pair)
            try:
                encoding = self.tokenizer(
                    text,
                    truncation=True,
                    max_length=self.config.max_seq_length,
                    padding="max_length",
                    return_tensors="pt",
                    return_offsets_mapping=True,
                )
            except NotImplementedError as exc:
                raise ValueError(
                    "Assistant-only training requires a fast tokenizer with offset mapping; "
                    "the configured tokenizer does not support return_offsets_mapping."
                ) from exc
            input_ids = encoding["input_ids"].squeeze(0)
            attention_mask = encoding["attention_mask"].squeeze(0)
            labels = input_ids.clone()
            prompt = self._format_prompt(pair)
            if not text.startswith(prompt):
                raise ValueError(
                    "The formatted assistant example must start with its user prompt; "
                    "cannot safely identify assistant-only training tokens."
                )
            try:
                offsets = encoding["offset_mapping"].squeeze(0)
            except (KeyError, AttributeError) as exc:
                raise ValueError(
                    "Assistant-only training requires a fast tokenizer with offset mapping."
                ) from exc
            prompt_boundary = len(prompt)
            # Mask every token that begins inside the prompt. A token spanning
            # the prompt/answer boundary is masked too, avoiding user-text loss.
            labels[offsets[:, 0] < prompt_boundary] = -100
            labels[attention_mask == 0] = -100
            if not bool((labels != -100).any()):
                raise ValueError(
                    "An SFT example has no assistant tokens after truncation; "
                    "increase max_seq_length or shorten the prompt."
                )
            dataset.append({
                "input_ids": input_ids,
                "attention_mask": attention_mask,
                "labels": labels,
                "text": text,
            })

        return dataset

    def train(
        self, pairs: List[Dict[str, Any]], *,
        validation_pairs: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """Run LoRA fine-tuning on the given SFT pairs.

        Parameters
        ----------
        pairs:
            List of dicts with at least ``input`` and ``output`` keys.

        Returns
        -------
        dict
            Training summary with keys: ``status``, ``epochs``,
            ``total_steps``, ``avg_loss``, ``adapter_path``,
            ``training_samples``.
        """
        if not pairs:
            return {"status": "skipped", "reason": "no training data"}

        started_at = time.perf_counter()
        dataset = self.prepare_dataset(pairs)
        validation_dataset = self.prepare_dataset(validation_pairs) if validation_pairs else []
        self._load_model()
        self._apply_lora()

        optimizer = torch.optim.AdamW(
            self.model.parameters(),
            lr=self.config.learning_rate,
            weight_decay=self.config.weight_decay,
        )

        steps_per_epoch = (len(dataset) + self.config.batch_size - 1) // self.config.batch_size
        total_schedule_steps = steps_per_epoch * self.config.num_epochs
        warmup_steps = int(total_schedule_steps * self.config.warmup_ratio)

        def lr_schedule(step: int) -> float:
            if warmup_steps and step < warmup_steps:
                return float(step + 1) / float(warmup_steps)
            decay_steps = max(1, total_schedule_steps - warmup_steps)
            return max(0.0, float(total_schedule_steps - step) / float(decay_steps))

        scheduler = torch.optim.lr_scheduler.LambdaLR(optimizer, lr_schedule)

        baseline_validation_loss = self._evaluate(validation_dataset) if validation_dataset else None
        total_steps = 0
        cumulative_loss = 0.0
        num_loss_steps = 0

        self.model.train()

        for epoch in range(self.config.num_epochs):
            epoch_loss = self._train_epoch(dataset, optimizer, scheduler=scheduler)
            steps_in_epoch = max(
                1, (len(dataset) + self.config.batch_size - 1) // self.config.batch_size
            )
            total_steps += steps_in_epoch
            cumulative_loss += epoch_loss * steps_in_epoch
            num_loss_steps += steps_in_epoch

            logger.info(
                "Epoch %d/%d  loss=%.4f",
                epoch + 1,
                self.config.num_epochs,
                epoch_loss,
            )

            if (epoch + 1) % self.config.save_every_n_epochs == 0:
                self._save_adapter(epoch + 1)

        avg_loss = cumulative_loss / num_loss_steps if num_loss_steps else 0.0
        validation_loss = self._evaluate(validation_dataset) if validation_dataset else None
        adapter_path = str(Path(self.config.output_dir) / "final")
        self._save_adapter_to(adapter_path)

        return {
            "status": "completed",
            "epochs": self.config.num_epochs,
            "total_steps": total_steps,
            "avg_loss": avg_loss,
            "adapter_path": adapter_path,
            "training_samples": len(pairs),
            "validation_samples": len(validation_pairs or []),
            "baseline_validation_loss": baseline_validation_loss,
            "validation_loss": validation_loss,
            "elapsed_seconds": round(time.perf_counter() - started_at, 3),
            "final_learning_rate": optimizer.param_groups[0]["lr"],
        }

    # -- Internal helpers ----------------------------------------------------

    def _ensure_tokenizer(self) -> None:
        """Lazily load the tokenizer."""
        if self.tokenizer is not None:
            return

        if not HAS_TRANSFORMERS:
            raise ImportError(
                "transformers is required for LoRATrainer. "
                "Install with: pip install transformers"
            )

        self.tokenizer = AutoTokenizer.from_pretrained(self.model_name)
        if self.tokenizer.pad_token is None:
            self.tokenizer.pad_token = self.tokenizer.eos_token

    def _load_model(self) -> None:
        """Load the base model for fine-tuning."""
        if self.model is not None:
            return

        if not HAS_TRANSFORMERS:
            raise ImportError(
                "transformers is required for LoRATrainer. "
                "Install with: pip install transformers"
            )

        self._ensure_tokenizer()

        model_kwargs: Dict[str, Any] = {"torch_dtype": torch.bfloat16}

        if self.config.use_4bit:
            try:
                from transformers import BitsAndBytesConfig

                model_kwargs["quantization_config"] = BitsAndBytesConfig(
                    load_in_4bit=True,
                    bnb_4bit_compute_dtype=torch.bfloat16,
                    bnb_4bit_use_double_quant=True,
                    bnb_4bit_quant_type="nf4",
                )
            except ImportError:
                logger.warning(
                    "bitsandbytes not installed; falling back to bf16 (QLoRA disabled)"
                )

        if self.device == "cuda" or self.device == "auto":
            model_kwargs["device_map"] = "auto"
        else:
            model_kwargs["device_map"] = {"": self.device}

        self.model = AutoModelForCausalLM.from_pretrained(
            self.model_name, **model_kwargs
        )

        if self.config.gradient_checkpointing and hasattr(
            self.model, "gradient_checkpointing_enable"
        ):
            self.model.gradient_checkpointing_enable(
                gradient_checkpointing_kwargs={"use_reentrant": False}
            )

    def _apply_lora(self) -> None:
        """Wrap the loaded model with LoRA adapters via peft."""
        if not HAS_PEFT:
            raise ImportError(
                "peft is required for LoRA training. Install with: pip install peft"
            )

        lora_config = LoraConfig(
            task_type=TaskType.CAUSAL_LM,
            r=self.config.lora_rank,
            lora_alpha=self.config.lora_alpha,
            lora_dropout=self.config.lora_dropout,
            target_modules=self.config.target_modules,
        )
        self.model = get_peft_model(self.model, lora_config)
        logger.info(
            "LoRA applied: rank=%d, alpha=%d, targets=%s",
            self.config.lora_rank,
            self.config.lora_alpha,
            self.config.target_modules,
        )

    def _format_prompt(self, pair: Dict[str, Any]) -> str:
        """Format the user turn and assistant generation prefix."""
        user_input = str(pair.get("input", ""))
        if self.tokenizer is not None and hasattr(self.tokenizer, "apply_chat_template"):
            try:
                return self.tokenizer.apply_chat_template(
                    [{"role": "user", "content": user_input}],
                    tokenize=False, add_generation_prompt=True,
                )
            except Exception as exc:
                logger.debug("Prompt chat template failed, using manual format: %s", exc)
        return f"<|user|>\n{user_input}\n<|assistant|>\n"

    def _format_pair(self, pair: Dict[str, Any]) -> str:
        """Format an SFT pair as a chat-style training string."""
        user_input = str(pair.get("input", ""))
        assistant_output = str(pair.get("output", ""))
        if self.tokenizer is not None and hasattr(self.tokenizer, "apply_chat_template"):
            try:
                messages = [
                    {"role": "user", "content": user_input},
                    {"role": "assistant", "content": assistant_output},
                ]
                return self.tokenizer.apply_chat_template(
                    messages, tokenize=False, add_generation_prompt=False
                )
            except Exception as exc:
                logger.debug("Auto chat template failed, using manual format: %s", exc)
        eos = getattr(self.tokenizer, "eos_token", "") if self.tokenizer is not None else ""
        return f"<|user|>\n{user_input}\n<|assistant|>\n{assistant_output}{eos or ''}"

    def _train_epoch(
        self,
        dataset: List[Dict[str, Any]],
        optimizer: Any,
        *,
        scheduler: Any = None,
    ) -> float:
        """Train one epoch over the dataset.  Returns average loss."""
        total_loss = 0.0
        num_batches = 0

        for i in range(0, len(dataset), self.config.batch_size):
            batch_items = dataset[i : i + self.config.batch_size]
            loss = self._train_step(batch_items, optimizer)
            if scheduler is not None:
                scheduler.step()
            total_loss += loss
            num_batches += 1

        return total_loss / num_batches if num_batches else 0.0

    def _train_step(
        self,
        batch_items: List[Dict[str, Any]],
        optimizer: Any,
    ) -> float:
        """Execute a single training step on a micro-batch."""
        input_ids = torch.stack([item["input_ids"] for item in batch_items]).to(
            self.device
        )
        attention_mask = torch.stack(
            [item["attention_mask"] for item in batch_items]
        ).to(self.device)

        # Exclude padding positions from the loss (-100 is the
        # cross-entropy ignore_index; pad_token == eos_token here).
        labels = torch.stack(
            [item.get("labels", item["input_ids"].clone()) for item in batch_items]
        ).to(self.device)
        labels[attention_mask == 0] = -100

        optimizer.zero_grad()
        outputs = self.model(
            input_ids=input_ids,
            attention_mask=attention_mask,
            labels=labels,
        )
        loss = outputs.loss
        loss.backward()
        torch.nn.utils.clip_grad_norm_(
            self.model.parameters(), self.config.max_grad_norm
        )
        optimizer.step()

        return loss.item()

    def _evaluate(self, dataset: List[Dict[str, Any]]) -> float:
        """Return token-weighted mean loss without updating model weights."""
        if not dataset:
            return 0.0
        was_training = self.model.training
        self.model.eval()
        weighted_loss = 0.0
        token_count = 0
        try:
            with torch.no_grad():
                for i in range(0, len(dataset), self.config.batch_size):
                    batch_items = dataset[i : i + self.config.batch_size]
                    input_ids = torch.stack(
                        [item["input_ids"] for item in batch_items]
                    ).to(self.device)
                    attention_mask = torch.stack(
                        [item["attention_mask"] for item in batch_items]
                    ).to(self.device)
                    labels = torch.stack(
                        [item.get("labels", item["input_ids"]) for item in batch_items]
                    ).to(self.device)
                    labels[attention_mask == 0] = -100
                    valid_tokens = int((labels[:, 1:] != -100).sum().item())
                    if not valid_tokens:
                        continue
                    outputs = self.model(
                        input_ids=input_ids,
                        attention_mask=attention_mask,
                        labels=labels,
                    )
                    weighted_loss += float(outputs.loss.item()) * valid_tokens
                    token_count += valid_tokens
        finally:
            if was_training:
                self.model.train()
        return weighted_loss / token_count if token_count else 0.0

    def _save_adapter(self, epoch: int) -> None:
        """Save adapter checkpoint for the given epoch."""
        path = str(Path(self.config.output_dir) / f"epoch_{epoch}")
        self._save_adapter_to(path)

    def _save_adapter_to(self, path: str) -> None:
        """Save the LoRA adapter (and tokenizer) to *path*."""
        out = Path(path)
        out.mkdir(parents=True, exist_ok=True)

        if self.model is not None:
            self.model.save_pretrained(path)
        if self.tokenizer is not None:
            self.tokenizer.save_pretrained(path)

        logger.info("Adapter saved to %s", path)


__all__ = [
    "HAS_TORCH",
    "LoRATrainer",
    "LoRATrainingConfig",
]
