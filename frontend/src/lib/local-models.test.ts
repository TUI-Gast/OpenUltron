import { describe, expect, it } from 'vitest';
import { extractBrowserGeneratedText, isLocalModelId, browserModelCatalogue } from './local-models';

describe('browser model output recovery', () => {
  it('extracts the assistant turn from Transformers.js chat output', () => {
    expect(extractBrowserGeneratedText([{
      generated_text: [
        { role: 'user', content: 'Say hello.' },
        { role: 'assistant', content: 'Hello there.' },
      ],
    }])).toBe('Hello there.');
  });

  it('supports runtimes that return generated text as a string', () => {
    expect(extractBrowserGeneratedText([{ generated_text: '  Hello there.  ' }]))
      .toBe('Hello there.');
  });

  it('returns an empty string for malformed or missing output', () => {
    expect(extractBrowserGeneratedText(undefined)).toBe('');
    expect(extractBrowserGeneratedText([])).toBe('');
    expect(extractBrowserGeneratedText([{ generated_text: [] }])).toBe('');
  });

  it('uses the last assistant turn when the result contains multiple turns', () => {
    expect(extractBrowserGeneratedText([{
      generated_text: [
        { role: 'assistant', content: 'Earlier answer.' },
        { role: 'user', content: 'One more thing.' },
        { role: 'assistant', content: 'Final answer.' },
      ],
    }])).toBe('Final answer.');
  });
});

describe('local model provider registry', () => {
  it('recognizes only the two local provider prefixes', () => {
    expect(isLocalModelId('ollama:qwen2.5:0.5b')).toBe(true);
    expect(isLocalModelId('browser:onnx-community/SmolLM2-360M-Instruct')).toBe(true);
    expect(isLocalModelId('gemini-2.5-flash')).toBe(false);
    expect(isLocalModelId('default')).toBe(false);
  });

  it('offers browser models with stable provider ids and descriptions', () => {
    const catalogue = browserModelCatalogue();
    expect(catalogue.length).toBeGreaterThan(0);
    expect(catalogue.every((model) => model.id && model.size && model.description)).toBe(true);
    expect(new Set(catalogue.map((model) => model.id)).size).toBe(catalogue.length);
  });
});
