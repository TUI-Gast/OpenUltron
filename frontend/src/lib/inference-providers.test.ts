import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  clearInferenceConnection,
  readInferenceConnection,
  readPersonalCloudKey,
  removePersonalCloudKey,
  saveInferenceConnection,
  savePersonalCloudKey,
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

beforeEach(() => {
  const local = createStorage();
  const session = createStorage();
  vi.stubGlobal('window', { localStorage: local, sessionStorage: session });
  vi.stubGlobal('localStorage', local);
  vi.stubGlobal('sessionStorage', session);
});

afterEach(() => {
  vi.unstubAllGlobals();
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
    expect(localStorage.getItem('gast.inference.secret.v1:gemini')).toBeNull();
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
      expect(localStorage.getItem(`gast.inference.secret.v1:${provider}`)).toBeNull();
    }
    expect(defaultProviderBaseUrl('openai')).toBe('https://api.openai.com/v1');
    expect(defaultProviderBaseUrl('openrouter')).toBe('https://openrouter.ai/api/v1');
  });

  it('rejects empty keys and missing models', () => {
    expect(() => savePersonalCloudKey('gemini', '  ')).toThrow('Enter an API key');
    expect(() => saveInferenceConnection({
      mode: 'local-ai',
      model: ' ',
    })).toThrow('Choose a model');
  });

  it('clears connection metadata', () => {
    saveInferenceConnection({ mode: 'local-ai', model: 'qwen3.5:4b', baseUrl: 'http://127.0.0.1:11434' });
    clearInferenceConnection();
    expect(readInferenceConnection()).toBeNull();
  });
});
