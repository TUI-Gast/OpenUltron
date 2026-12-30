import type { ResearchEvent, SSEEvent } from '../types';
import { getBase, authHeaders, isTauri } from './api';
import { timeZoneHeaders } from './timezone';
import { readSSEEvents } from './sse-parser';
import { readInferenceConnection, readPersonalCloudKey, defaultProviderBaseUrl } from './inference-providers';
import { fetchLocalWorkerStatus, localWorkerChatResponse, localWorkerConfigured } from './local-brain-worker';

export interface ChatRequest {
  model: string;
  messages: Array<{ role: string; content: string }>;
  stream: true;
  temperature?: number;
  max_tokens?: number;
}

export async function* streamChat(
  request: ChatRequest,
  signal?: AbortSignal,
): AsyncGenerator<SSEEvent> {
  const base = getBase();
  const response = await fetch(`${base}/v1/chat/completions`, {
    method: 'POST',
    headers: authHeaders({ 'Content-Type': 'application/json', ...timeZoneHeaders() }),
    body: JSON.stringify(request),
    signal,
  });

  if (!response.ok) {
    const detail = await response.text().catch(() => '');
    throw new Error(`Chat request failed: ${response.status}${detail ? ` — ${detail.slice(0, 300)}` : ''}`);
  }

  for await (const event of readSSEEvents(response)) {
    if (event.data === '[DONE]') return;
    yield { event: event.event, data: event.data };
  }
}

export async function* streamResearch(
  query: string,
  model?: string,
  signal?: AbortSignal,
): AsyncGenerator<ResearchEvent> {
  // /api/research is mounted at the server root — strip any trailing /v1
  // from the base so configurations like "http://host:8000/v1" still resolve.
  const base = getBase().replace(/\/v1\/?$/, '');
  const response = await fetch(`${base}/api/research`, {
    method: 'POST',
    headers: authHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify({ query, ...(model ? { model } : {}) }),
    signal,
  });

  if (!response.ok) {
    const detail = await response.text().catch(() => '');
    throw new Error(`Research request failed: ${response.status}${detail ? ` — ${detail.slice(0, 300)}` : ''}`);
  }

  for await (const event of readSSEEvents(response)) {
    if (event.data === '[DONE]') return;
    try {
      const parsed = JSON.parse(event.data) as ResearchEvent;
      yield parsed;
      if (parsed.type === 'done') return;
    } catch {
      // Ignore malformed server events; the next valid event can still complete the stream.
    }
  }
}


/**
 * Browser-direct Personal Cloud / Local AI streaming. No Gast inference relay.
 * OpenAI-compatible servers must allow browser CORS for the Gast origin.
 */
