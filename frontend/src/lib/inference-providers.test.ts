import { afterEach, describe, expect, it } from 'vitest';
import {
  clearInferenceConnection,
  readInferenceConnection,
  readPersonalCloudKey,
  removePersonalCloudKey,
  saveInferenceConnection,
  savePersonalCloudKey,
} from './inference-providers';

afterEach(() => {
  localStorage.clear();
  sessionStorage.clear();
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
