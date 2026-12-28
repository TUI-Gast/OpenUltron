"""Unified, measurable supervised fine-tuning pipeline.

This module prepares and validates examples, creates a deterministic holdout,
and delegates model updates to the existing SFTTrainer/LoRATrainer stack.
It deliberately does not collect conversations or traces automatically.
"""

from __future__ import annotations

import random
from typing import Any, Callable, Dict, List, Optional

from ultron.core.config import SFTConfig
from ultron.learning.intelligence.sft_trainer import SFTTrainer


class TrainingPipeline:
    """Prepare a curated SFT dataset and run a reproducible training job.

    Pairs must be explicitly supplied by the caller. Trace collection and
    user-consent policy remain outside this class; this prevents a training run
    from silently turning ordinary conversations into training data.
    """

    def __init__(
        self,
        config: Optional[SFTConfig] = None,
        *,
        validation_fraction: float = 0.2,
        seed: int = 42,
        min_quality: float = 0.7,
        trainer_factory: Optional[Callable[[SFTConfig], Any]] = None,
    ) -> None:
        if not 0.0 <= validation_fraction < 1.0:
            raise ValueError("validation_fraction must be in [0, 1)")
        if not 0.0 <= min_quality <= 1.0:
            raise ValueError("min_quality must be in [0, 1]")
        self.config = config or SFTConfig()
        self.validation_fraction = validation_fraction
        self.seed = seed
        self.min_quality = min_quality
        self._trainer_factory = trainer_factory or SFTTrainer

    def prepare_pairs(self, pairs: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Validate, normalize, quality-filter, and deduplicate SFT pairs."""
        accepted: List[Dict[str, Any]] = []
        seen: set[tuple[str, str]] = set()
        invalid = 0
        low_quality = 0
        duplicates = 0

        for pair in pairs:
            if not isinstance(pair, dict):
                invalid += 1
                continue
            user_input = pair.get("input")
            assistant_output = pair.get("output")
            if not isinstance(user_input, str) or not isinstance(assistant_output, str):
                invalid += 1
                continue
            user_input = user_input.strip()
            assistant_output = assistant_output.strip()
            if not user_input or not assistant_output:
                invalid += 1
                continue

            score = pair.get("feedback")
            if score is not None:
                try:
                    score = float(score)
                except (TypeError, ValueError):
                    invalid += 1
                    continue
                if not 0.0 <= score <= 1.0:
                    invalid += 1
                    continue
                if score < self.min_quality:
                    low_quality += 1
                    continue

            key = (user_input, assistant_output)
            if key in seen:
                duplicates += 1
                continue
            seen.add(key)
            cleaned = dict(pair)
            cleaned["input"] = user_input
            cleaned["output"] = assistant_output
            if score is not None:
                cleaned["feedback"] = score
            accepted.append(cleaned)

        scores = [p["feedback"] for p in accepted if p.get("feedback") is not None]
        return {
            "pairs": accepted,
            "input_pairs": len(pairs),
            "accepted_pairs": len(accepted),
            "invalid_pairs": invalid,
            "low_quality_pairs": low_quality,
            "duplicate_pairs": duplicates,
            "mean_feedback": sum(scores) / len(scores) if scores else None,
        }

    def split_pairs(
        self, pairs: List[Dict[str, Any]]
    ) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """Create a deterministic holdout while preserving the min-pair floor."""
        shuffled = list(pairs)
        random.Random(self.seed).shuffle(shuffled)
        minimum = max(1, int(self.config.min_pairs))
        if self.validation_fraction == 0 or len(shuffled) < minimum + 2:
            return shuffled, []
        validation_count = max(1, round(len(shuffled) * self.validation_fraction))
        validation_count = min(validation_count, len(shuffled) - minimum)
        if validation_count < 1:
            return shuffled, []
        return shuffled[validation_count:], shuffled[:validation_count]

    def run(self, pairs: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Run SFT and return dataset, split, and trainer metrics."""
        prepared = self.prepare_pairs(pairs)
        clean_pairs = prepared.pop("pairs")
        if len(clean_pairs) < self.config.min_pairs:
            return {
                "status": "skipped",
                "reason": (
                    f"only {len(clean_pairs)} valid pairs, "
                    f"min_pairs={self.config.min_pairs}"
                ),
                "dataset": prepared,
            }

        train_pairs, validation_pairs = self.split_pairs(clean_pairs)
        trainer = self._trainer_factory(self.config)
        training_result = trainer.train_on_pairs(
            train_pairs, validation_pairs=validation_pairs
        )
        return {
            "status": training_result.get("status", "unknown"),
            "dataset": prepared,
            "split": {
                "seed": self.seed,
                "training_samples": len(train_pairs),
                "validation_samples": len(validation_pairs),
                "validation_fraction_actual": (
                    len(validation_pairs) / len(clean_pairs) if clean_pairs else 0.0
                ),
            },
            "training": training_result,
        }


__all__ = ["TrainingPipeline"]
