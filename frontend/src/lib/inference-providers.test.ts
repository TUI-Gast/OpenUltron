import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  clearInferenceConnection,
  readInferenceConnection,
  readPersonalCloudKey,
  removePersonalCloudKey,
  saveInferenceConnection,
  savePersonalCloudKey,
  fetchProviderModels,
} from './inference-providers';

function createStorage(): Storage {
  const values = new Map<string, string>();
  return {
    get length() { return values.size; },
    clear: () => values.clear(),
    getItem: (key: string) => values.get(key) ?? null,
    key: (index: number) => [...values.keys()][index] ?? null,
    removeItem: (key: string) => { values.delete(key); },
    setItem: (key: string, value: string) => { values.set(key, String(value)); },
  };
}

let localStorageStub: Storage;
let sessionStorageStub: Storage;

beforeEach(() => {
  localStorageStub = createStorage();
  sessionStorageStub = createStorage();
  Object.defineProperty(globalThis, 'window', {
    configurable: true,
    value: { localStorage: localStorageStub, sessionStorage: sessionStorageStub },
  });
  Object.defineProperty(globalThis, 'localStorage', { configurable: true, value: localStorageStub });
  Object.defineProperty(globalThis, 'sessionStorage', { configurable: true, value: sessionStorageStub });
});

afterEach(() => {
  vi.unstubAllGlobals();
  Reflect.deleteProperty(globalThis, 'window');
  Reflect.deleteProperty(globalThis, 'localStorage');
  Reflect.deleteProperty(globalThis, 'sessionStorage');
});

describe('Gast inference connection preferences', () => {
  it('persists non-secret connection settings', () => {
    saveInferenceConnection({
      mode: 'personal-cloud',
      provider: 'gemini',
      model: 'gemini-2.5-flash',
    });
    expect(readInferenceConnection()).toEqual({
      mode: 'personal-cloud',
      provider: 'gemini',
      model: 'gemini-2.5-flash',
    });
  });

  it('keeps personal provider keys in session storage, not local storage', () => {
    savePersonalCloudKey('gemini', 'test-key');
    expect(readPersonalCloudKey('gemini')).toBe('test-key');
    expect(localStorageStub.getItem('gast.inference.secret.v1:gemini')).toBeNull();
    removePersonalCloudKey('gemini');
    expect(readPersonalCloudKey('gemini')).toBeNull();
  });

  it('supports browser keys for all direct cloud providers', async () => {
    const { providerForKeyName, defaultProviderBaseUrl } = await import('./inference-providers');
    const pairs = [
      ['GEMINI_API_KEY', 'gemini'],
      ['OPENAI_API_KEY', 'openai'],
      ['ANTHROPIC_API_KEY', 'anthropic'],
      ['OPENROUTER_API_KEY', 'openrouter'],
      ['ATLASCLOUD_API_KEY', 'atlascloud'],
    ] as const;
    for (const [keyName, provider] of pairs) {
      expect(providerForKeyName(keyName)).toBe(provider);
      savePersonalCloudKey(provider, `test-${provider}`);
      expect(readPersonalCloudKey(provider)).toBe(`test-${provider}`);
      expect(localStorageStub.getItem(`gast.inference.secret.v1:${provider}`)).toBeNull();
    }
    expect(defaultProviderBaseUrl('openai')).toBe('https://api.openai.com/v1');
    expect(defaultProviderBaseUrl('openrouter')).toBe('https://openrouter.ai/api/v1');
  });

  it('discovers models from each provider API shape', async () => {
    const fetchMock = vi.fn<typeof fetch>();
    vi.stubGlobal('fetch', fetchMock);
    fetchMock
      .mockResolvedValueOnce(new Response(JSON.stringify({
        models: [
          { name: 'models/gemini-z', supportedGenerationMethods: ['generateContent'] },
          { name: 'models/embed-only', supportedGenerationMethods: ['embedContent'] },
        ],
      }), { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ data: [{ id: 'claude-test' }] }), { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ data: [{ id: 'gpt-test' }] }), { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ data: [{ id: 'router-test' }] }), { status: 200 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ data: [{ id: 'atlas-test' }] }), { status: 200 }));

    await expect(fetchProviderModels('gemini', 'gemini-key')).resolves.toEqual(['gemini-z']);
    await expect(fetchProviderModels('anthropic', 'anthropic-key')).resolves.toEqual(['claude-test']);
    await expect(fetchProviderModels('openai', 'openai-key')).resolves.toEqual(['gpt-test']);
    await expect(fetchProviderModels('openrouter', 'router-key')).resolves.toEqual(['router-test']);
    await expect(fetchProviderModels('atlascloud', 'atlas-key')).resolves.toEqual(['atlas-test']);

    expect(fetchMock.mock.calls.map(call => call[0])).toEqual([
      'https://generativelanguage.googleapis.com/v1beta/models',
      'https://api.anthropic.com/v1/models?limit=100',
      'https://api.openai.com/v1/models',
      'https://openrouter.ai/api/v1/models',
      'https://api.atlascloud.ai/v1/models',
    ]);
  });

  it('rejects invalid or missing inference endpoints', () => {
    expect(() => saveInferenceConnection({ mode: 'local-ai', model: 'local-model' }))
      .toThrow('Enter your local AI server URL');
    expect(() => saveInferenceConnection({
      mode: 'personal-cloud', provider: 'openai-compatible', model: 'custom-model', baseUrl: 'not-a-url',
    })).toThrow('Enter a valid server URL');
    expect(() => saveInferenceConnection({
      mode: 'personal-cloud', provider: 'openai', model: 'gpt-test',
    })).not.toThrow();
  });

  it('rejects empty keys and missing models', () => {
    expect(() => savePersonalCloudKey('gemini', '  ')).toThrow('Enter an API key');
    expect(() => saveInferenceConnection({
      mode: 'local-ai',
      model: ' ',
      baseUrl: 'http://127.0.0.1:11434/v1',
    })).toThrow('Choose a model');
  });

  it('clears connection metadata', () => {
    saveInferenceConnection({ mode: 'local-ai', model: 'qwen3.5:4b', baseUrl: 'http://127.0.0.1:11434' });
    clearInferenceConnection();
    expect(readInferenceConnection()).toBeNull();
  });
});
