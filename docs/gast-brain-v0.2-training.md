# Gast Brain V0.2 — Local LoRA training runner

## Scope

This is an isolated, opt-in training runner. It does not train during chat, read browser storage, call a cloud provider, upload examples, replace the pretrained model, or promote an adapter automatically.

The input must be a JSONL file explicitly exported by the Gast Adaptive Brain review screen. Each line must contain exactly two messages in this order: \`user\`, then \`assistant\`. The user must have enabled both learning consents and approved each example before exporting.

## Install

Use Python 3.11–3.13 in a trusted local environment with enough memory and disk space:

\`\`\`bash
uv sync --extra gast-training
\`\`\`

The optional extra installs PyTorch, Transformers, PEFT, and Accelerate. The base model must already exist locally. No remote model ID is accepted and model loading uses \`local_files_only=True\`.

## Validate first

\`\`\`bash
python scripts/gast_brain/train_lora.py \
  --data /path/to/gast-approved-training-data.jsonl \
  --model /path/to/local/base-model \
  --output /path/to/new/Gast-Brain-V0.2-run-001 \
  --validate-only
\`\`\`

Validation checks the JSONL structure, non-empty prompt/answer pairs, likely secrets and direct identifiers, duplicate examples, and a 10,000-example ceiling. The filter is not guaranteed anonymization: manually inspect the data before training and do not include sensitive conversations.

## Train a new adapter

After validation, run the same command without \`--validate-only\`. The destination must not exist. The runner creates a new LoRA adapter folder and a manifest containing the dataset hash and training settings. It loads only the local base model, does not overwrite its weights, and does not upload data.

Example:

\`\`\`bash
python scripts/gast_brain/train_lora.py \
  --data /path/to/gast-approved-training-data.jsonl \
  --model /path/to/local/base-model \
  --output /path/to/new/Gast-Brain-V0.2-run-001 \
  --epochs 2 \
  --rank 8
\`\`\`

## Important limitations

- This first runner is a controlled engineering baseline, not a claim that training will improve answers.
- A tiny dataset can cause memorization or regressions. Do not treat helpful votes as factual verification.
- Training loss is not a quality benchmark. Compare the original base model and adapter on the same held-out evaluation prompts, including multilingual, instruction-following, refusal, and regression cases.
- Keep the original model and all previous Brain experiments unchanged. Do not point production at the adapter.
- The runner has not been executed against a real model in CI or on a device as part of this change. A successful validation-only run checks the dataset, not model compatibility or training.
- Local storage and exported files are not encrypted by this runner. Keep them on a trusted device and delete them when no longer needed.

## Promotion gate

No automatic promotion exists. A human must review the fixed benchmark, compare base vs adapter, inspect regressions, and explicitly decide whether to create a separate model-registry entry. Never overwrite the base checkpoint.
