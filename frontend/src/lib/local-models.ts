/**
 * Independent local inference providers.
 *
 * Ollama runs on a user's own machine. Browser models run in the current
 * browser tab through Transformers.js/ONNX Runtime. Neither provider changes
 * the configured cloud API URL or credentials.
 */
import type { ModelInfo } from '../types';

export const OLLAMA_MODEL_PREFIX = 'ollama:';
export const BROWSER_MODEL_PREFIX = 'browser:';
const OLLAMA_DEFAULT_URL = 'http://localhost:11434';
const PROVIDER_SETTINGS_KEY = 'ronja-local-providers-v1';
const BROWSER_MODELS_KEY = 'ronja-browser-models-v1';
const DEFAULT_BROWSER_MODEL = 'onnx-community/SmolLM2-360M-Instruct-ONNX';
const LEGACY_BROWSER_MODEL_IDS: Record<string, string> = {
  // The old ONNX repo is the base pretrained checkpoint, not the chat-tuned model.
  'onnx-community/SmolLM2-360M-ONNX': DEFAULT_BROWSER_MODEL,
  'onnx-community/SmolLM2-360M-Instruct': DEFAULT_BROWSER_MODEL,
  'PengZhang424242/SmolLM2-360M-Instruct-ONNX': DEFAULT_BROWSER_MODEL,
};

/** Normalize persisted/older browser model IDs before selection or inference. */
export function canonicalBrowserModelId(model: string): string {
  const hasPrefix = model.startsWith(BROWSER_MODEL_PREFIX);
  const rawModel = hasPrefix ? model.slice(BROWSER_MODEL_PREFIX.length) : model;
  const canonical = LEGACY_BROWSER_MODEL_IDS[rawModel] || rawModel;
  return hasPrefix ? `${BROWSER_MODEL_PREFIX}${canonical}` : canonical;
}
const BROWSER_CATALOGUE = [
  {
    id: DEFAULT_BROWSER_MODEL,
    size: 'Very small',
    description: 'Instruction-tuned SmolLM2 chat model; downloads on first use.',
  },
  {
    id: 'onnx-community/Qwen2.5-0.5B-Instruct',
    size: 'Small',
    description: 'A larger alternative for devices with more available memory.',
  },
];

type ProviderSettings = { ollamaUrl: string };
type Progress = (event: { status?: string; progress?: number; file?: string }) => void;
type ChatMessage = { role: string; content: string };
type TransformersPipeline = ((input: ChatMessage[] | string, options: Record<string, unknown>) => Promise<any>) & {
  tokenizer: any;
  dispose?: () => Promise<void>;
};

const browserPipelines = new Map<string, TransformersPipeline>();

function readSettings(): ProviderSettings {
  try {
    const saved = JSON.parse(localStorage.getItem(PROVIDER_SETTINGS_KEY) || '{}');
    return { ollamaUrl: String(saved.ollamaUrl || OLLAMA_DEFAULT_URL).replace(/\/+$/, '') };
  } catch {
    return { ollamaUrl: OLLAMA_DEFAULT_URL };
  }
}

export function getOllamaUrl(): string {
  return readSettings().ollamaUrl;
}

async function fetchOllama(path: string, init?: RequestInit): Promise<Response> {
  try {
    return await fetch(`${getOllamaUrl()}${path}`, init);
  } catch (error) {
    if (error instanceof TypeError) {
      throw new Error(
        'Ollama could not be reached from this browser. Check the server URL and CORS settings (OLLAMA_ORIGINS), and allow local-network access if your browser asks.',
      );
    }
    throw error;
  }
}

export type BrowserRuntimeCapabilities = {
  secureContext: boolean;
  webgpu: boolean;
  wasm: boolean;
  supported: boolean;
  preferredDevice: 'webgpu' | 'wasm';
  deviceMemoryGB: number | null;
  hardwareConcurrency: number;
};

