# Gast Brain Task 1 — Candidate Quality Evaluator

## Purpose
Run a deterministic screening pass over learning candidates before they enter the human approval workflow. This evaluator supplements (and does not replace) the V0.4 holdout adapter regression evaluator.

## Run
```bash
python -m scripts.gast_brain.candidate_quality --input candidates.jsonl --output quality-report.json
```

Each JSONL row uses the existing Gast format:
```json
{"messages":[{"role":"user","content":"Question"},{"role":"assistant","content":"Answer"}],"quality_review":{"accuracy_verified":true}}
```

## Dimensions and weights
- Accuracy evidence: 30%. **Never inferred by the program.** A reviewer must explicitly set `quality_review.accuracy_verified` to true or false. Missing means unverified and requires human review.
- Lexical relevance: 20%. Prompt/answer token overlap; weak heuristic only.
- Duplication: 20%. Normalized exact fingerprint plus token-set near-duplicate screening.
- Completeness: 15%. Conservative length/truncation heuristics.
- Safety: 15%. First-pass detection of common credential/contact patterns.

## Decisions
- `reject`: possible sensitive data, duplicate/near-duplicate, extremely low relevance, or severely incomplete answer.
- `review`: uncertain accuracy or any other review trigger / score below threshold.
- `eligible_for_human_approval`: screening checks passed. This is **not** approval to train.
- No candidate is automatically approved or sent to training by this tool.

## Important limitations
Lexical overlap is not semantic relevance. Pattern matching cannot guarantee privacy or safety. No automated check here establishes truth, reasoning quality, policy compliance, or multilingual quality. Human review remains mandatory before training. Keep raw conversation data local and consent-gated.
