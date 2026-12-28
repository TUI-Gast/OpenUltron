"""Tests for the unified supervised training pipeline."""

from __future__ import annotations

from ultron.core.config import SFTConfig
from ultron.learning.training.pipeline import TrainingPipeline


def _pairs(count: int) -> list[dict[str, object]]:
    return [
        {"input": f"question {i}", "output": f"answer {i}", "feedback": 0.9}
        for i in range(count)
    ]


class FakeTrainer:
    def __init__(self, config: SFTConfig) -> None:
        self.config = config
        self.calls: list[tuple[list[dict], list[dict]]] = []

    def train_on_pairs(self, pairs, *, validation_pairs=None):
        self.calls.append((pairs, validation_pairs or []))
        return {"status": "completed", "avg_loss": 0.42}


def test_prepare_pairs_filters_invalid_low_quality_and_duplicates() -> None:
    pipeline = TrainingPipeline(SFTConfig(min_pairs=1))
    result = pipeline.prepare_pairs(
        [
            {"input": " hi ", "output": " hello ", "feedback": 0.9},
            {"input": "hi", "output": "hello", "feedback": 0.95},
            {"input": "bad", "output": "answer", "feedback": 0.2},
            {"input": "", "output": "empty"},
            {"input": "missing output"},
        ]
    )
    assert result["accepted_pairs"] == 1
    assert result["duplicate_pairs"] == 1
    assert result["low_quality_pairs"] == 1
    assert result["invalid_pairs"] == 2
    assert result["pairs"][0]["input"] == "hi"


def test_split_is_deterministic_and_keeps_minimum_training_pairs() -> None:
    pipeline = TrainingPipeline(SFTConfig(min_pairs=8), seed=13)
    first_train, first_val = pipeline.split_pairs(_pairs(20))
    second_train, second_val = pipeline.split_pairs(_pairs(20))
    assert first_train == second_train
    assert first_val == second_val
    assert len(first_train) >= 8
    assert len(first_val) > 0


def test_run_passes_holdout_and_returns_measurable_metadata() -> None:
    created: list[FakeTrainer] = []

    def factory(config: SFTConfig) -> FakeTrainer:
        trainer = FakeTrainer(config)
        created.append(trainer)
        return trainer

    pipeline = TrainingPipeline(
        SFTConfig(min_pairs=5), validation_fraction=0.25, seed=7,
        trainer_factory=factory,
    )
    result = pipeline.run(_pairs(12))
    assert result["status"] == "completed"
    assert result["dataset"]["accepted_pairs"] == 12
    assert result["split"]["training_samples"] >= 5
    assert result["split"]["validation_samples"] > 0
    assert result["training"]["avg_loss"] == 0.42
    assert len(created[0].calls) == 1


def test_run_skips_when_clean_dataset_is_below_minimum() -> None:
    pipeline = TrainingPipeline(SFTConfig(min_pairs=3))
    result = pipeline.run(_pairs(2))
    assert result["status"] == "skipped"
    assert "min_pairs=3" in result["reason"]


def test_pipeline_rejects_invalid_split_configuration() -> None:
    try:
        TrainingPipeline(validation_fraction=1.0)
    except ValueError as exc:
        assert "validation_fraction" in str(exc)
    else:
        raise AssertionError("Expected invalid validation fraction to fail")