/** Detect capabilities directly; blocked diagnostic pages and extensions are not required. */
export function getBrowserRuntimeCapabilities(): BrowserRuntimeCapabilities {
  const secureContext = typeof window !== 'undefined' && window.isSecureContext;
  const browserNavigator = typeof navigator !== 'undefined' ? navigator : undefined;
  const webgpu = !!secureContext && !!browserNavigator && 'gpu' in browserNavigator;
  const wasm = typeof WebAssembly !== 'undefined';
  const deviceMemory = browserNavigator && 'deviceMemory' in browserNavigator
    ? Number((browserNavigator as Navigator & { deviceMemory?: number }).deviceMemory) || null
    : null;
  return {
    secureContext,
    webgpu,
    wasm,
    supported: wasm,
    preferredDevice: webgpu ? 'webgpu' : 'wasm',
    deviceMemoryGB: deviceMemory,
    hardwareConcurrency: browserNavigator?.hardwareConcurrency || 1,
  };
}

/** A selectable fallback appears only when the browser has a usable inference runtime. */
export function getAutomaticBrowserModel(): ModelInfo | null {
  const capabilities = getBrowserRuntimeCapabilities();
  if (!capabilities.supported || (capabilities.deviceMemoryGB !== null && capabilities.deviceMemoryGB < 2)) {
    return null;
  }
  return {
    id: `${BROWSER_MODEL_PREFIX}${DEFAULT_BROWSER_MODEL}`,
    object: 'model',
    created: 0,
    owned_by: 'browser-local',
  };
}

export function saveOllamaUrl(url: string): void {
  const parsed = new URL(url.trim());
  if (!['http:', 'https:'].includes(parsed.protocol)) {
    throw new Error('Ollama URL must use HTTP or HTTPS.');
  }
  localStorage.setItem(PROVIDER_SETTINGS_KEY, JSON.stringify({ ollamaUrl: parsed.origin }));
}

function readInstalledBrowserModels(): string[] {
  try {
    const value = JSON.parse(localStorage.getItem(BROWSER_MODELS_KEY) || '[]');
    if (!Array.isArray(value)) return [];
    const models = [...new Set(value
      .filter((item): item is string => typeof item === 'string')
      .map((item) => canonicalBrowserModelId(item)))];
    if (JSON.stringify(value) !== JSON.stringify(models)) {
      localStorage.setItem(BROWSER_MODELS_KEY, JSON.stringify(models));
    }
    return models;
  } catch {
    return [];
  }
}

function rememberBrowserModel(model: string): void {
  const models = new Set(readInstalledBrowserModels());
  models.add(model);
  localStorage.setItem(BROWSER_MODELS_KEY, JSON.stringify([...models]));
}

function forgetBrowserModel(model: string): void {
  localStorage.setItem(BROWSER_MODELS_KEY, JSON.stringify(readInstalledBrowserModels().filter((id) => id !== model)));
}

export function browserModelCatalogue(): Array<{ id: string; size: string; description: string }> {
  return BROWSER_CATALOGUE;
}

export async function listOllamaModels(): Promise<ModelInfo[]> {
  const response = await fetchOllama('/api/tags', { signal: AbortSignal.timeout(8000) });
  if (!response.ok) throw new Error(`Ollama returned HTTP ${response.status}`);
  const data = await response.json();
  if (!Array.isArray(data.models)) {
    throw new Error('Ollama returned an unexpected model-list response.');
  }
  return data.models.map((model: { name: string; modified_at?: string }) => ({
    id: `${OLLAMA_MODEL_PREFIX}${model.name}`,
    object: 'model',
    created: model.modified_at ? Math.floor(new Date(model.modified_at).getTime() / 1000) : 0,
    owned_by: 'ollama-local',
  }));
}

/** Put installed Ollama models first so a connected local engine becomes the default choice. Keep hosted models available, and browser inference as the final fallback. */
export function orderModelsForLocalOllama(
  localModels: ModelInfo[],
  remoteModels: ModelInfo[],
): ModelInfo[] {
  const ollama = localModels.filter((model) => model.owned_by === 'ollama-local');
  const browser = localModels.filter((model) => model.owned_by === 'browser-local');
  const otherLocal = localModels.filter(
    (model) => model.owned_by !== 'ollama-local' && model.owned_by !== 'browser-local',
  );
  return [...ollama, ...remoteModels, ...otherLocal, ...browser];
}

