/**
 * Browser-safe inference connection preferences.
 *
 * Provider secrets are kept in sessionStorage only (never localStorage or
 * Supabase). They are intentionally cleared when the browser session ends.
 * Non-secret connection metadata may be persisted in localStorage.
 */

export type PersonalCloudProvider = 'gemini' | 'openai-compatible';
export type InferenceMode = 'personal-cloud' | 'local-ai';

export interface InferenceConnection {
  mode: InferenceMode;
  provider?: PersonalCloudProvider;
  model: string;
  baseUrl?: string;
}

const CONNECTION_KEY = 'gast.inference.connection.v1';
const SECRET_PREFIX = 'gast.inference.secret.v1:';

function storageAvailable(kind: 'localStorage' | 'sessionStorage'): Storage | null {
  if (typeof window === 'undefined') return null;
  try {
    const storage = window[kind];
    const probe = '__gast_storage_probe__';
    storage.setItem(probe, '1');
    storage.removeItem(probe);
    return storage;
  } catch {
    return null;
  }
}

export function readInferenceConnection(): InferenceConnection | null {
  const storage = storageAvailable('localStorage');
  if (!storage) return null;

  // If the user saved a browser Gemini key in API Keys but did not separately
  // save the AI Connection form, still route chat to their own Gemini account.
  // The key remains in sessionStorage and is never sent to Gast.
  const geminiFallback = (): InferenceConnection | null =>
    readPersonalCloudKey('gemini')
      ? { mode: 'personal-cloud', provider: 'gemini', model: 'gemini-2.5-flash' }
      : null;

  try {
    const raw = storage.getItem(CONNECTION_KEY);
    if (!raw) return geminiFallback();
    const value = JSON.parse(raw) as Partial<InferenceConnection>;
    if (value.mode !== 'personal-cloud' && value.mode !== 'local-ai') return geminiFallback();
    if (typeof value.model !== 'string' || !value.model.trim()) return geminiFallback();
    if (value.mode === 'personal-cloud' &&
        value.provider !== 'gemini' && value.provider !== 'openai-compatible') return geminiFallback();
    return value as InferenceConnection;
  } catch {
    return geminiFallback();
  }
}

export function saveInferenceConnection(connection: InferenceConnection): void {
  if (!connection.model.trim()) throw new Error('Choose a model before saving the connection.');
  if (connection.mode === 'personal-cloud' && !connection.provider) {
    throw new Error('Choose a cloud provider.');
  }
  const storage = storageAvailable('localStorage');
  if (!storage) throw new Error('Browser storage is unavailable.');
  storage.setItem(CONNECTION_KEY, JSON.stringify(connection));
}

export function clearInferenceConnection(): void {
  storageAvailable('localStorage')?.removeItem(CONNECTION_KEY);
}

export function savePersonalCloudKey(provider: PersonalCloudProvider, apiKey: string): void {
  const value = apiKey.trim();
  if (!value) throw new Error('Enter an API key.');
  const storage = storageAvailable('sessionStorage');
  if (!storage) throw new Error('Session-only secure storage is unavailable in this browser.');
  storage.setItem(SECRET_PREFIX + provider, value);
}

export function readPersonalCloudKey(provider: PersonalCloudProvider): string | null {
  return storageAvailable('sessionStorage')?.getItem(SECRET_PREFIX + provider) ?? null;
}

export function removePersonalCloudKey(provider: PersonalCloudProvider): void {
  storageAvailable('sessionStorage')?.removeItem(SECRET_PREFIX + provider);
}