export async function* streamConfiguredChat(
  request: ChatRequest,
  signal?: AbortSignal,
): AsyncGenerator<SSEEvent> {
  // Desktop builds keep provider credentials in the secure backend store and use its authenticated relay.
  // Browser builds use direct provider requests with session-only keys.
  if (isTauri()) {
    yield* streamChat(request, signal);
    return;
  }

  // A connected worker with an approved adapter takes precedence over cloud
  // providers. If it is configured but unreachable, fail closed rather than
  // silently sending this conversation to another service.
  if (localWorkerConfigured()) {
    const status = await fetchLocalWorkerStatus();
    if (status.inference_ready === true) {
      const response = await localWorkerChatResponse(request, signal);
      for await (const event of readSSEEvents(response)) {
        if (event.data === '[DONE]') return;
        yield { event: event.event, data: event.data };
      }
      return;
    }
  }

  const connection = readInferenceConnection();
  if (!connection) {
    yield* streamChat(request, signal);
    return;
  }

  if (connection.mode === 'personal-cloud' && connection.provider === 'gemini') {
    const key = readPersonalCloudKey('gemini');
    if (!key) throw new Error('Gemini key is missing for this browser session. Add it again in Settings.');
    const model = connection.model;
    const url = `https://generativelanguage.googleapis.com/v1beta/models/${encodeURIComponent(model)}:streamGenerateContent?alt=sse`;
    const response = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'x-goog-api-key': key },
      body: JSON.stringify({
        contents: request.messages.filter(m => m.role !== 'system').map(m => ({
          role: m.role === 'assistant' ? 'model' : 'user',
          parts: [{ text: m.content }],
        })),
        ...(request.messages.find(m => m.role === 'system') ? {
          systemInstruction: { parts: [{ text: request.messages.find(m => m.role === 'system')!.content }] },
        } : {}),
        generationConfig: { temperature: request.temperature, maxOutputTokens: request.max_tokens },
      }),
      signal,
    });
    if (!response.ok) {
      const detail = await response.text().catch(() => '');
      throw new Error(`Gemini request failed: ${response.status}${detail ? ` — ${detail.slice(0, 300)}` : ''}`);
    }
    if (!response.body) throw new Error('Gemini returned an empty response stream.');
    for await (const event of readSSEEvents(response)) {
      if (event.data === '[DONE]') return;
      const chunk = JSON.parse(event.data);
      const text = chunk.candidates?.[0]?.content?.parts?.map((p: { text?: string }) => p.text || '').join('') || '';
      if (text) yield { event: undefined, data: JSON.stringify({ choices: [{ delta: { content: text } }] }) };
    }
    return;
  }

  if (connection.mode === 'personal-cloud' && connection.provider === 'anthropic') {
    const key = readPersonalCloudKey('anthropic');
    if (!key) throw new Error('Anthropic key is missing for this browser session. Add it in Settings.');
    const response = await fetch('https://api.anthropic.com/v1/messages', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'x-api-key': key,
        'anthropic-version': '2023-06-01',
        'anthropic-dangerous-direct-browser-access': 'true',
      },
      body: JSON.stringify({
        model: connection.model,
        max_tokens: request.max_tokens ?? 2048,
        stream: true,
        messages: request.messages.filter(m => m.role !== 'system').map(m => ({
          role: m.role === 'assistant' ? 'assistant' : 'user', content: m.content,
        })),
        ...(request.messages.find(m => m.role === 'system')
          ? { system: request.messages.find(m => m.role === 'system')!.content } : {}),
        temperature: request.temperature,
      }),
      signal,
    });
    if (!response.ok) {
      const detail = await response.text().catch(() => '');
      throw new Error(`Anthropic request failed: ${response.status}${detail ? ` — ${detail.slice(0, 300)}` : ''}`);
    }
    if (!response.body) throw new Error('Anthropic returned an empty response stream.');
    for await (const event of readSSEEvents(response)) {
      if (event.data === '[DONE]') return;
      const chunk = JSON.parse(event.data);
      if (event.event === 'error' || chunk.type === 'error') {
        throw new Error(chunk.error?.message || 'Anthropic returned a streaming error.');
      }
      if ((event.event === 'content_block_delta' || chunk.type === 'content_block_delta') &&
          chunk.delta?.type === 'text_delta' && chunk.delta.text) {
        yield { event: undefined, data: JSON.stringify({ choices: [{ delta: { content: chunk.delta.text } }] }) };
      }
    }
    return;
  }

  const baseUrl = (connection.baseUrl || (connection.provider ? defaultProviderBaseUrl(connection.provider) : '')).replace(/\/+$/, '');
  if (!baseUrl) throw new Error('Set the Local AI server URL in Settings.');
  const provider = connection.provider;
  const key = connection.mode === 'personal-cloud' && provider ? readPersonalCloudKey(provider) : null;
  const response = await fetch(`${baseUrl}/chat/completions`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(key ? { Authorization: `Bearer ${key}` } : {}),
    },
    body: JSON.stringify({ ...request, model: connection.model }),
    signal,
  });
  if (!response.ok) { const detail = await response.text().catch(() => ''); throw new Error(`AI provider request failed: ${response.status}${detail ? ` — ${detail.slice(0, 300)}` : ''}`); }
  if (!response.body) throw new Error('AI server returned an empty response stream.');
  for await (const event of readSSEEvents(response)) {
    if (event.data === '[DONE]') return;
    if (event.data) yield { event: event.event, data: event.data };
  }
}
