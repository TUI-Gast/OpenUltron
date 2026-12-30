# Gast Brain V0.4 — Local automatic training worker

## What this adds

V0.4 connects the V0.3 browser learning queue to a separate local Python service.

- Gast sends each eligible completed conversation to the local worker after the existing two opt-ins are enabled.
- The worker stores interactions in a local append-only JSONL queue and deduplicates stable message IDs.
- The scheduler starts a batch after at least 24 examples are queued and the six-hour interval has elapsed.
- A deterministic 80/20 split reserves holdout examples for evaluation.
- The local LoRA runner writes a new immutable version directory. The base checkpoint is never modified.
- The evaluator compares base-model and candidate-adapter token F1 on held-out captured answers.
- A candidate that passes the narrow screening gate is staged for morning inspection. It is never activated automatically.
- The daily Markdown and JSON report records queue counts, active/previous/candidate versions, and the latest run.
- A manual promotion command preserves the prior version; rollback restores it.

## Requirements

- Python 3.11–3.13.
- A computer that can run PyTorch and Transformers locally.
- An existing local Hugging Face causal-language-model directory. The worker refuses remote model IDs and does not download model files.
- The optional Gast training dependencies installed.
- Gast opened in a browser on the same computer as the local worker. A hosted Gast page can connect to a loopback worker only when its exact origin is allow-listed.

The school Chromebook environment may not support this Python training service if Linux/Python setup is unavailable. The browser-only queue still works, but background fine-tuning requires a local computer that can run the worker.

## Install

From the repository root:

~~~bash
uv pip install -e ".[gast-training]"
~~~

Alternatively install the same optional dependencies from pyproject.toml in an existing virtual environment.

## Start the local worker

Replace the model path with a model directory that is already present on this computer. Use the exact Gast origin shown in the browser address bar, without a page path:

~~~bash
python scripts/gast_brain/local_worker.py \
  --model "/absolute/path/to/local/model" \
  --allow-origin "https://openultrone.vercel.app"
~~~

If Gast is served from a different domain, use that exact origin. Additional origins can be added by repeating --allow-origin. Do not use a wildcard.

The worker:
- binds only to 127.0.0.1:8765 by default;
- rejects non-loopback Host headers;
- requires a random bearer token;
- writes that token to the local data directory with owner-only file permissions where supported;
- prints the token at startup so it can be pasted into Gast Settings → Adaptive Brain;
- stores queue, reports, and versioned adapters under ~/.gast/brain by default.

Paste the printed token into the **Local training worker** section in Gast Settings and choose **Connect worker**. The browser stores this credential in sessionStorage for the current tab session, not localStorage. The worker must be running on the same device as the browser.

## Automatic training behavior

Defaults:
- minimum queue size: 24 examples;
- batch limit: 256 examples;
- holdout: 20%, with at least four holdout rows;
- training interval: six hours;
- morning report: generated after 07:00 in the configured/device timezone.

The scheduler does not run inside a chat response. It uses the existing local model and never calls a cloud provider. When consent is revoked from Gast, the app sends a local revocation request; the worker clears pending examples and terminates an active training subprocess.

You can adjust scheduling without changing source:

~~~bash
python scripts/gast_brain/local_worker.py \
  --model "/absolute/path/to/local/model" \
  --allow-origin "https://openultrone.vercel.app" \
  --min-examples 32 --batch-limit 128 --interval-hours 8 \
  --timezone "Europe/Copenhagen"
~~~

## Morning inspection and version control

Reports are written to:
- ~/.gast/brain/reports/YYYY-MM-DD.md
- ~/.gast/brain/reports/YYYY-MM-DD.json
- each run's versions/<version>/run-report.json

Write today's report immediately:

~~~bash
python scripts/gast_brain/local_worker.py --model "/path/to/model" \
  --data-dir "$HOME/.gast/brain" \
  --allow-origin "https://openultrone.vercel.app" --report-now
~~~

A passing candidate is staged, not activated. After inspecting its run report, promote it explicitly:

~~~bash
python scripts/gast_brain/local_worker.py --model "/path/to/model" \
  --data-dir "$HOME/.gast/brain" \
  --allow-origin "https://openultrone.vercel.app" --promote "VERSION"
~~~

Restore the previous adapter:

~~~bash
python scripts/gast_brain/local_worker.py --model "/path/to/model" \
  --data-dir "$HOME/.gast/brain" \
  --allow-origin "https://openultrone.vercel.app" --rollback
~~~

The current chat inference integration still needs to read brain-state.json and load the selected adapter. This worker records the selected version and rollback state; it does not yet hot-swap Gast's running inference engine.

## Evaluation limitations

The evaluator compares normalized token overlap between generated answers and captured holdout answers. This is a useful regression screen, not a truth checker. The answers are user/model conversation outputs, not verified ground truth. Token F1 does not establish factuality, reasoning, instruction hierarchy, multilingual quality, or safety.

For that reason:
- failed candidates are rejected;
- passing candidates remain staged until morning inspection;
- no automatic promotion occurs;
- the base model and previous adapter remain untouched and available.

## Network and privacy boundaries

- The HTTP service binds only to loopback; it is not a LAN service.
- Exact CORS origin allow-list and a random bearer token are required.
- The service rejects non-loopback Host headers and does not log prompts, answers, or tokens.
- No cloud upload, provider API key, remote model ID, or model download is used.
- Local browser sessionStorage and the local JSONL queue are not encrypted. Anyone with access to the device/account may be able to inspect them.
- Sensitive-data checks are heuristic and cannot guarantee anonymization. Do not enable learning for conversations containing secrets or sensitive personal data.
