# Gast Adaptive Local Brain V0.1

## Implemented in this branch

- Conservative Qwen 3.5 model recommendation based on runtime, reported memory, CPU threads, and WebGPU availability.
- Recommendation is advisory only. Gast does not silently download, switch, or load a model.
- Separate opt-ins for conversation learning and use in future fine-tuning.
- Assistant replies expose explicit **Helpful — teach Gast** and **Correct this answer** actions only when both consents are enabled.
- Candidate examples are stored locally in browser/device storage and are not uploaded or shared.
- Candidates remain unapproved until the user inspects them in Settings.
- Review queue supports editing, approval, individual deletion, and deletion of the entire queue.
- Editing an example removes its approval so it must be reviewed again.
- JSONL export includes approved examples only and is disabled unless both consents remain enabled.
- First-pass sensitive-data checks reject likely API keys, email addresses, and phone numbers. This filter is not guaranteed anonymization.

## Learning rules

Conversation content is not training data by default. A candidate is created only after the user explicitly marks an answer helpful or supplies a correction, with both learning and fine-tuning consent enabled.

A model-generated answer is not treated as verified ground truth just because the model produced it. User corrections take priority. Unhelpful answers are excluded.

Disabling either consent clears the local candidate queue. Browser local storage is not encrypted; users should not enable collection on shared or untrusted devices.

## Remaining integration work

1. Connect the recommendation to Gast's actual local model picker, but only select a model that is present and compatible.
2. Add real model-load probes and fallback if the recommended model fails.
3. Add a training runner that consumes only the approved JSONL export and writes a new versioned Gast Brain checkpoint.
4. Benchmark the pretrained and fine-tuned versions on a fixed evaluation set before promoting any model.
5. Run frontend CI and a real-device browser/desktop verification. The current PR is stacked on the personal-cloud foundation branch, while the repository's existing frontend workflow only runs for PRs targeting `main`; no CI run has been recorded for this stacked PR yet.

## Non-goals

- No training after every message.
- No silent collection of user conversations.
- No automatic sharing of user data across accounts.
- No model-weight changes during normal chat.
- No production deployment or changes to `main`.
- No claim that Qwen has already been fine-tuned into Gast.
