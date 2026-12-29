# Gast Adaptive Local Brain V0.1

## Scope

This is an isolated implementation foundation for the pretrained-local-brain and opt-in learning direction. It does not change production, replace existing Brain experiments, download model weights, or start a fine-tuning run.

## Local model policy

The first candidate family is Qwen 3.5, using the existing Gast Ollama model catalogue:

- `qwen3.5:0.8b` — conservative fallback for constrained/unknown devices.
- `qwen3.5:2b` — browser recommendation only when WebGPU and reported device resources are sufficient.
- `qwen3.5:4b` — desktop recommendation only when reported resources are sufficient.

The selector is deliberately conservative. Browser memory reports are approximate, WebGPU availability does not guarantee enough memory, and actual compatibility must be confirmed by a load/probe step. The selector only recommends; it does not silently download or switch models.

## Conversation learning policy

Conversation content is not training data by default. A candidate can be created only when both learning consent and training consent are enabled, and either:

- the user explicitly marks the answer helpful, or
- the user supplies a correction.

Candidates remain unapproved and require a review step. Likely secrets and direct identifiers are rejected rather than being silently added. This first-pass filter is intentionally conservative and is not a guarantee of anonymization.

The model's own answer is never treated as verified ground truth merely because it was generated. Corrections take precedence. Unhelpful answers are excluded.

## Required next integration steps

1. Add a visible opt-in setting for conversation learning and a separate fine-tuning consent.
2. Add a review queue where users can inspect, edit, approve, or delete each candidate.
3. Persist approved examples locally by default; do not upload them to a shared dataset without separate explicit consent.
4. Add a dataset export path that accepts approved examples only.
5. Connect the selector to the existing model selection/loading flow, while retaining manual selection and reporting the reason for the recommendation.
6. Add model-load probes and fallback if the recommended model fails.
7. Run the existing frontend CI, typecheck, unit tests, and a real-device browser test before marking the feature ready.

## Non-goals

- No training after every message.
- No silent collection of user conversations.
- No automatic sharing of user data across accounts.
- No model-weight changes during normal chat.
- No production deployment or changes to `main`.
- No claim that Qwen has already been fine-tuned into Gast.
