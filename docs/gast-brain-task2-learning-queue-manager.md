# Gast Brain Task 2 — Learning Queue Manager

## Purpose
A local, consent-gated queue between conversation capture and training-data export. This component is separate from the chat runtime and does not start training.

## Safety and approval rules
- A candidate is accepted only when `learning_consent=true` is explicitly supplied.
- New candidates always start as `pending`, unless Task 1 quality screening rejects them.
- Duplicate candidate fingerprints are not added twice.
- Approval requires a named human reviewer and explicit Task 1 accuracy verification.
- If Task 1 flags a candidate for review, the reviewer must add a note.
- Rejected items cannot be approved or silently re-opened.
- Export includes only consented, explicitly approved, accuracy-verified records.
- Queue history records add/approve/reject events. The JSON file is written atomically.
- Keep the queue on a trusted local filesystem; it contains conversation text. Do not commit real user conversations or secrets to the repository.

This is a local single-process JSON queue, not a multi-user database or distributed lock service. Back it up securely and do not point concurrent workers at the same queue file.

## CLI
Add a candidate JSON file:
```bash
python -m scripts.gast_brain.learning_queue --queue ./gast-learning-queue.json add --candidate ./candidate.json
```

List pending candidates:
```bash
python -m scripts.gast_brain.learning_queue --queue ./gast-learning-queue.json list --status pending
```

Approve after human review:
```bash
python -m scripts.gast_brain.learning_queue --queue ./gast-learning-queue.json approve --id CANDIDATE_FINGERPRINT --reviewer REVIEWER_ID --note "Reviewed against trusted source"
```

Reject:
```bash
python -m scripts.gast_brain.learning_queue --queue ./gast-learning-queue.json reject --id CANDIDATE_FINGERPRINT --reviewer REVIEWER_ID --note "Reason"
```

Export approved records for a separately controlled training process:
```bash
python -m scripts.gast_brain.learning_queue --queue ./gast-learning-queue.json export-approved --output ./approved-training.jsonl
```

The exported JSONL uses the existing two-message `messages` format. Export is not training; downstream training must independently validate data and use a holdout benchmark before publishing a brain version.

## Verification
Run the focused tests with:
```bash
pytest tests/gast_brain/test_learning_queue.py tests/gast_brain/test_candidate_quality.py
```
