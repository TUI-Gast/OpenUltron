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


def test_revocation_waits_for_process_start_and_terminates_registered_worker(
    tmp_path: Path, monkeypatch
) -> None:
    import threading

    model = tmp_path / "model"
    model.mkdir()
    worker = GastBrainWorker(model, tmp_path / "data")
    worker.set_consent(True)

    popen_entered = threading.Event()
    allow_popen_return = threading.Event()
    revoke_finished = threading.Event()
    terminated = threading.Event()

    class FakeProcess:
        returncode = None

        def poll(self):
            return self.returncode

        def terminate(self):
            self.returncode = -15
            terminated.set()

        def wait(self, timeout=None):
            return self.returncode

        def kill(self):
            self.returncode = -9
            terminated.set()

    process = FakeProcess()

    def blocked_popen(*args, **kwargs):
        popen_entered.set()
        if not allow_popen_return.wait(timeout=3):
            raise TimeoutError("test did not release process startup")
        return process

    monkeypatch.setattr("scripts.gast_brain.local_worker.subprocess.Popen", blocked_popen)
    command_thread = threading.Thread(
        target=lambda: worker.command(["fake-trainer"], tmp_path / "worker.log")
    )
    command_thread.start()
    assert popen_entered.wait(timeout=1)

    revoke_thread = threading.Thread(
        target=lambda: (worker.set_consent(False), revoke_finished.set())
    )
    revoke_thread.start()

    # Revocation cannot finish while Popen is in the atomic check/start/register section.
    assert not revoke_finished.wait(timeout=0.05)
    allow_popen_return.set()

    assert revoke_finished.wait(timeout=2)
    assert terminated.wait(timeout=1)
    revoke_thread.join(timeout=1)
    command_thread.join(timeout=2)
    assert not revoke_thread.is_alive()
    assert not command_thread.is_alive()
    assert worker.consent_enabled is False
    assert worker.process is None


def test_revocation_kills_worker_when_graceful_termination_times_out(tmp_path: Path) -> None:
    import subprocess

    model = tmp_path / "model"
    model.mkdir()
    worker = GastBrainWorker(model, tmp_path / "data")

    class StubbornProcess:
        terminated = False
        killed = False

        def poll(self):
            return None if not self.killed else -9

        def terminate(self):
            self.terminated = True

        def wait(self, timeout=None):
            if not self.killed:
                raise subprocess.TimeoutExpired(cmd="fake-trainer", timeout=timeout)
            return -9

        def kill(self):
            self.killed = True

    process = StubbornProcess()
    worker.process = process

    worker.purge_revoked_training_data()

    assert process.terminated is True
    assert process.killed is True



def test_revocation_during_dataset_preparation_purges_transient_files(
    tmp_path: Path, monkeypatch
) -> None:
    import threading

    model = tmp_path / "model"
    model.mkdir()
    worker = GastBrainWorker(model, tmp_path / "data", min_examples=12)
    worker.set_consent(True)
    for index in range(12):
        worker.add_interaction({
            "id": f"turn-{index}",
            "prompt": f"Explain science concept number {index}.",
            "answer": f"This is a clear educational explanation number {index}.",
            "sourceModelId": "local-test-model",
            "createdAt": "2026-12-30T08:00:00Z",
        })

    prepared = threading.Event()
    release_preparation = threading.Event()
    revoke_finished = threading.Event()
    terminated = threading.Event()
    run_dirs: list[Path] = []

    def paused_split(rows, run_dir):
        run_dirs.append(run_dir)
        train = run_dir / "train.jsonl"
        holdout = run_dir / "holdout.jsonl"
        train.write_text("temporary training examples\n", encoding="utf-8")
        holdout.write_text("temporary holdout examples\n", encoding="utf-8")
        prepared.set()
        if not release_preparation.wait(timeout=3):
            raise TimeoutError("test did not release dataset preparation")
        return train, holdout

    class FakeProcess:
        returncode = None

        def poll(self):
            return self.returncode

        def terminate(self):
            self.returncode = -15
            terminated.set()

        def wait(self, timeout=None):
            return self.returncode

        def kill(self):
            self.returncode = -9
            terminated.set()

    monkeypatch.setattr(worker, "split_batch", paused_split)
    monkeypatch.setattr(
        "scripts.gast_brain.local_worker.subprocess.Popen",
        lambda *args, **kwargs: FakeProcess(),
    )

    training_thread = threading.Thread(target=worker.train_once)
    training_thread.start()
    assert prepared.wait(timeout=2)

    revocation_thread = threading.Thread(
        target=lambda: (worker.set_consent(False), revoke_finished.set())
    )
    revocation_thread.start()
    # Revocation must wait until the protected dataset preparation finishes.
    assert not revoke_finished.wait(timeout=0.05)
    release_preparation.set()

    assert revoke_finished.wait(timeout=3)
    training_thread.join(timeout=3)
    revocation_thread.join(timeout=1)
    assert not training_thread.is_alive()
    assert not revocation_thread.is_alive()
    assert worker.consent_enabled is False
    assert worker.queue() == []
    assert worker.process is None
    assert run_dirs
    assert not (run_dirs[0] / "train.jsonl").exists()
    assert not (run_dirs[0] / "holdout.jsonl").exists()
