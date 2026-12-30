"""Local vLLM runtime for a promoted Gast PEFT/LoRA adapter.

The server binds only to loopback. It never downloads a model or adapter; both
paths must already exist locally. The API model name is fixed to gast-brain.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any
from urllib.error import URLError
from urllib.request import urlopen

ADAPTER_MODEL_ID = "gast-brain"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8766


class VllmAdapterRuntime:
    def __init__(
        self,
        base_model: Path,
        *,
        host: str = DEFAULT_HOST,
        port: int = DEFAULT_PORT,
        executable: str | None = None,
        startup_timeout: float = 300.0,
    ) -> None:
        if host not in {"127.0.0.1", "localhost"}:
            raise ValueError("Gast adapter inference must bind to loopback.")
        if not 1024 <= port <= 65535:
            raise ValueError("Inference port must be between 1024 and 65535.")
        self.base_model = base_model.expanduser().resolve()
        self.host = host
        self.port = port
        self.executable = executable
        self.startup_timeout = startup_timeout
        self.process: subprocess.Popen[Any] | None = None
        self.adapter_path: Path | None = None
        self.last_error = ""

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def command(self, adapter_path: Path) -> list[str]:
        executable = self.executable or shutil.which("vllm")
        if not executable:
            raise RuntimeError(
                "vLLM is not installed in this Python environment. Install the optional inference-vllm extra."
            )
        config = json.loads((adapter_path / "adapter_config.json").read_text(encoding="utf-8"))
        rank = config.get("r", 8)
        supported_ranks = {1, 8, 16, 32, 64, 128, 256, 320, 512}
        if type(rank) is not int or rank not in supported_ranks:
            raise ValueError("Adapter rank is not supported by the configured vLLM runtime.")
        return [
            executable,
            "serve",
            str(self.base_model),
            "--host",
            self.host,
            "--port",
            str(self.port),
            "--enable-lora",
            "--max-loras",
            "1",
            "--max-lora-rank",
            str(rank),
            "--lora-modules",
            f"{ADAPTER_MODEL_ID}={adapter_path}",
        ]

    @staticmethod
    def validate_adapter(path: Path) -> Path:
        adapter = path.expanduser().resolve(strict=True)
        if not adapter.is_dir() or not (adapter / "adapter_config.json").is_file():
            raise ValueError("The selected adapter is not a complete PEFT directory.")
        if not any((adapter / name).is_file() for name in (
            "adapter_model.safetensors",
            "adapter_model.bin",
        )):
            raise ValueError("The selected adapter has no PEFT weight file.")
        return adapter

    def stop(self) -> None:
        process, self.process = self.process, None
        self.adapter_path = None
        if process is None or process.poll() is not None:
            return
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=10)

    def start(self, adapter_path: Path) -> None:
        adapter = self.validate_adapter(adapter_path)
        if not self.base_model.is_dir():
            raise ValueError("The base model directory does not exist.")
        self.stop()
        args = self.command(adapter)
        try:
            self.process = subprocess.Popen(
                args,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.STDOUT,
                cwd=str(self.base_model.parent),
            )
            self.adapter_path = adapter
            deadline = time.monotonic() + self.startup_timeout
            while time.monotonic() < deadline:
                if self.process.poll() is not None:
                    raise RuntimeError("vLLM exited before its adapter API became ready.")
                try:
                    with urlopen(self.base_url + "/v1/models", timeout=2) as response:
                        if response.status == 200:
                            models = json.loads(response.read().decode("utf-8")).get("data", [])
                            if any(item.get("id") == ADAPTER_MODEL_ID for item in models):
                                self.last_error = ""
                                return
                except (OSError, URLError, ValueError, json.JSONDecodeError):
                    pass
                time.sleep(1)
            raise TimeoutError("vLLM did not expose the Gast adapter before the startup timeout.")
        except Exception as exc:
            self.last_error = str(exc)
            self.stop()
            raise

    def ready(self) -> bool:
        if self.process is None or self.process.poll() is not None or self.adapter_path is None:
            return False
        try:
            with urlopen(self.base_url + "/v1/models", timeout=2) as response:
                if response.status != 200:
                    return False
                models = json.loads(response.read().decode("utf-8")).get("data", [])
                return any(item.get("id") == ADAPTER_MODEL_ID for item in models)
        except (OSError, URLError, ValueError, json.JSONDecodeError):
            return False

    def request(self, payload: dict[str, Any]):
        """Return a streaming HTTP response from the fixed loopback vLLM endpoint."""
        if not self.ready():
            raise RuntimeError("Gast adapter inference is not ready.")
        from http.client import HTTPConnection

        body = dict(payload)
        body["model"] = ADAPTER_MODEL_ID
        body["stream"] = True
        connection = HTTPConnection(self.host, self.port, timeout=600)
        try:
            connection.request(
                "POST",
                "/v1/chat/completions",
                body=json.dumps(body).encode("utf-8"),
                headers={"Content-Type": "application/json", "Accept": "text/event-stream"},
            )
            response = connection.getresponse()
            return connection, response
        except Exception:
            connection.close()
            raise