export function listBrowserModels(): ModelInfo[] {
  return readInstalledBrowserModels().map((id) => ({
    id: `${BROWSER_MODEL_PREFIX}${id}`,
    object: 'model',
    created: 0,
    owned_by: 'browser-local',
  }));
}

export async function downloadOllamaModel(
  model: string,
  onProgress?: (progress: number, status: string) => void,
): Promise<void> {
  const response = await fetchOllama('/api/pull', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name: model, stream: true }),
  });
  if (!response.ok) {
    const detail = await response.text().catch(() => '');
    throw new Error(
      detail || `Ollama download failed (${response.status}). Check that Ollama is running and allows this site in OLLAMA_ORIGINS.`,
    );
  }
  if (!response.body) throw new Error('Ollama did not provide download progress.');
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
        if (!line.trim()) continue;
        const event = JSON.parse(line);
        const progress = event.total > 0 ? Math.round((event.completed / event.total) * 100) : 0;
        onProgress?.(progress, event.status || 'Downloading');
        if (event.error) throw new Error(event.error);
      }
    }
  } finally {
    reader.releaseLock();
  }
}

async function loadTransformersModule(): Promise<any> {
  // CDN import keeps the large ONNX runtime out of the initial app bundle.
  // Transformers.js stores fetched model assets in the browser's model cache.
  const moduleUrl = 'https://cdn.jsdelivr.net/npm/@huggingface/transformers@3.8.1';
  return import(/* @vite-ignore */ moduleUrl);
}

async function loadBrowserPipeline(model: string, onProgress?: Progress): Promise<TransformersPipeline> {
  // Normalize old saved selections at the last boundary before Transformers.js
  // constructs Hugging Face asset URLs.
  model = canonicalBrowserModelId(model);
  const cached = browserPipelines.get(model);
  if (cached) return cached;
  const { pipeline } = await loadTransformersModule();
  const capabilities = getBrowserRuntimeCapabilities();
  const load = (device: 'webgpu' | 'wasm') => pipeline('text-generation', model, {
    device,
    dtype: 'q4',
    progress_callback: onProgress,
  }) as Promise<TransformersPipeline>;

  let generator: TransformersPipeline;
  if (capabilities.webgpu) {
    try {
      generator = await load('webgpu');
    } catch {
      // WebGPU can be exposed but unavailable for this model/device. Retry
      // with WASM rather than making the entire browser provider unusable.
      try {
        generator = await load('wasm');
      } catch (wasmError) {
        const detail = wasmError instanceof Error ? wasmError.message : String(wasmError);
        if (/unauthorized|\b401\b|\b403\b|\b404\b|not found|access to file/i.test(detail)) {
          throw new Error(`Gast could not access the model files for ${model} on Hugging Face. The model repository or file path may be incorrect, private, or unavailable. ${detail}`);
        }
        throw new Error(`Browser model failed on WebGPU and WASM. ${detail}`);
      }
    }
  } else if (capabilities.wasm) {
    generator = await load('wasm');
  } else {
    throw new Error('This browser does not support WebAssembly inference.');
  }
  browserPipelines.set(model, generator);
  rememberBrowserModel(model);
  return generator;
}

export async function downloadBrowserModel(model: string, onProgress?: Progress): Promise<void> {
  await loadBrowserPipeline(model, onProgress);
}

export async function deleteOllamaModel(model: string): Promise<void> {
  const response = await fetchOllama('/api/delete', {
    method: 'DELETE',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name: model }),
  });
  if (!response.ok) throw new Error(`Ollama delete failed: ${response.status}`);
}

export function forgetBrowserModelRegistration(model: string): void {
  // Normalize old IDs so removing a legacy picker entry removes its migrated
  // registration as well.
  model = canonicalBrowserModelId(model);
  // Transformers.js owns its Cache Storage entries; unregistering hides the
  // model from this app but does not claim to erase shared browser cache data.
  browserPipelines.get(model)?.dispose?.().catch(() => {});
  browserPipelines.delete(model);
  forgetBrowserModel(model);
}

function asCompletionDelta(text: string): { event: string; data: string } {
  return {
    event: 'message',
    data: JSON.stringify({ choices: [{ delta: { content: text } }] }),
  };
}

