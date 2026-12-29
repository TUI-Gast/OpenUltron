from __future__ import annotations

import json
import threading
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from scripts.gast_brain.local_worker import GastBrainWorker, make_handler, validate_interaction


def example(index: int) -> dict[str, str]:
    return {
        "id": f"turn-{index}",
        "prompt": f"Explain a useful science concept number {index}.",
        "answer": f"This is a clear educational explanation for science concept {index}.",
        "sourceModelId": "local-test-model",
        "createdAt": "2026-12-29T10:00:00Z",
    }


@pytest.fixture
def worker(tmp_path: Path) -> GastBrainWorker:
    model = tmp_path / "model"
    model.mkdir()
    return GastBrainWorker(model, tmp_path / "gast-data", min_examples=12)


def test_rejects_sensitive_or_malformed_interactions() -> None:
    with pytest.raises(ValueError, match="secret"):
        validate_interaction({**example(1), "answer": "My email is alex@example.com"})
    with pytest.raises(ValueError, match="too short"):
        validate_interaction({**example(2), "answer": "ok"})


def test_requires_consent_and_deduplicates(worker: GastBrainWorker) -> None:
    with pytest.raises(PermissionError):
        worker.add_interaction(example(1))
    worker.set_consent(True)
    assert worker.add_interaction(example(1)) is True
    assert worker.add_interaction(example(1)) is False
    assert worker.status()["pending_examples"] == 1


def test_revoking_consent_clears_pending_queue(worker: GastBrainWorker) -> None:
    worker.set_consent(True)
    worker.add_interaction(example(1))
    worker.add_interaction(example(2))
    worker.set_consent(False)
    assert worker.status()["pending_examples"] == 0
    assert worker.status()["consent_enabled"] is False


def test_split_is_deterministic_and_keeps_holdout_separate(worker: GastBrainWorker, tmp_path: Path) -> None:
    rows = [validate_interaction(example(i)) for i in range(24)]
    first_dir, second_dir = tmp_path / "first", tmp_path / "second"
    first_dir.mkdir()
    second_dir.mkdir()
    train_a, holdout_a = worker.split_batch(rows, first_dir)
    train_b, holdout_b = worker.split_batch(rows, second_dir)
    assert train_a.read_text() == train_b.read_text()
    assert holdout_a.read_text() == holdout_b.read_text()
    assert len(train_a.read_text().splitlines()) == 19
    assert len(holdout_a.read_text().splitlines()) == 5


def test_promote_requires_passed_evaluation_and_rollback_preserves_previous(worker: GastBrainWorker) -> None:
    version = "20261229T100000Z-test"
    adapter = worker.versions_dir / version / "adapter" / "adapter"
    adapter.mkdir(parents=True)
    (adapter / "adapter_config.json").write_text("{}", encoding="utf-8")
    (worker.versions_dir / version / "run-report.json").write_text(json.dumps({
        "status": "evaluated",
        "evaluation": {"passed": True},
    }), encoding="utf-8")
    state = worker.promote(version)
    assert state["active_version"] == version
    assert state["previous_version"] == "base"

    second = "20261229T110000Z-test"
    second_adapter = worker.versions_dir / second / "adapter" / "adapter"
    second_adapter.mkdir(parents=True)
    (second_adapter / "adapter_config.json").write_text("{}", encoding="utf-8")
    (worker.versions_dir / second / "run-report.json").write_text(json.dumps({
        "status": "evaluated",
        "evaluation": {"passed": True},
    }), encoding="utf-8")
    worker.promote(second)
    restored = worker.rollback()
    assert restored["active_version"] == version
    assert restored["previous_version"] == second


def test_daily_report_records_pending_count_and_versions(worker: GastBrainWorker) -> None:
    worker.set_consent(True)
    worker.add_interaction(example(1))
    path = worker.write_daily_report()
    assert path.is_file()
    text = path.read_text(encoding="utf-8")
    assert "Pending examples: 1" in text
    assert "Candidate adapters are never activated automatically." in text
    assert path.with_suffix(".json").is_file()


def test_first_promotion_can_roll_back_to_unchanged_base(worker: GastBrainWorker) -> None:
    version = "20261229T120000Z-first"
    adapter = worker.versions_dir / version / "adapter" / "adapter"
    adapter.mkdir(parents=True)
    (adapter / "adapter_config.json").write_text("{}", encoding="utf-8")
    (worker.versions_dir / version / "run-report.json").write_text(json.dumps({
        "status": "evaluated",
        "evaluation": {"passed": True},
    }), encoding="utf-8")
    worker.promote(version)
    restored = worker.rollback()
    assert restored["active_version"] is None
    assert restored["previous_version"] == version


def test_local_http_bridge_requires_token_and_allowlisted_origin(tmp_path: Path) -> None:
    model = tmp_path / "model"
    model.mkdir()
    worker = GastBrainWorker(model, tmp_path / "data")
    worker.set_consent(True)
    server = ThreadingHTTPServer(
        ("127.0.0.1", 0),
        make_handler(worker, "t" * 48, {"https://gast.example"}),
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        connection = HTTPConnection("127.0.0.1", server.server_port, timeout=3)
        connection.request("GET", "/v1/status", headers={
            "Host": "127.0.0.1:8765",
            "Origin": "https://gast.example",
            "Authorization": "Bearer " + "t" * 48,
        })
        response = connection.getresponse()
        assert response.status == 200
        assert response.getheader("Access-Control-Allow-Origin") == "https://gast.example"
        connection.close()

        connection = HTTPConnection("127.0.0.1", server.server_port, timeout=3)
        connection.request("GET", "/v1/status", headers={
            "Host": "127.0.0.1:8765",
            "Origin": "https://gast.example",
            "Authorization": "Bearer wrong",
        })
        assert connection.getresponse().status == 401
        connection.close()

        connection = HTTPConnection("127.0.0.1", server.server_port, timeout=3)
        connection.request("GET", "/v1/status", headers={
            "Host": "127.0.0.1:8765",
            "Origin": "https://not-allowed.example",
            "Authorization": "Bearer " + "t" * 48,
        })
        assert connection.getresponse().status == 403
        connection.close()

        connection = HTTPConnection("127.0.0.1", server.server_port, timeout=3)
        connection.request("OPTIONS", "/v1/interactions", headers={
            "Host": "127.0.0.1:8765",
            "Origin": "https://gast.example",
            "Access-Control-Request-Private-Network": "true",
        })
        response = connection.getresponse()
        assert response.status == 204
        assert response.getheader("Access-Control-Allow-Private-Network") == "true"
        connection.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
