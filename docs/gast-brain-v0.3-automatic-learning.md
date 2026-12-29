# Gast Brain V0.3 — Automatic conversation learning foundation

## Goal

When a user has explicitly enabled both **Conversation learning** and **Allow automatic training**, Gast automatically captures eligible completed assistant turns from the chat UI. The user does not need to click Helpful or approve every example. The intended operating rhythm is automatic collection and local batch training, followed by a human morning inspection of the run report.

## What this change implements

- Connects the learning pipeline to the actual chat message lifecycle.
- Captures a turn only on the transition from a live assistant response to a completed response. Opening old chat history does not re-collect it.
- Uses the nearest preceding user message and the completed assistant response.
- Uses a stable message-derived ID so a repeated store attempt is deduplicated.
- Requires both existing opt-in switches to be enabled.
- Stores candidates in the existing device-local learning queue.
- Rejects empty/oversized examples, likely API keys, email addresses, phone numbers, and obvious transient error replies.
- Automatically captured examples are marked as queued for training and included in the existing JSONL export. User-correction/helpful examples remain supported.
- Turning off either consent clears the queue, as before.
- Skips research messages and assistant messages with tool calls in this first pass.

## Important boundaries

This is the **automatic capture and chat integration foundation**, not the complete unattended training service yet.

- The queue currently uses browser localStorage. It is device/browser-local and is not encrypted.
- A heuristic privacy filter is not guaranteed anonymization. Do not enable learning for conversations containing sensitive information.
- Capturing an answer does not prove that the answer is correct. The daily report and fixed evaluation suite must check quality, memorization, and regressions.
- The existing Python LoRA runner still starts from an explicitly exported JSONL file. This PR does not yet bridge browser storage to a local desktop training daemon or schedule unattended training.
- No training runs inside the chat request. The next implementation step is a local desktop worker that reads the local queue, trains a new versioned adapter in the background, and writes a report.
- No adapter is promoted automatically. The previous adapter/base model remains the fallback until evaluation and morning inspection pass.
- No cloud upload, provider API key, production change, model download, or merge is part of this PR.

## Morning inspection report (next worker milestone)

The local worker should produce a dated report containing:
- captured / filtered / deduplicated example counts;
- dataset hash and training run ID;
- base model and adapter version;
- train/validation metrics;
- fixed benchmark results against the previous brain;
- multilingual, instruction-following, and safety regressions;
- explicit status: candidate, passed evaluation, rejected, or rolled back.

## Validation

Unit tests cover consent gates, automatic candidate creation, privacy/error filtering, stable-ID deduplication, and automatic export eligibility. They must be executed in CI before this branch is considered verified. No actual model training or device test is claimed by this change.
