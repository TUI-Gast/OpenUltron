from __future__ import annotations

from pathlib import Path

import pytest

from scripts.gast_brain.adapter_runtime import ADAPTER_MODEL_ID, VllmAdapterRuntime


def test_vllm_command_loads_the_selected_peft_adapter_from_local_disk(tmp_path: Path) -> None:
    base = tmp_path / "base"
    base.mkdir()
    adapter = tmp_path / "versions" / "v1" / "adapter"
    adapter.mkdir(parents=True)
    (adapter / "adapter_config.json").write_text('{"r": 8}', encoding="utf-8")
    runtime = VllmAdapterRuntime(base, executable="/usr/bin/vllm")

    command = runtime.command(adapter)

    assert command[:3] == ["/usr/bin/vllm", "serve", str(base)]
    assert "--enable-lora" in command
    assert "--lora-modules" in command
    assert f"{ADAPTER_MODEL_ID}={adapter}" in command
    assert "https://" not in " ".join(command)


def test_adapter_requires_peft_config_and_weights(tmp_path: Path) -> None:
    adapter = tmp_path / "adapter"
    adapter.mkdir()
    (adapter / "adapter_config.json").write_text("{}", encoding="utf-8")

    with pytest.raises(ValueError, match="weight file"):
        VllmAdapterRuntime.validate_adapter(adapter)


def test_runtime_rejects_non_loopback_bind_addresses(tmp_path: Path) -> None:
    base = tmp_path / "base"
    base.mkdir()
    with pytest.raises(ValueError, match="loopback"):
        VllmAdapterRuntime(base, host="0.0.0.0")


def test_runtime_request_forces_the_promoted_gast_model_id(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    base = tmp_path / "base"
    base.mkdir()
    adapter = tmp_path / "adapter"
    adapter.mkdir()
    (adapter / "adapter_config.json").write_text("{}", encoding="utf-8")
    (adapter / "adapter_model.safetensors").write_bytes(b"test")
    runtime = VllmAdapterRuntime(base, executable="/usr/bin/vllm")
    runtime.process = type("Process", (), {"poll": lambda self: None})()
    runtime.adapter_path = adapter
    monkeypatch.setattr(runtime, "ready", lambda: True)

    captured: dict[str, object] = {}

    class FakeResponse:
        status = 200

    class FakeConnection:
        def __init__(self, host: str, port: int, timeout: int) -> None:
            captured["host"] = host
            captured["port"] = port
        def request(self, method: str, path: str, body: bytes, headers: dict[str, str]) -> None:
            captured["method"] = method
            captured["path"] = path
            captured["body"] = body
            captured["headers"] = headers
        def getresponse(self) -> FakeResponse:
            return FakeResponse()
        def close(self) -> None:
            captured["closed"] = True

    monkeypatch.setattr("http.client.HTTPConnection", FakeConnection)
    connection, response = runtime.request({
        "model": "untrusted-model-choice",
        "messages": [{"role": "user", "content": "hello"}],
        "stream": False,
    })

    import json
    payload = json.loads(captured["body"])
    assert payload["model"] == ADAPTER_MODEL_ID
    assert payload["stream"] is True
    assert captured["method"] == "POST"
    assert captured["path"] == "/v1/chat/completions"
    assert response.status == 200
    connection.close()
