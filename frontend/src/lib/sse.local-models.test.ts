import { afterEach, describe, expect, it, vi } from 'vitest';

const { localStream } = vi.hoisted(() => ({
  localStream: vi.fn(async function* () {
    yield { event: 'message', data: 'local-token' };
  }),
}));

vi.mock('./api', () => ({
  getBase: () => 'https://api.example.test',
  authHeaders: () => ({}),
}));

vi.mock('./timezone', () => ({
  timeZoneHeaders: () => ({}),
}));

vi.mock('./local-models', () => ({
  isLocalModelId: (id: string) => id.startsWith('ollama:') || id.startsWith('browser:'),
  localModelManager: { stream: localStream },
}));

import { streamChat } from './sse';
import { localModelManager } from './local-models';

describe('local model chat routing', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    localStream.mockClear();
  });

  it.each([
    'ollama:qwen2.5:0.5b',
    'browser:onnx-community/SmolLM2-360M-Instruct',
  ])('streams %s through its local provider without calling the hosted API', async (model) => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch');
    const request = {
      model,
      messages: [{ role: 'user', content: 'Hello' }],
      stream: true as const,
    };
    const events = [];

    for await (const event of streamChat(request)) events.push(event);

    expect(events).toEqual([{ event: 'message', data: 'local-token' }]);
    expect(localModelManager.stream).toHaveBeenCalledWith(model, request.messages, undefined);
    expect(fetchSpy).not.toHaveBeenCalled();
  });
});