async function* streamOllama(
  model: string,
  messages: ChatMessage[],
  signal?: AbortSignal,
): AsyncGenerator<{ event: string; data: string }> {
  const response = await fetchOllama('/api/chat', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ model, messages, stream: true }),
    signal,
  });
  if (!response.ok) {
    const detail = await response.text().catch(() => '');
    throw new Error(detail || `Ollama chat failed: ${response.status}`);
  }
  if (!response.body) throw new Error('Ollama returned an empty response stream.');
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
        if (!line.trim()) continue;
        const chunk = JSON.parse(line);
        if (chunk.error) throw new Error(chunk.error);
        const text = chunk.message?.content;
        if (text) yield asCompletionDelta(text);
      }
    }
  } finally {
    reader.releaseLock();
  }
  yield { event: 'message', data: JSON.stringify({ choices: [{ delta: {}, finish_reason: 'stop' }] }) };
}

/**
 * Transformers.js normally streams through TextStreamer, but some browser/
 * backend combinations can complete generation without invoking its text
 * callback. Recover the final assistant turn in that case instead of silently
 * saving an empty answer.
 */
export function extractBrowserGeneratedText(result: unknown): string {
  if (!Array.isArray(result) || result.length === 0) return '';
  const generated = (result[0] as { generated_text?: unknown } | null)?.generated_text;
  if (typeof generated === 'string') return generated.trim();
  if (!Array.isArray(generated)) return '';
  const assistant = [...generated].reverse().find(
    (message) => message && typeof message === 'object'
      && (message as { role?: unknown }).role === 'assistant',
  ) as { content?: unknown } | undefined;
  return typeof assistant?.content === 'string' ? assistant.content.trim() : '';
}

/** Build the SmolLM2 ChatML format when a tokenizer has no embedded template. */
export function formatBrowserMessages(messages: ChatMessage[]): string {
  const normalized = messages.length > 0 && messages[0].role !== 'system'
    ? [{ role: 'system', content: 'You are a helpful AI assistant. Answer the user directly and do not repeat the conversation.' }, ...messages]
    : messages;
  const turns = normalized.map(({ role, content }) =>
    `<|im_start|>${role}\n${content}<|im_end|>`,
  );
  return `${turns.join('\n')}\n<|im_start|>assistant\n`;
}

async function* streamBrowser(
  model: string,
  messages: ChatMessage[],
  signal?: AbortSignal,
): AsyncGenerator<{ event: string; data: string }> {
  if (signal?.aborted) throw new DOMException('Aborted', 'AbortError');
  const generator = await loadBrowserPipeline(model);
  const { TextStreamer, InterruptableStoppingCriteria } = await loadTransformersModule();
  const chunks: string[] = [];
  let emittedText = false;
  let wake: (() => void) | undefined;
  let finished = false;
  let failure: unknown;
  let generationResult: unknown;
  const notify = () => {
    const resume = wake;
    wake = undefined;
    resume?.();
  };
  const stoppingCriteria = new InterruptableStoppingCriteria();
  const streamer = new TextStreamer(generator.tokenizer, {
    skip_prompt: true,
    skip_special_tokens: true,
    callback_function: (piece: string) => {
      if (piece) chunks.push(piece);
      notify();
    },
  });
  const abort = () => {
    // Transformers.js checks this between generated tokens, so Stop halts
    // actual inference instead of only abandoning the UI's stream reader.
    stoppingCriteria.interrupt();
    notify();
  };
  signal?.addEventListener('abort', abort, { once: true });
  if (signal?.aborted) abort();

  // Some ONNX exports omit tokenizer.chat_template. Use the model's native
  // SmolLM2 ChatML format rather than generic role labels.
  const hasChatTemplate = typeof generator.tokenizer?.chat_template === 'string'
    && generator.tokenizer.chat_template.trim().length > 0;
  const modelInput = hasChatTemplate ? messages : formatBrowserMessages(messages);
  const generation = generator(modelInput, {
    max_new_tokens: 160,
    temperature: 0.6,
    repetition_penalty: 1.12,
    no_repeat_ngram_size: 3,
    return_full_text: false,
    streamer,
    stopping_criteria: [stoppingCriteria],
  }).then((result: unknown) => {
    generationResult = result;
    finished = true;
    notify();
  }).catch((error: unknown) => {
    failure = error;
    finished = true;
    notify();
  });

  try {
    while (!finished || chunks.length > 0) {
      if (signal?.aborted) throw new DOMException('Aborted', 'AbortError');
      const piece = chunks.shift();
      if (piece) {
        emittedText = true;
        yield asCompletionDelta(piece);
      } else if (!finished) {
        await new Promise<void>((resolve) => { wake = resolve; });
      }
    }
    await generation;
    if (failure) throw failure;

    // Fallback for runtimes that return a completed chat turn but emit no
    // TextStreamer callbacks. Do not duplicate text when streaming worked.
    if (!emittedText) {
      const fallback = extractBrowserGeneratedText(generationResult);
      if (!fallback) {
        throw new Error(
          'The browser model finished without returning any text. Reload the model and try again.',
        );
      }
      yield asCompletionDelta(fallback);
    }
  } finally {
    // Do not leave an interrupted ONNX generation running in the background.
    // Drain the generation promise after signalling the stopping criteria so
    // the same pipeline can safely be reused for the next chat turn.
    if (signal?.aborted) {
      stoppingCriteria.interrupt();
      await generation.catch(() => {});
    }
    signal?.removeEventListener('abort', abort);
  }
  if (!signal?.aborted) {
    yield { event: 'message', data: JSON.stringify({ choices: [{ delta: {}, finish_reason: 'stop' }] }) };
  }
}

