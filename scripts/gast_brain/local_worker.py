#!/usr/bin/env python3
"""Loopback-only Gast learning service and background local batch trainer."""
from __future__ import annotations
import argparse, hashlib, hmac, json, os, secrets, subprocess, sys, threading, time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

# Running this file directly sets sys.path[0] to scripts/gast_brain, not the repo root.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.gast_brain.train_lora import contains_sensitive_text  # noqa: E402
from scripts.gast_brain.adapter_runtime import VllmAdapterRuntime  # noqa: E402

PORT = 8765
MAX_BODY = 32000
MAX_CHAT_BODY = 1_000_000
MAX_TEXT = 6000

def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat()

def atomic_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)

def read_json(path: Path, fallback: dict[str, Any] | None = None) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else (fallback or {})
    except (OSError, json.JSONDecodeError):
        return fallback or {}

def validate_interaction(item: Any) -> dict[str, str]:
    if not isinstance(item, dict):
        raise ValueError("Interaction must be an object.")
    fields = {key: item.get(key, default) for key, default in {
        "id": "", "prompt": "", "answer": "", "sourceModelId": "unknown", "createdAt": now_utc()
    }.items()}
    if not all(isinstance(value, str) for value in fields.values()):
        raise ValueError("Interaction fields must be text.")
    fields = {key: value.strip() for key, value in fields.items()}
    if not fields["id"] or len(fields["id"]) > 180:
        raise ValueError("Missing or oversized interaction ID.")
    if len(fields["prompt"]) < 3 or len(fields["answer"]) < 8:
        raise ValueError("Prompt or answer is too short.")
    if len(fields["prompt"]) > MAX_TEXT or len(fields["answer"]) > MAX_TEXT:
        raise ValueError("Prompt or answer exceeds the local safety limit.")
    if contains_sensitive_text(fields["prompt"]) or contains_sensitive_text(fields["answer"]):
        raise ValueError("Likely private data or a secret detected.")
    if fields["answer"].lower().startswith(("error:", "network error", "request failed")):
        raise ValueError("Transient error responses are not training examples.")
    return fields

