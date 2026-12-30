from pathlib import Path

from scripts.gast_brain.local_worker import GastBrainWorker


def test_revoking_consent_purges_queued_consumed_and_transient_batch_data(tmp_path: Path) -> None:
    model = tmp_path / "model"
    model.mkdir()
    worker = GastBrainWorker(model, tmp_path / "data")
    worker.set_consent(True)

    row = {
        "id": "turn-1",
        "prompt": "Explain a science concept.",
        "answer": "A clear educational explanation.",
        "sourceModelId": "local-test-model",
        "createdAt": "2026-12-30T08:00:00Z",
    }
    assert worker.add_interaction(row) is True
    worker.consumed_path.write_text("previously consumed example\n", encoding="utf-8")

    run_dir = worker.versions_dir / "test-version"
    run_dir.mkdir()
    train = run_dir / "train.jsonl"
    holdout = run_dir / "holdout.jsonl"
    adapter = run_dir / "adapter"
    adapter.mkdir()
    train.write_text("training example\n", encoding="utf-8")
    holdout.write_text("holdout example\n", encoding="utf-8")
    (adapter / "weights.bin").write_bytes(b"keep existing version")

    worker.set_consent(False)

    assert worker.queue() == []
    assert not worker.consumed_path.exists()
    assert not train.exists()
    assert not holdout.exists()
    assert (adapter / "weights.bin").read_bytes() == b"keep existing version"