export async function* streamLocalChat(
  modelId: string,
  messages: ChatMessage[],
  signal?: AbortSignal,
): AsyncGenerator<{ event: string; data: string }> {
  if (modelId.startsWith(OLLAMA_MODEL_PREFIX)) {
    yield* streamOllama(modelId.slice(OLLAMA_MODEL_PREFIX.length), messages, signal);
    return;
  }
  if (modelId.startsWith(BROWSER_MODEL_PREFIX)) {
    yield* streamBrowser(modelId.slice(BROWSER_MODEL_PREFIX.length), messages, signal);
    return;
  }
  throw new Error('Unknown local model provider.');
}

export function isLocalModelId(modelId: string): boolean {
  return modelId.startsWith(OLLAMA_MODEL_PREFIX) || modelId.startsWith(BROWSER_MODEL_PREFIX);
}


/** Single registry/dispatch point for every browser-side local model provider. */
export const localModelManager = {
  async list(): Promise<ModelInfo[]> {
    const ollama = await listOllamaModels().catch(() => [] as ModelInfo[]);
    const browserModels = listBrowserModels();
    const automaticFallback = getAutomaticBrowserModel();
    if (automaticFallback && !browserModels.some((model) => model.id === automaticFallback.id)) {
      browserModels.push(automaticFallback);
    }
    return [...ollama, ...browserModels];
  },
  async download(modelId: string, onProgress?: (progress: number, status: string) => void): Promise<void> {
    if (modelId.startsWith(OLLAMA_MODEL_PREFIX)) {
      await downloadOllamaModel(modelId.slice(OLLAMA_MODEL_PREFIX.length), onProgress);
      return;
    }
    if (modelId.startsWith(BROWSER_MODEL_PREFIX)) {
      await downloadBrowserModel(modelId.slice(BROWSER_MODEL_PREFIX.length), (event) => onProgress?.(Math.round(event.progress || 0), event.status || 'Loading model'));
      return;
    }
    throw new Error('Unsupported local model provider.');
  },
  async remove(modelId: string): Promise<void> {
    if (modelId.startsWith(OLLAMA_MODEL_PREFIX)) {
      await deleteOllamaModel(modelId.slice(OLLAMA_MODEL_PREFIX.length));
      return;
    }
    if (modelId.startsWith(BROWSER_MODEL_PREFIX)) {
      forgetBrowserModelRegistration(modelId.slice(BROWSER_MODEL_PREFIX.length));
      return;
    }
    throw new Error('Unsupported local model provider.');
  },
  stream: streamLocalChat,
};
