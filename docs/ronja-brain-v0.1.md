# Ronja Brain V0.1

This is an experimental, standalone decoder-only Transformer initialized from random weights. It is not connected to the Ronja chat product and does not use a hosted language-model API.

## Scope

- UTF-8 byte tokenizer (256 byte values plus BOS/EOS/PAD reserved IDs).
- Small causal Transformer with learned positional embeddings.
- Next-token training on a local UTF-8 plain-text corpus.
- Deterministic seed, gradient clipping, train/validation loss history, checkpoint export.
- CPU-first unit tests and checkpoint reload/generation smoke test.

## Install

Use Python 3.11–3.13 in a development environment with PyTorch installed:

```bash
python -m pip install pytest
python -m pip install -e '.[ronja-brain]'
```

## Train

Prepare a legally usable, clean UTF-8 text file. Begin with a small educational corpus for pipeline verification; it will not produce a capable assistant.

```bash
python -m ultron.ronja_brain.trainer --data ./data/train.txt --steps 200 --device auto
```

Artifacts are written to `artifacts/ronja-brain-v0.1/`. Keep datasets and generated checkpoints out of Git unless there is a specific reason to version them.

## Evaluate

```bash
python -m ultron.ronja_brain.evaluate --checkpoint artifacts/ronja-brain-v0.1/ronja-brain-v0.1.pt --prompt "Ronja" --tokens 40
```

The generated text is only a smoke test. A falling training loss does not establish general intelligence or useful instruction following. Before any product integration, use held-out validation data, compare against a random/untrained baseline, check for overfitting and memorization, and run a separately authored quality/safety evaluation suite.

## Limitations

This byte tokenizer is intentionally simple and inefficient; multilingual characters consume multiple tokens. V0.1 is a tiny research model, not a practical replacement for a pretrained foundation model. Meaningful pretraining requires a large, licensed, deduplicated corpus and substantial compute. The Chromebook is suitable for editing and lightweight checks, not serious model training.

## Integration gate

Do not route production chat traffic to this model. Integration remains blocked until repeatable training runs, held-out evaluations, checkpoint provenance, and acceptable quality/safety results are documented and reviewed.


## V0.2 answer-focused data pipeline

V0.2 adds structured JSONL records. Each line is one independent example:

```json
{"prompt":"Question: What is 2 plus 3? Answer:","response":" 5.\\n"}
{"prompt":"Question: What is 4 plus 1? Answer:","response":" 5.\\n"}
```

Train using complete-record train/validation splits and response-only loss:

```bash
python -m ultron.ronja_brain.train_v02 --data ./data/examples.jsonl --objective response-only --steps 400
```

Use `--objective all-tokens` for the controlled baseline. The V0.2 comparison runs both objectives with the same model configuration, record split, seed, optimizer, batch size, and number of steps:

```bash
python scripts/ronja_brain_v0_2_comparison.py
```

The report compares response-only validation loss and exact generated answers. Prompt bytes are masked from the training loss in response-only mode; the first response byte is still predicted from the final prompt byte. Each record is kept intact during splitting, and overlong records are rejected rather than silently truncated.

This remains a small synthetic pipeline experiment. Passing CI means the implementation and experiment execute correctly; it does not establish useful assistant capability. Do not increase model size or connect production chat until repeated, diverse held-out evaluations show reliable answer quality and safety.
