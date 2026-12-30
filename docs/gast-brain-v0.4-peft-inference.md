# Gast Brain PEFT inference

Gast can serve an explicitly promoted local PEFT/LoRA adapter through vLLM. This is opt-in and separate from the training scheduler.

## Requirements

- A compatible local desktop environment supported by the installed vLLM build.
- The base model already present as a local directory.
- A successfully evaluated and explicitly promoted adapter under the Gast worker data directory.
- The optional Python dependency group: \`uv sync --extra inference-vllm\` (or install vLLM in the same Python environment).

The service does not download the base model or adapter. The vLLM API binds to loopback only at port 8766. The authenticated Gast worker remains on loopback port 8765 and proxies the chat stream, so the browser never talks directly to the model server.

## Start the worker

Run the worker on the desktop that contains the base model and Gast adapter files:

\`\`\`bash
python scripts/gast_brain/local_worker.py \
  --model /absolute/path/to/local-base-model \
  --data-dir ~/.gast/brain \
  --allow-origin https://openultrone.vercel.app \
  --serve-adapter
\`\`\`

Copy the one-time local worker token printed at startup into Gast Settings → Adaptive Brain. Use the worker address \`http://127.0.0.1:8765\`.

The worker reports inference as ready only after vLLM's \`/v1/models\` endpoint lists the fixed \`gast-brain\` adapter model. If the adapter is not yet promoted, inference remains unavailable. Promote a passing candidate from the Adaptive Brain panel; the worker starts vLLM with that adapter. Rollback restarts inference with the previous version (or stops adapter serving when returning to the base model).

## Browser chat routing

When the browser has a configured local worker and its status reports \`inference_ready: true\`, normal chat requests use the local adapter through the worker's authenticated \`/v1/chat/completions\` proxy. The worker fixes the upstream model ID to \`gast-brain\`; the caller cannot select a different local model through this endpoint.

If the worker is reachable but has no promoted adapter, existing configured inference routes remain available. If a configured worker cannot be checked, chat fails closed rather than silently sending the conversation to a cloud provider.

Deep Research remains on its existing backend route.

## Consent behavior

Learning consent controls conversation capture and training data only. Revoking it clears pending examples and blocks future learning captures; it does not disable normal inference with an already promoted adapter. No chat request is added to the learning queue by this inference proxy.

## Limits

vLLM/PEFT compatibility depends on the base architecture, adapter target modules, rank, device, and installed vLLM version. The worker validates the adapter files and rank but cannot guarantee a particular desktop has enough compatible hardware. The test suite uses a fake upstream stream to validate routing and consent boundaries; a real model response must still be verified on a supported desktop before production use.
