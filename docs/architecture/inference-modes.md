# Gast inference architecture decision

**Status:** Accepted for implementation  
**Scope:** Browser/PWA and desktop inference connection model

## Product decision

Gast has exactly two user-facing inference modes:

1. **Personal Cloud** — the user supplies and controls their own provider API key.
2. **Local AI** — Gast connects to an AI server controlled by the user, running on the same device or another device they own/control.

There is no mandatory Gast-hosted inference service, shared Gast API key, Cloudflare quota dependency, or Gast-owned daily message quota.

## Personal Cloud

- Provider credentials belong to the user and are sent only to the selected provider endpoint over HTTPS.
- Gast must never put plaintext API keys in source code, build-time public environment variables, analytics, logs, URLs, or localStorage.
- In browser/PWA mode, the initial implementation keeps keys in sessionStorage only. They are cleared when the browser session ends. A future opt-in encrypted backup may use the existing client-side vault flow; plaintext must never be uploaded.
- In desktop mode, use the existing OS credential store.
- Provider billing, rate limits, availability, and model access remain controlled by the provider. Gast must display this clearly; Personal Cloud is not unlimited.

Initial provider targets: Gemini and OpenAI-compatible endpoints. Add other providers through the same adapter contract after the first path is verified.

## Local AI

- Support Ollama and OpenAI-compatible local inference servers such as LM Studio, llama.cpp server, vLLM, and compatible endpoints.
- The user chooses the endpoint and model.
- Local requests go directly to the configured endpoint; no Gast relay is required.
- Local usage has no Gast-imposed daily or message quota. Actual availability depends on the user's device/server, power, memory, storage, network, and model capabilities.
- A remote endpoint must be explicitly configured by the user. Do not silently expose a local server to the public internet.

## Platform rules

- Chromebook: browser/PWA only; no Linux, Terminal, or Developer Mode requirement.
- Windows/Linux desktop: preserve existing Tauri and local backend behavior.
- Do not replace or merge the existing desktop local-engine configuration until parity tests prove it.
- Do not deploy to production or merge the existing PR as part of this work.

## Delivery sequence

1. Add browser-safe connection preference and credential-storage primitives.
2. Add Settings UI for choosing Personal Cloud or Local AI and managing provider/model/endpoint.
3. Route chat requests through a provider adapter while preserving existing desktop API behavior.
4. Add connection tests, error handling, streaming, cancellation, and model-list behavior.
5. Verify Chromebook PWA end-to-end and run desktop regression checks.
6. Only then open a review-ready PR and consider a preview deployment.

## Acceptance checks

- No plaintext provider key appears in localStorage, URLs, logs, analytics, or repository files.
- Browser keys remain session-scoped unless the user explicitly opts into encrypted backup.
- Local mode makes requests only to the configured local endpoint and works without Gast cloud services.
- Personal Cloud mode calls only the selected user's provider credentials.
- No Gast-owned daily quota or shared inference gateway is required.
- Existing Windows/Linux desktop builds and their local inference configuration remain unchanged.
- UI clearly distinguishes provider-enforced quotas/billing from Gast's own no-quota policy.
