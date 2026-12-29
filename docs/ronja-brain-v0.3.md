# Ronja Brain V0.3 — controlled natural-language experiment

V0.3 keeps the V0.2 model architecture and the response-only training objective. It adds a small, human-authored natural-language training pool and a separately authored, fixed benchmark.

## Dataset design

- `data/ronja-brain/v0.3/train.jsonl` is the training pool. It covers science explanations, everyday arithmetic, language transformations, classification, source-checking, practical reasoning, and communication.
- `data/ronja-brain/v0.3/benchmark.jsonl` is the fixed evaluation set. It has distinct examples across science, word problems, language, reasoning, classification, communication, and uncertainty.
- The benchmark is never supplied to the trainer. The training pool is split by whole records into optimization and internal validation sets with seed 42.
- CI checks exact normalized prompt and response overlap, unique benchmark IDs, schema, and whether every example fits the existing context window.
- These are curated educational examples, not a representative sample of real conversations. Similar concepts can still occur across splits; no claim of semantic independence is made.

## Run

Install the existing Ronja Brain dependencies, then run:

```bash
python scripts/ronja_brain_v0_3_benchmark.py
```

The runner uses CPU, seed 42, response-only loss, learning rate 0.001, batch size 8, 160 steps, and the unchanged `BrainConfig`. It reports an untrained baseline and trained results, including exact-match rate and teacher-forced response loss overall and by category. The report is written to `artifacts/ronja-brain-v0.3/benchmark-report.json`.

## Interpretation and limits

Exact match is strict; it does not score semantically correct paraphrases. Teacher-forced loss is not generated-answer quality. The benchmark is small and fixed, so its score only describes performance on these authored examples. It does not establish general intelligence, broad reasoning, safety, or production readiness.

Do not use the benchmark as training data or tune repeatedly against it. If the results motivate changes, create a new versioned benchmark and preserve this one as a historical comparison. Do not increase model dimensions based on a single score. First repeat runs and inspect per-category errors, training-vs-held-out gaps, data quality, and optimization stability. Production integration remains blocked.
