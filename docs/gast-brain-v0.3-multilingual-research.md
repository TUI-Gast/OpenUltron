# Gast Brain V0.3 — Multilingual Research

**Status:** Research setup only — no multilingual dataset has been imported and no new training run has started.

This is a new, isolated research track. It does not replace or rewrite the existing Ronja/Gast Brain V0.1, V0.2, or V0.3 experiments. The existing V0.3 controlled natural-language benchmark remains a historical baseline and must not be modified as part of this work.

## Branch isolation

- Research branch: `research/gast-brain-v0.3-multilingual`
- Created from the existing `feat/ronja-brain-v0.3` commit so the research branch starts with the current Brain code and benchmark.
- Keep all original experiment branches, commits, datasets, benchmark files, and reports unchanged.
- Do not merge this branch into `main`, deploy it, or replace a production model without explicit review and passing evaluation.
- New multilingual assets must use new paths. Never overwrite `data/ronja-brain/v0.3/` or its benchmark.

## Research goal

Investigate whether a single multilingual model can learn useful instruction-following patterns across these 11 written-language targets:

| Language | Dataset language code |
|---|---|
| English | `eng` |
| Spanish | `spa` |
| Nepali | `npi` |
| Danish | `dan` |
| Japanese | `jpn` |
| Korean | `kor` |
| Chinese | `zho` |
| Hindi | `hin` |
| German | `deu` |
| French | `fra` |
| Russian | `rus` |

Hinglish is a separate code-switching target. It is not a standalone language code in the selected Aya dataset and requires a separately sourced, reviewed set of mixed Hindi-English examples. Do not label ordinary Hindi or English records as Hinglish.

The goal is shared multilingual capability, not 11 independent models. Language coverage and quality must be measured per language; an overall average must not hide a weak language.

## Candidate data source

Primary candidate: [CohereLabs/aya_dataset](https://huggingface.co/datasets/CohereLabs/aya_dataset).

The dataset card describes a public Apache-2.0 dataset with prompt/response-style records and broad multilingual coverage. Before importing any rows, the pipeline must re-check the live dataset card, configuration, file-level metadata, and license at the exact revision used. Preserve source attribution and revision metadata with every processed shard.

Expected fields include `inputs`, `targets`, and language metadata. Convert only validated `inputs` and `targets` into the Brain prompt/response format. Drop `user_id` and all unnecessary identifiers; do not use the demographics configuration.

FLORES/FLORES+ must not be used as training data: its dataset documentation identifies it as an evaluation resource. It may be considered for evaluation only after checking its access conditions and license.

## Data preparation requirements

1. Pin the source dataset revision and record its license, configuration, download date, and source row identifiers needed for reproducibility (keep identifiers in a private processing manifest only if necessary; never train on them).
2. Keep only the selected language codes. Build Hinglish from a separately licensed and reviewed source.
3. Validate non-empty prompt/response text, Unicode decoding, language labels, and reasonable record lengths.
4. Remove exact duplicates and near-duplicates before splitting. Avoid retaining names, contact details, account identifiers, or other unnecessary personal information.
5. Apply age-appropriate content filtering. Exclude unsafe instructions, sexual content, graphic violence, personal data, and low-quality or malformed records.
6. Balance sampling across languages and task types. Report source counts and retained counts per language; do not silently oversample a language to disguise low source coverage.
7. Split by source record/group before training to prevent duplicates or related variants crossing train and evaluation splits.
8. Keep a separate, fixed multilingual evaluation set. Never train on it, select checkpoints against it repeatedly, or silently change its contents.

## Model/tokenization constraint — blocking issue

The current Brain experiment uses a UTF-8 byte tokenizer and a small fixed context window (the existing V0.3 configuration uses `block_size=128`). Unicode characters may consume multiple UTF-8 bytes, so this is not equivalent to 128 characters or words. Real Aya prompts and responses can be much longer than the current context.

Therefore, do **not** feed Aya rows directly into the current trainer or silently truncate them. First measure token/byte-length distributions by language and task. Then run a separate, controlled feasibility study comparing safe record selection/chunking with an appropriately longer-context tokenizer/model. Any change to tokenizer, context, model architecture, or objective must be versioned and measured against the unchanged baseline. Keep the existing 48-token generation limitation recorded as a known measurement issue where applicable; do not quietly change it during a baseline comparison.

A randomly initialized tiny byte-level model is not expected to acquire broad multilingual competence from a small dataset. The research must distinguish learning the data format from genuine held-out language generalization. Consider established pretrained multilingual base models and parameter-efficient fine-tuning as a separate option; document model license, hardware requirements, and realistic free compute limits before selecting one.

## Required evaluation

- Report exact-match and semantic/quality review separately; exact match alone is insufficient for multilingual paraphrases.
- Report held-out metrics per language and per task, plus an overall macro-average.
- Include native or fluent human review for Nepali, Danish, Japanese, Korean, Chinese, Hindi, Hinglish, German, French, Russian, Spanish, and English where feasible. Mark languages without adequate review as unverified.
- Measure train/validation gaps, data leakage, malformed output rate, language drift, and response quality.
- Keep prompts and expected answers in a versioned evaluation set that is not exposed to the trainer.
- Compare to a no-training baseline and retain reproducible seeds, configs, checkpoints, and machine-readable reports.

## Training framework investigation

Evaluate these open-source tools only after the data/model feasibility check:

- LLaMA-Factory
- Axolotl
- Unsloth
- Hugging Face TRL
- torchtune
- LitGPT
- nanoGPT (useful for educational experiments, not a shortcut to multilingual competence)

Choose one path based on the selected base model, available hardware, license compatibility, and reproducibility. Do not add all frameworks as dependencies. No paid API or cloud training spend is authorized by this plan.

## Phases and completion gates

1. **Repository isolation:** create this branch and this research record; preserve all existing experiments.
2. **Data audit:** re-verify source license/revision and produce per-language row/length/quality statistics without committing raw personal data.
3. **Preprocessing:** implement a deterministic, tested pipeline with deduplication, filtering, language balancing, provenance, and leakage-resistant splits.
4. **Context/model feasibility:** resolve the byte/context limitation without changing the historical baseline.
5. **Small pilot:** run a capped, reproducible pilot only after the previous gates pass.
6. **Evaluation:** test held-out data per language and obtain human review where possible.
7. **Decision:** publish results and limitations. Only propose integration if the multilingual pilot demonstrates reliable held-out gains.

## Current state

- [x] Separate research branch created.
- [x] Existing Brain V0.3 code and benchmark retained as the branch starting point.
- [x] Research scope and preservation rules documented.
- [ ] Live source license/revision re-check at import time.
- [ ] Data audit and language/length statistics.
- [ ] Safe preprocessing pipeline and tests.
- [ ] Tokenizer/context feasibility decision.
- [ ] Training-framework/base-model selection.
- [ ] Multilingual pilot.
- [ ] Held-out evaluation and human review.

**No multilingual data has been imported, no model has been trained, and no production behavior has changed.**
