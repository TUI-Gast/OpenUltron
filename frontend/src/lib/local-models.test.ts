import { describe, expect, it } from 'vitest';
import { extractBrowserGeneratedText } from './local-models';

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