class GastBrainWorker:
    def __init__(self, model: Path, data_dir: Path, min_examples: int = 24,
                 batch_limit: int = 256, interval_hours: float = 6,
                 timezone_name: str | None = None, serve_adapter: bool = False,
                 inference_port: int = 8766) -> None:
        self.model = model.expanduser().resolve()
        if not self.model.is_dir():
            raise ValueError(f"Local model directory does not exist: {self.model}")
        self.data_dir = data_dir.expanduser().resolve()
        self.queue_path = self.data_dir / "pending-interactions.jsonl"
        self.consumed_path = self.data_dir / "consumed-interactions.jsonl"
        self.state_path = self.data_dir / "brain-state.json"
        self.versions_dir = self.data_dir / "versions"
        self.reports_dir = self.data_dir / "reports"
        self.min_examples = max(12, min_examples)
        self.batch_limit = max(self.min_examples, min(1000, batch_limit))
        self.interval_seconds = max(1, interval_hours * 3600)
        self.tz = ZoneInfo(timezone_name) if timezone_name else datetime.now().astimezone().tzinfo
        for directory in (self.data_dir, self.versions_dir, self.reports_dir):
            directory.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.stop_event = threading.Event()
        self.process: subprocess.Popen[str] | None = None
        self.consent_enabled = False
        self.last_error = ""
        self.last_run_epoch = 0.0
        self.state = read_json(self.state_path, {
            "active_version": None, "previous_version": None,
            "candidate_version": None, "updated_at": now_utc()
        })
        self.adapter_runtime = VllmAdapterRuntime(self.model, port=inference_port) if serve_adapter else None
        self.inference_version: str | None = None
        self.inference_error = ""

    def _adapter_path(self, version: str) -> Path:
        return self.versions_dir / version / "adapter" / "adapter"

    def activate_inference(self) -> None:
        if self.adapter_runtime is None:
            return
        version = self.state.get("active_version")
        if not version:
            self.adapter_runtime.stop()
            self.inference_version = None
            self.inference_error = ""
            return
        adapter = self._adapter_path(version)
        if self.inference_version == version and self.adapter_runtime.ready():
            return
        try:
            self.adapter_runtime.start(adapter)
            self.inference_version = version
            self.inference_error = ""
        except Exception as exc:
            self.inference_version = None
            self.inference_error = str(exc)
            raise


    def queue(self) -> list[dict[str, str]]:
        rows = []
        if not self.queue_path.exists():
            return rows
        for line in self.queue_path.read_text(encoding="utf-8").splitlines():
            try:
                rows.append(validate_interaction(json.loads(line)))
            except (ValueError, json.JSONDecodeError):
                continue
        return rows

    def write_queue(self, rows: list[dict[str, str]]) -> None:
        tmp = self.queue_path.with_suffix(".tmp")
        tmp.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")
        os.replace(tmp, self.queue_path)

    def clear_queue(self) -> None:
        with self.lock:
            self.write_queue([])

    def set_consent(self, enabled: bool) -> None:
        with self.lock:
            self.consent_enabled = enabled
            if not enabled:
                self.write_queue([])
                if self.process and self.process.poll() is None:
                    self.process.terminate()

    def add_interaction(self, raw: Any) -> bool:
        row = validate_interaction(raw)
        with self.lock:
            if not self.consent_enabled:
                raise PermissionError("Learning consent is not active.")
            rows = self.queue()
            if any(item["id"] == row["id"] for item in rows):
                return False
            if len(rows) >= 20000:
                raise ValueError("Learning queue is full.")
            rows.append(row)
            self.write_queue(rows)
            return True

    def status(self) -> dict[str, Any]:
        with self.lock:
            return {
                "service": "gast-local-brain-worker",
                "consent_enabled": self.consent_enabled,
                "pending_examples": len(self.queue()),
                "minimum_examples": self.min_examples,
                "training": bool(self.process and self.process.poll() is None),
                "active_version": self.state.get("active_version"),
                "active_adapter_path": str(self.versions_dir / self.state["active_version"] / "adapter" / "adapter") if self.state.get("active_version") else None,
                "previous_version": self.state.get("previous_version"),
                "previous_adapter_path": str(self.versions_dir / self.state["previous_version"] / "adapter" / "adapter") if self.state.get("previous_version") not in (None, "base") else None,
                "candidate_version": self.state.get("candidate_version"),
                "inference_enabled": self.adapter_runtime is not None,
                "inference_ready": bool(self.adapter_runtime and self.adapter_runtime.ready()),
                "inference_model": "gast-brain" if self.inference_version else None,
                "inference_version": self.inference_version,
                "inference_error": self.inference_error,
                "last_error": self.last_error,
                "model_path": str(self.model),
            }

    def latest_report(self) -> dict[str, Any]:
        daily_reports = sorted(self.reports_dir.glob("*.json"), reverse=True)
        if daily_reports:
            return {"available": True, **read_json(daily_reports[0])}
        run_reports = sorted(self.versions_dir.glob("*/run-report.json"), reverse=True)
        if run_reports:
            return {"available": True, **read_json(run_reports[0])}
        return {"available": False}

    def split_batch(self, rows: list[dict[str, str]], run_dir: Path) -> tuple[Path, Path]:
        ordered = sorted(rows, key=lambda row: hashlib.sha256(
            (row["id"] + row["prompt"] + row["answer"]).encode()
        ).hexdigest())
        holdout_count = max(4, round(len(ordered) * 0.2))
        train, holdout = ordered[holdout_count:], ordered[:holdout_count]
        if len(train) < 8 or len(holdout) < 4:
            raise ValueError("Not enough examples for a train/holdout split.")
        paths = (run_dir / "train.jsonl", run_dir / "holdout.jsonl")
        for path, group in zip(paths, (train, holdout)):
            path.write_text("".join(json.dumps({"messages": [
                {"role": "user", "content": row["prompt"]},
                {"role": "assistant", "content": row["answer"]}
            ]}, ensure_ascii=False) + "\n" for row in group), encoding="utf-8")
        return paths

    def command(self, args: list[str], log_path: Path) -> tuple[int, str]:
        with log_path.open("w", encoding="utf-8") as log:
            self.process = subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT,
                                            text=True, cwd=Path(__file__).resolve().parents[2])
            while self.process.poll() is None:
                if self.stop_event.wait(1):
                    self.process.terminate()
                    break
                with self.lock:
                    if not self.consent_enabled:
                        self.process.terminate()
                        break
            try:
                code = self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.process.kill()
                code = self.process.wait()
        self.process = None
        return code, log_path.read_text(encoding="utf-8", errors="replace")[-12000:]

    def train_once(self) -> dict[str, Any]:
        with self.lock:
            if not self.consent_enabled:
                raise PermissionError("Learning consent is disabled.")
            if self.process and self.process.poll() is None:
                raise RuntimeError("Training is already running.")
            rows = self.queue()[:self.batch_limit]
        if len(rows) < self.min_examples:
            raise ValueError(f"Waiting for {self.min_examples} examples; {len(rows)} queued.")
        digest = hashlib.sha256("".join(row["id"] for row in rows).encode()).hexdigest()[:10]
        version = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + digest
        run_dir = self.versions_dir / version
        run_dir.mkdir(parents=True, exist_ok=False)
        report: dict[str, Any] = {
            "run_id": version, "started_at": now_utc(), "base_model": str(self.model),
            "dataset_examples": len(rows), "dataset_sha256": digest,
            "status": "training", "promotion": "not-promoted"
        }
        try:
            train_path, holdout_path = self.split_batch(rows, run_dir)
            trainer = [sys.executable, str(Path(__file__).with_name("train_lora.py")),
                       "--data", str(train_path), "--model", str(self.model),
                       "--output", str(run_dir / "adapter")]
            code, log = self.command(trainer, run_dir / "training.log")
            if code:
                raise RuntimeError(f"Training failed ({code}): {log[-1500:]}")
            adapter = run_dir / "adapter" / "adapter"
            evaluation_path = run_dir / "evaluation.json"
            evaluator = [sys.executable, str(Path(__file__).with_name("evaluate_adapter.py")),
                         "--model", str(self.model), "--adapter", str(adapter),
                         "--data", str(holdout_path), "--output", str(evaluation_path)]
            code, log = self.command(evaluator, run_dir / "evaluation.log")
            if code:
                raise RuntimeError(f"Evaluation failed ({code}): {log[-1500:]}")
            evaluation = read_json(evaluation_path)
            passed = evaluation.get("passed") is True
            report.update({
                "status": "evaluated" if passed else "rejected",
                "completed_at": now_utc(),
                "training_examples": len(rows) - max(4, round(len(rows) * 0.2)),
                "holdout_examples": max(4, round(len(rows) * 0.2)),
                "evaluation": evaluation,
                "adapter_path": str(adapter),
                "promotion": "awaiting-morning-inspection" if passed else "rejected",
                "warning": "Text similarity against captured holdout answers does not establish factual correctness."
            })
            if passed:
                with self.lock:
                    self.state["candidate_version"] = version
                    self.state["updated_at"] = now_utc()
                    atomic_json(self.state_path, self.state)
            with self.lock:
                ids = {row["id"] for row in rows}
                self.write_queue([row for row in self.queue() if row["id"] not in ids])
                with self.consumed_path.open("a", encoding="utf-8") as stream:
                    stream.write("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows))
            self.last_run_epoch = time.time()
            self.last_error = ""
        except Exception as exc:
            report.update({"status": "failed", "completed_at": now_utc(), "error": str(exc)})
            self.last_error = str(exc)
            self.last_run_epoch = time.time()
        atomic_json(run_dir / "run-report.json", report)
        self.write_daily_report(report)
        return report

    def write_daily_report(self, latest: dict[str, Any] | None = None) -> Path:
        if latest is None:
            run_reports = sorted(self.versions_dir.glob("*/run-report.json"), reverse=True)
            if run_reports:
                latest = read_json(run_reports[0])
        now = datetime.now(self.tz)
        path = self.reports_dir / (now.strftime("%Y-%m-%d") + ".md")
        lines = [
            f"# Gast Brain Morning Inspection — {now.strftime('%Y-%m-%d')}", "",
            f"- Generated: {now.isoformat()}",
            f"- Active brain: {self.state.get('active_version') or 'base model'}",
            f"- Previous brain: {self.state.get('previous_version') or 'none'}",
            f"- Candidate: {self.state.get('candidate_version') or 'none'}",
            f"- Pending examples: {len(self.queue())}",
            f"- Consent active: {self.consent_enabled}",
            f"- Base model: {self.model}", ""
        ]
        if latest:
            lines += ["## Latest run", "", f"- Run: {latest.get('run_id')}",
                      f"- Status: {latest.get('status')}",
                      f"- Examples: {latest.get('dataset_examples')}",
                      f"- Promotion: {latest.get('promotion')}"]
            evaluation = latest.get("evaluation") or {}
            if evaluation:
                lines += [f"- Baseline score: {evaluation.get('baseline_score', 'n/a')}",
                          f"- Candidate score: {evaluation.get('candidate_score', 'n/a')}",
                          f"- Difference: {evaluation.get('delta', 'n/a')}"]
            if latest.get("error"):
                lines.append(f"- Error: {latest['error']}")
        lines += ["", "## Inspection", "",
                  "- Captured answers are not guaranteed to be correct.",
                  "- Candidate adapters are never activated automatically.",
                  "- Inspect the run report before promotion.",
                  "- Use the promote command only after inspection; rollback restores the previous adapter."]
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        atomic_json(self.reports_dir / (now.strftime("%Y-%m-%d") + ".json"), {
            "date": now.strftime("%Y-%m-%d"), "generated_at": now.isoformat(),
            "pending_examples": len(self.queue()), "active_version": self.state.get("active_version"),
            "previous_version": self.state.get("previous_version"),
            "candidate_version": self.state.get("candidate_version"), "latest_run": latest or {},
        })
        return path

    def promote(self, version: str) -> dict[str, Any]:
        root = (self.versions_dir / version).resolve()
        if root.parent != self.versions_dir or not (root / "adapter" / "adapter").is_dir():
            raise ValueError("Unknown or incomplete adapter version.")
        run = read_json(root / "run-report.json")
        if run.get("status") != "evaluated" or not (run.get("evaluation") or {}).get("passed"):
            raise ValueError("Only a passing evaluated candidate can be promoted.")
        with self.lock:
            previous_state = dict(self.state)
            self.state.update({"previous_version": self.state.get("active_version") or "base",
                               "active_version": version, "candidate_version": None,
                               "updated_at": now_utc()})
            atomic_json(self.state_path, self.state)
        try:
            self.activate_inference()
        except Exception:
            with self.lock:
                self.state = previous_state
                atomic_json(self.state_path, self.state)
            try:
                self.activate_inference()
            except Exception:
                pass
            raise
        self.write_daily_report()
        return self.state

    def rollback(self) -> dict[str, Any]:
        with self.lock:
            previous = self.state.get("previous_version")
            if previous is None:
                raise ValueError("No previous brain version is available.")
            previous_state = dict(self.state)
            current = self.state.get("active_version")
            self.state.update({"active_version": None if previous == "base" else previous,
                               "previous_version": current or "base",
                               "candidate_version": None, "updated_at": now_utc()})
            atomic_json(self.state_path, self.state)
        try:
            self.activate_inference()
        except Exception:
            with self.lock:
                self.state = previous_state
                atomic_json(self.state_path, self.state)
            try:
                self.activate_inference()
            except Exception:
                pass
            raise
        self.write_daily_report()
        return self.state

    def run(self) -> None:
        report_day = ""
        while not self.stop_event.wait(30):
            now = datetime.now(self.tz)
            if now.hour >= 7 and now.strftime("%Y-%m-%d") != report_day:
                self.write_daily_report()
                report_day = now.strftime("%Y-%m-%d")
            with self.lock:
                allowed = self.consent_enabled
                count = len(self.queue())
                idle = time.time() - self.last_run_epoch >= self.interval_seconds
                running = bool(self.process and self.process.poll() is None)
            if allowed and count >= self.min_examples and idle and not running:
                try:
                    self.train_once()
                except Exception as exc:
                    self.last_error = str(exc)
                    self.last_run_epoch = time.time()

    def stop(self) -> None:
        self.stop_event.set()
        if self.process and self.process.poll() is None:
            self.process.terminate()
        if self.adapter_runtime is not None:
            self.adapter_runtime.stop()

def make_handler(worker: GastBrainWorker, token: str, origins: set[str]):
    class Handler(BaseHTTPRequestHandler):
        server_version = "GastLocalWorker/0.4"
        protocol_version = "HTTP/1.1"
        def log_message(self, fmt: str, *args: Any) -> None:
            return
        def cors_headers(self) -> None:
            origin = self.headers.get("Origin", "")
            if origin in origins:
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Vary", "Origin")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
                if self.headers.get("Access-Control-Request-Private-Network") == "true":
                    self.send_header("Access-Control-Allow-Private-Network", "true")

        def respond(self, code: int, value: dict[str, Any] | None = None) -> None:
            self.send_response(code)
            self.cors_headers()
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            payload = json.dumps(value or {}).encode()
            if code == 204:
                payload = b""
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            if payload:
                self.wfile.write(payload)
        def authorized(self) -> bool:
            host = self.headers.get("Host", "")
            if host not in {f"127.0.0.1:{PORT}", f"localhost:{PORT}", f"[::1]:{PORT}"}:
                self.respond(403, {"error": "Only loopback Host headers are accepted."})
                return False
            origin = self.headers.get("Origin", "")
            if origin and origin not in origins:
                self.respond(403, {"error": "Origin is not allow-listed."})
                return False
            supplied = self.headers.get("Authorization", "")
            if not supplied.startswith("Bearer ") or not hmac.compare_digest(supplied[7:], token):
                self.respond(401, {"error": "Invalid local worker token."})
                return False
            return True
        def do_OPTIONS(self) -> None:
            if self.headers.get("Origin", "") not in origins:
                self.respond(403, {"error": "Origin is not allow-listed."})
            else:
                self.respond(204)
        def do_GET(self) -> None:
            if not self.authorized():
                return
            if self.path == "/v1/status":
                self.respond(200, worker.status())
            elif self.path == "/v1/report/latest":
                self.respond(200, worker.latest_report())
            else:
                self.respond(404, {"error": "Not found."})
        def do_POST(self) -> None:
            if not self.authorized():
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                body_limit = MAX_CHAT_BODY if self.path == "/v1/chat/completions" else MAX_BODY
                if not 1 <= length <= body_limit:
                    raise ValueError("Invalid request body size.")
                value = json.loads(self.rfile.read(length))
                if self.path == "/v1/chat/completions":
                    runtime = worker.adapter_runtime
                    if runtime is None or not runtime.ready():
                        self.respond(503, {"error": "No promoted Gast adapter is being served. Start the worker with --serve-adapter and promote an evaluated adapter."})
                        return
                    if not isinstance(value, dict) or not isinstance(value.get("messages"), list):
                        raise ValueError("Chat request must include a messages array.")
                    connection, upstream = runtime.request(value)
                    if upstream.status >= 400:
                        raw = upstream.read(MAX_BODY)
                        connection.close()
                        try:
                            detail = json.loads(raw.decode("utf-8"))
                        except (UnicodeDecodeError, json.JSONDecodeError):
                            detail = {"error": raw.decode("utf-8", errors="replace")[:1000]}
                        self.respond(upstream.status, detail if isinstance(detail, dict) else {"error": "vLLM request failed."})
                        return
                    self.send_response(upstream.status)
                    self.cors_headers()
                    self.send_header("Content-Type", upstream.getheader("Content-Type", "text/event-stream"))
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Transfer-Encoding", "chunked")
                    self.end_headers()
                    try:
                        while True:
                            chunk = upstream.read1(8192)
                            if not chunk:
                                break
                            self.wfile.write(f"{len(chunk):X}\r\n".encode("ascii") + chunk + b"\r\n")
                            self.wfile.flush()
                        self.wfile.write(b"0\r\n\r\n")
                        self.wfile.flush()
                    except (BrokenPipeError, ConnectionResetError):
                        pass
                    finally:
                        connection.close()
                elif self.path == "/v1/brain/promote":
                    version = value.get("version") if isinstance(value, dict) else None
                    if not isinstance(version, str) or not version:
                        raise ValueError("A candidate version is required.")
                    self.respond(200, worker.promote(version))
                elif self.path == "/v1/brain/rollback":
                    self.respond(200, worker.rollback())
                elif self.path == "/v1/consent":
                    enabled = isinstance(value, dict) and value.get("enabled") is True
                    worker.set_consent(enabled)
                    self.respond(200, {"consent_enabled": enabled})
                elif self.path == "/v1/interactions":
                    added = worker.add_interaction(value)
                    self.respond(202, {"accepted": added, "duplicate": not added})
                elif self.path == "/v1/queue/clear":
                    worker.clear_queue()
                    self.respond(200, {"cleared": True})
                else:
                    self.respond(404, {"error": "Not found."})
            except PermissionError as exc:
                self.respond(403, {"error": str(exc)})
            except (ValueError, json.JSONDecodeError) as exc:
                self.respond(400, {"error": str(exc)})
    return Handler

def get_token(data_dir: Path) -> str:
    path = data_dir / "service-token"
    if path.exists():
        return path.read_text(encoding="utf-8").strip()
    token = secrets.token_urlsafe(32)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        stream.write(token + "\n")
    return token

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Gast loopback-only automatic local training service.")
    parser.add_argument("--model", required=True, type=Path, help="Existing local model folder; no remote IDs or downloads.")
    parser.add_argument("--data-dir", type=Path, default=Path.home() / ".gast" / "brain")
    parser.add_argument("--allow-origin", action="append", required=True, help="Exact Gast origin; repeat for additional domains.")
    parser.add_argument("--host", default="127.0.0.1", choices=["127.0.0.1", "localhost", "::1"])
    parser.add_argument("--port", type=int, default=PORT)
    parser.add_argument("--min-examples", type=int, default=24)
    parser.add_argument("--batch-limit", type=int, default=256)
    parser.add_argument("--interval-hours", type=float, default=6)
    parser.add_argument("--timezone", default=None)
    parser.add_argument("--promote", metavar="VERSION")
    parser.add_argument("--rollback", action="store_true")
    parser.add_argument("--report-now", action="store_true")
    parser.add_argument("--serve-adapter", action="store_true",
                        help="Serve the explicitly promoted local PEFT adapter through loopback vLLM.")
    parser.add_argument("--inference-port", type=int, default=8766)
    return parser.parse_args()

def main() -> int:
    args = parse_args()
    try:
        if args.port != PORT:
            raise ValueError(f"This service uses fixed loopback port {PORT}.")
        worker = GastBrainWorker(args.model, args.data_dir, args.min_examples,
                                 args.batch_limit, args.interval_hours, args.timezone,
                                 serve_adapter=args.serve_adapter, inference_port=args.inference_port)
        if args.promote:
            print(json.dumps(worker.promote(args.promote), indent=2)); return 0
        if args.rollback:
            print(json.dumps(worker.rollback(), indent=2)); return 0
        if args.report_now:
            print(worker.write_daily_report()); return 0
        origins = set(args.allow_origin)
        for origin in origins:
            parsed = urlparse(origin)
            if parsed.scheme not in {"https", "http"} or not parsed.netloc or parsed.path not in {"", "/"}:
                raise ValueError(f"Invalid exact origin: {origin}")
        token = get_token(worker.data_dir)
        print("Gast Local Brain Worker — loopback only")
        print(f"Endpoint: http://127.0.0.1:{PORT}")
        print(f"Allowed origins: {', '.join(sorted(origins))}")
        print(f"Local token (paste into Gast settings): {token}")
        print(f"Token file: {worker.data_dir / 'service-token'}")
        print("No model downloads or cloud uploads.")
        if args.serve_adapter:
            worker.activate_inference()
            print(f"Adapter inference: http://127.0.0.1:{args.inference_port}/v1/chat/completions")
        scheduler = threading.Thread(target=worker.run, daemon=True, name="gast-brain-scheduler")
        scheduler.start()
        server = ThreadingHTTPServer((args.host, args.port), make_handler(worker, token, origins))
        server.daemon_threads = True
        try:
            server.serve_forever(poll_interval=0.5)
        except KeyboardInterrupt:
            pass
        finally:
            worker.stop(); server.shutdown(); server.server_close()
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

if __name__ == "__main__":
    raise SystemExit(main())
