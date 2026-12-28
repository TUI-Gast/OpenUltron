import { afterEach, describe, expect, it, vi } from 'vitest';
import { canonicalBrowserModelId, extractBrowserGeneratedText, formatBrowserMessages, isLocalModelId, browserModelCatalogue, getBrowserRuntimeCapabilities, getAutomaticBrowserModel, listBrowserModels, listOllamaModels, orderModelsForLocalOllama } from './local-models';

describe('browser model output recovery', () => {
  it('formats messages for a tokenizer without a chat template', () => {
    expect(formatBrowserMessages([
      { role: 'system', content: 'Be concise.' },
      { role: 'user', content: 'Hi' },
    ])).toBe('<|im_start|>system\nBe concise.<|im_end|>\n<|im_start|>user\nHi<|im_end|>\n<|im_start|>assistant\n');
  });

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
  it('migrates the retired SmolLM2 repository ID to the ONNX repository', () => {
    expect(canonicalBrowserModelId('onnx-community/SmolLM2-360M-Instruct'))
      .toBe('onnx-community/SmolLM2-360M-Instruct-ONNX');
    expect(canonicalBrowserModelId('onnx-community/SmolLM2-360M-ONNX'))
      .toBe('onnx-community/SmolLM2-360M-Instruct-ONNX');
    expect(canonicalBrowserModelId('PengZhang424242/SmolLM2-360M-Instruct-ONNX'))
      .toBe('onnx-community/SmolLM2-360M-Instruct-ONNX');
    expect(canonicalBrowserModelId('browser:onnx-community/SmolLM2-360M-ONNX'))
      .toBe('browser:onnx-community/SmolLM2-360M-Instruct-ONNX');
  });

  it('migrates a saved legacy browser registration and deduplicates it', () => {
    const values = new Map<string, string>([[
      'ronja-browser-models-v1',
      JSON.stringify([
        'onnx-community/SmolLM2-360M-Instruct',
        'onnx-community/SmolLM2-360M-ONNX',
      ]),
    ]]);
    const storage = {
      getItem: (key: string) => values.get(key) ?? null,
      setItem: (key: string, value: string) => values.set(key, value),
    };
    vi.stubGlobal('localStorage', storage);

    expect(listBrowserModels().map((model) => model.id)).toEqual([
      'browser:onnx-community/SmolLM2-360M-Instruct-ONNX',
    ]);
    expect(JSON.parse(values.get('ronja-browser-models-v1') || '[]')).toEqual([
      'onnx-community/SmolLM2-360M-Instruct-ONNX',
    ]);
  });

  it('recognizes only the two local provider prefixes', () => {
    expect(isLocalModelId('ollama:qwen2.5:0.5b')).toBe(true);
    expect(isLocalModelId('browser:onnx-community/SmolLM2-360M-Instruct-ONNX')).toBe(true);
    expect(isLocalModelId('gemini-2.5-flash')).toBe(false);
    expect(isLocalModelId('default')).toBe(false);
  });

  it('defaults to the official instruction-tuned SmolLM2 ONNX checkpoint', () => {
    expect(browserModelCatalogue()[0].id).toBe('onnx-community/SmolLM2-360M-Instruct-ONNX');
  });

  it('offers browser models with stable provider ids and descriptions', () => {
    const catalogue = browserModelCatalogue();
    expect(catalogue.length).toBeGreaterThan(0);
    expect(catalogue.every((model) => model.id && model.size && model.description)).toBe(true);
    expect(new Set(catalogue.map((model) => model.id)).size).toBe(catalogue.length);
  });
});

describe('local model ordering', () => {
  it('prefers installed Ollama models, then hosted models, then browser fallback', () => {
    const model = (id: string, owned_by: string) => ({
      id, object: 'model', created: 0, owned_by,
    });
    const ordered = orderModelsForLocalOllama(
      [
        model('browser:small', 'browser-local'),
        model('ollama:qwen2.5:3b', 'ollama-local'),
      ],
      [model('cloud-model', 'hosted')],
    );
    expect(ordered.map((entry) => entry.id)).toEqual([
      'ollama:qwen2.5:3b',
      'cloud-model',
      'browser:small',
    ]);
  });
});

describe('Ollama local engine', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('discovers installed models from the configured local Ollama endpoint', async () => {
    vi.stubGlobal('localStorage', { getItem: () => null });
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({
      models: [{ name: 'qwen2.5:0.5b', modified_at: '2026-01-01T00:00:00Z' }],
    }), { status: 200, headers: { 'Content-Type': 'application/json' } }));
    vi.stubGlobal('fetch', fetchMock);

    const models = await listOllamaModels();

    expect(fetchMock).toHaveBeenCalledWith(
      'http://localhost:11434/api/tags',
      expect.objectContaining({ signal: expect.any(AbortSignal) }),
    );
    expect(models.map((model) => model.id)).toEqual(['ollama:qwen2.5:0.5b']);
    expect(models[0].owned_by).toBe('ollama-local');
  });

  it('turns browser network/CORS failures into actionable Ollama guidance', async () => {
    vi.stubGlobal('localStorage', { getItem: () => null });
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')));

    await expect(listOllamaModels()).rejects.toThrow('OLLAMA_ORIGINS');
  });
});

describe('browser runtime capability detection', () => {
  it('detects WebAssembly and selects an automatic browser fallback on supported devices', () => {
    const capabilities = getBrowserRuntimeCapabilities();
    expect(capabilities.wasm).toBe(true);
    expect(capabilities.supported).toBe(true);
    expect(['webgpu', 'wasm']).toContain(capabilities.preferredDevice);
    expect(getAutomaticBrowserModel()?.id).toBe('browser:onnx-community/SmolLM2-360M-Instruct-ONNX');
  });
});
