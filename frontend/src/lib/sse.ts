import type { ResearchEvent, SSEEvent } from '../types';
import { getBase, authHeaders } from './api';
import { timeZoneHeaders } from './timezone';
import { readInferenceConnection, readPersonalCloudKey, defaultProviderBaseUrl } from './inference-providers';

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
    throw new Error(`Chat request failed: ${response.status}`);
  }

  const reader = response.body!.getReader();
  const decoder = new TextDecoder();
  let buffer = '';

  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split('\n');
      buffer = lines.pop() || '';

      let currentEvent: string | undefined;

      for (const line of lines) {
        if (line.startsWith('event: ')) {
          currentEvent = line.slice(7).trim();
        } else if (line.startsWith('data: ')) {
          const data = line.slice(6);
          if (data === '[DONE]') return;
          yield { event: currentEvent, data };
          currentEvent = undefined;
        } else if (line.trim() === '') {
          currentEvent = undefined;
        }
      }
    }
  } finally {
    reader.releaseLock();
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
    throw new Error(`Research request failed: ${response.status}`);
  }

  const reader = response.body!.getReader();
  const decoder = new TextDecoder();
  let buffer = '';

  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split('\n');
      buffer = lines.pop() || '';

      for (const line of lines) {
        if (!line.startsWith('data: ')) continue;
        const data = line.slice(6);
        if (data === '[DONE]') return;
        try {
          const parsed = JSON.parse(data) as ResearchEvent;
          yield parsed;
          if (parsed.type === 'done') return;
        } catch {
          // skip malformed chunks
        }
      }
    }
  } finally {
    reader.releaseLock();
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
    if (!response.ok) throw new Error(`Gemini request failed: ${response.status}`);
    if (!response.body) throw new Error('Gemini returned an empty response stream.');
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    try {
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n');
        buffer = lines.pop() || '';
        for (const line of lines) {
          if (!line.startsWith('data:')) continue;
          const raw = line.slice(5).trim();
          if (!raw || raw === '[DONE]') continue;
          const chunk = JSON.parse(raw);
          const text = chunk.candidates?.[0]?.content?.parts?.map((p: { text?: string }) => p.text || '').join('') || '';
          if (text) yield { event: undefined, data: JSON.stringify({ choices: [{ delta: { content: text } }] }) };
        }
      }
    } finally { reader.releaseLock(); }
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
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    try {
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\\n');
        buffer = lines.pop() || '';
        let eventName = '';
        for (const line of lines) {
          if (line.startsWith('event:')) { eventName = line.slice(6).trim(); continue; }
          if (!line.startsWith('data:')) continue;
          const raw = line.slice(5).trim();
          if (!raw) continue;
          const chunk = JSON.parse(raw);
          if (eventName === 'content_block_delta' && chunk.delta?.type === 'text_delta' && chunk.delta.text) {
            yield { event: undefined, data: JSON.stringify({ choices: [{ delta: { content: chunk.delta.text } }] }) };
          }
        }
      }
    } finally { reader.releaseLock(); }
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
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split('\n');
      buffer = lines.pop() || '';
      for (const line of lines) {
        if (!line.startsWith('data:')) continue;
        const data = line.slice(5).trim();
        if (data === '[DONE]') return;
        if (data) yield { event: undefined, data };
      }
    }
  } finally { reader.releaseLock(); }
}
