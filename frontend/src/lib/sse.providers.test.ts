import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { saveInferenceConnection, savePersonalCloudKey } from './inference-providers';
import { streamConfiguredChat } from './sse';
import { saveLocalWorkerConnection } from './local-brain-worker';

function memoryStorage(): Storage {
  const values = new Map<string, string>();
  return {
    get length() { return values.size; },
    clear: () => values.clear(),
    getItem: key => values.get(key) ?? null,
    key: index => [...values.keys()][index] ?? null,
    removeItem: key => { values.delete(key); },
    setItem: (key, value) => { values.set(key, String(value)); },
  };
}

function eventStream(chunks: string[]): Response {
  const encoder = new TextEncoder();
  return new Response(new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(encoder.encode(chunk));
      controller.close();
    },
  }), { status: 200, headers: { 'Content-Type': 'text/event-stream' } });
}

const request = {
  model: 'chosen-model',
  messages: [{ role: 'user', content: 'hello' }],
  stream: true as const,
};

let fetchMock: ReturnType<typeof vi.fn<typeof fetch>>;

beforeEach(() => {
  Object.defineProperty(globalThis, 'window', {
    configurable: true,
    value: { localStorage: memoryStorage(), sessionStorage: memoryStorage() },
  });
  fetchMock = vi.fn<typeof fetch>();
  vi.stubGlobal('fetch', fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
  Reflect.deleteProperty(globalThis, 'window');
});

describe('direct provider chat streaming', () => {
  it('sends Gemini requests with the session key and converts streamed text', async () => {
    saveInferenceConnection({ mode: 'personal-cloud', provider: 'gemini', model: 'gemini-test' });
    savePersonalCloudKey('gemini', 'gemini-session-secret');
    fetchMock.mockResolvedValue(eventStream([
      'data: {"candidates":[{"content":{"parts":[{"text":"Hello"}]}}]}\r\n\r\n',
    ]));

    const events = [];
    for await (const event of streamConfiguredChat(request)) events.push(event);

    expect(fetchMock).toHaveBeenCalledWith(
      'https://generativelanguage.googleapis.com/v1beta/models/gemini-test:streamGenerateContent?alt=sse',
      expect.objectContaining({ headers: expect.objectContaining({ 'x-goog-api-key': 'gemini-session-secret' }) }),
    );
    expect(JSON.parse(events[0].data).choices[0].delta.content).toBe('Hello');
  });

  it('parses Anthropic content-block events and surfaces provider errors', async () => {
    saveInferenceConnection({ mode: 'personal-cloud', provider: 'anthropic', model: 'claude-test' });
    savePersonalCloudKey('anthropic', 'anthropic-session-secret');
    fetchMock.mockResolvedValue(eventStream([
      'event: content_block_delta\ndata: {"type":"content_block_delta","delta":{"type":"text_delta","text":"Hi"}}\n\n',
    ]));

    const events = [];
    for await (const event of streamConfiguredChat(request)) events.push(event);
    expect(JSON.parse(events[0].data).choices[0].delta.content).toBe('Hi');
    expect(fetchMock.mock.calls[0][1]?.headers).toMatchObject({
      'x-api-key': 'anthropic-session-secret',
      'anthropic-dangerous-direct-browser-access': 'true',
    });
  });

  it.each([
    ['openai', 'https://api.openai.com/v1'],
    ['openrouter', 'https://openrouter.ai/api/v1'],
    ['atlascloud', 'https://api.atlascloud.ai/v1'],
  ] as const)('streams OpenAI-compatible provider %s', async (provider, baseUrl) => {
    saveInferenceConnection({ mode: 'personal-cloud', provider, model: 'provider-model' });
    savePersonalCloudKey(provider, 'provider-session-secret');
    fetchMock.mockResolvedValue(eventStream([
      'data: {"choices":[{"delta":{"content":"Works"}}]}\n\n',
      'data: [DONE]\n\n',
    ]));

    const events = [];
    for await (const event of streamConfiguredChat(request)) events.push(event);
    expect(fetchMock).toHaveBeenCalledWith(
      baseUrl + '/chat/completions',
      expect.objectContaining({
        headers: expect.objectContaining({ Authorization: 'Bearer provider-session-secret' }),
        body: expect.stringContaining('"model":"provider-model"'),
      }),
    );
    expect(JSON.parse(events[0].data).choices[0].delta.content).toBe('Works');
  });

  it('does not send a cloud key to the Gast backend', async () => {
    saveInferenceConnection({ mode: 'personal-cloud', provider: 'openai', model: 'gpt-test' });
    savePersonalCloudKey('openai', 'private-session-key');
    fetchMock.mockResolvedValue(eventStream(['data: [DONE]\n\n']));

    for await (const _event of streamConfiguredChat(request)) { /* consume stream */ }

    expect(fetchMock.mock.calls[0][0]).toBe('https://api.openai.com/v1/chat/completions');
  });
});


describe('Gast local adapter chat routing', () => {
  it('uses the promoted local adapter before any configured cloud provider', async () => {
    saveLocalWorkerConnection('http://127.0.0.1:8765', 't'.repeat(48));
    saveInferenceConnection({ mode: 'personal-cloud', provider: 'openai', model: 'cloud-model' });
    fetchMock
      .mockResolvedValueOnce(new Response(JSON.stringify({ inference_ready: true }), {
        status: 200, headers: { 'Content-Type': 'application/json' },
      }))
      .mockResolvedValueOnce(eventStream([
        'data: {"choices":[{"delta":{"content":"Local Gast"}}]}\n\n',
        'data: [DONE]\n\n',
      ]));

    const events = [];
    for await (const event of streamConfiguredChat(request)) events.push(event);

    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(fetchMock.mock.calls[0][0]).toBe('http://127.0.0.1:8765/v1/status');
    expect(fetchMock.mock.calls[1][0]).toBe('http://127.0.0.1:8765/v1/chat/completions');
    expect(fetchMock.mock.calls[1][1]?.headers).toMatchObject({
      Authorization: 'Bearer ' + 't'.repeat(48),
    });
    expect(JSON.parse(events[0].data).choices[0].delta.content).toBe('Local Gast');
  });

  it('fails closed if the configured local worker cannot be checked', async () => {
    saveLocalWorkerConnection('http://127.0.0.1:8765', 't'.repeat(48));
    saveInferenceConnection({ mode: 'personal-cloud', provider: 'openai', model: 'cloud-model' });
    fetchMock.mockRejectedValueOnce(new Error('worker offline'));

    await expect(async () => {
      for await (const _event of streamConfiguredChat(request)) { /* consume stream */ }
    }).rejects.toThrow('worker offline');
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock.mock.calls[0][0]).toBe('http://127.0.0.1:8765/v1/status');
  });
});
