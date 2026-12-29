const SUPABASE_URL = 'https://loskamhgxjmtxsblreqd.supabase.co';
const SUPABASE_PUBLISHABLE_KEY = 'sb_publishable_sia_ljgcaHtdGJOMBu4bOw_BZmvC6h8';

export type SupabaseAccountSession = {
  access_token: string;
  refresh_token: string;
  expires_at: number;
  user: { id: string; email?: string };
};

type AuthResponse = {
  access_token?: string;
  refresh_token?: string;
  expires_in?: number;
  user?: { id: string; email?: string };
  msg?: string;
  message?: string;
  error_description?: string;
  error?: string;
};

const PROVIDER = 'google-gemini';
let cachedSession: SupabaseAccountSession | null = null;
let sessionLoaded = false;

function headers(accessToken?: string, extra: Record<string, string> = {}) {
  return {
    apikey: SUPABASE_PUBLISHABLE_KEY,
    ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
    ...extra,
  };
}

async function parseResponse<T>(response: Response): Promise<T> {
  const body = await response.json().catch(() => ({})) as AuthResponse;
  if (!response.ok) {
    throw new Error(body.error_description || body.msg || body.message || body.error || `Supabase request failed (${response.status})`);
  }
  return body as T;
}

async function persistSession(session: SupabaseAccountSession | null): Promise<void> {
  const { invoke } = await import('@tauri-apps/api/core');
  await invoke('set_supabase_session', {
    session: session ? JSON.stringify(session) : null,
  });
  cachedSession = session;
  sessionLoaded = true;
}

async function loadSupabaseSession(): Promise<SupabaseAccountSession | null> {
  if (sessionLoaded) return cachedSession;
  const { invoke } = await import('@tauri-apps/api/core');
  const raw = await invoke<string | null>('get_supabase_session');
  if (!raw) {
    cachedSession = null;
    sessionLoaded = true;
    return null;
  }
  try {
    const value = JSON.parse(raw) as SupabaseAccountSession;
    if (!value.access_token || !value.refresh_token || !value.user?.id) {
      await persistSession(null);
      return null;
    }
    cachedSession = value;
    sessionLoaded = true;
    return value;
  } catch {
    await persistSession(null);
    return null;
  }
}

function sessionFromAuth(data: AuthResponse): SupabaseAccountSession {
  if (!data.access_token || !data.refresh_token || !data.user?.id) {
    throw new Error('Account created. Check your email to confirm it, then sign in.');
  }
  return {
    access_token: data.access_token,
    refresh_token: data.refresh_token,
    expires_at: Date.now() + (data.expires_in ?? 3600) * 1000,
    user: data.user,
  };
}

export async function signUpSupabaseAccount(email: string, password: string) {
  const response = await fetch(`${SUPABASE_URL}/auth/v1/signup`, {
    method: 'POST',
    headers: headers(undefined, { 'Content-Type': 'application/json' }),
    body: JSON.stringify({ email, password }),
  });
  const data = await parseResponse<AuthResponse>(response);
  if (!data.access_token || !data.refresh_token || !data.user?.id) {
    await persistSession(null);
    return { session: null, needsEmailConfirmation: true };
  }
  const session = sessionFromAuth(data);
  await persistSession(session);
  return { session, needsEmailConfirmation: false };
}

export async function signInSupabaseAccount(email: string, password: string) {
  const response = await fetch(`${SUPABASE_URL}/auth/v1/token?grant_type=password`, {
    method: 'POST',
    headers: headers(undefined, { 'Content-Type': 'application/json' }),
    body: JSON.stringify({ email, password }),
  });
  const data = await parseResponse<AuthResponse>(response);
  const session = sessionFromAuth(data);
  await persistSession(session);
  return session;
}

export async function signOutSupabaseAccount() {
  const session = await getFreshSupabaseSession();
  if (session) {
    await fetch(`${SUPABASE_URL}/auth/v1/logout`, {
      method: 'POST',
      headers: headers(session.access_token),
    });
  }
  await persistSession(null);
}

let refreshInFlight: Promise<SupabaseAccountSession | null> | null = null;

export async function getFreshSupabaseSession(): Promise<SupabaseAccountSession | null> {
  const current = await loadSupabaseSession();
  if (!current) return null;
  if (current.expires_at > Date.now() + 60_000) return current;

  // Supabase rotates refresh tokens. Share one refresh request between
  // concurrent callers so only one request can consume the stored token.
  if (refreshInFlight) return refreshInFlight;

  refreshInFlight = (async () => {
    const response = await fetch(`${SUPABASE_URL}/auth/v1/token?grant_type=refresh_token`, {
      method: 'POST',
      headers: headers(undefined, { 'Content-Type': 'application/json' }),
      body: JSON.stringify({ refresh_token: current.refresh_token }),
    });

    if (!response.ok) {
      const body = await response.json().catch(() => ({})) as AuthResponse;
      // Only clear a session when Supabase explicitly rejects the refresh
      // token. Network errors and server failures must not sign users out.
      if (response.status === 400 || response.status === 401) {
        await persistSession(null);
      }
      throw new Error(
        body.error_description || body.msg || body.message || body.error ||
        `Supabase session refresh failed (${response.status}).`,
      );
    }

    const data = await parseResponse<AuthResponse>(response);
    const refreshed = sessionFromAuth(data);
    await persistSession(refreshed);
    return refreshed;
  })();

  try {
    return await refreshInFlight;
  } finally {
    refreshInFlight = null;
  }
}

export type EncryptedProviderCredential = {
  ciphertext: string;
  iv: string;
  salt: string;
  crypto_version: 1;
};

function toBase64(bytes: Uint8Array): string {
  let binary = '';
  for (const byte of bytes) binary += String.fromCharCode(byte);
  return btoa(binary);
}

function fromBase64(value: string): Uint8Array {
  return Uint8Array.from(atob(value), (char) => char.charCodeAt(0));
}

function toArrayBuffer(bytes: Uint8Array): ArrayBuffer {
  const copy = new Uint8Array(bytes.byteLength);
  copy.set(bytes);
  return copy.buffer;
}

async function deriveVaultKey(passphrase: string, salt: Uint8Array): Promise<CryptoKey> {
  const material = await crypto.subtle.importKey(
    'raw',
    new TextEncoder().encode(passphrase),
    'PBKDF2',
    false,
    ['deriveKey'],
  );
  return crypto.subtle.deriveKey(
    { name: 'PBKDF2', salt: toArrayBuffer(salt), iterations: 310_000, hash: 'SHA-256' },
    material,
    { name: 'AES-GCM', length: 256 },
    false,
    ['encrypt', 'decrypt'],
  );
}

export async function encryptProviderCredential(
  plaintext: string,
  passphrase: string,
): Promise<EncryptedProviderCredential> {
  if (passphrase.length < 12) throw new Error('Use a vault passphrase with at least 12 characters.');
  const salt = crypto.getRandomValues(new Uint8Array(16));
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const key = await deriveVaultKey(passphrase, salt);
  const encrypted = await crypto.subtle.encrypt(
    { name: 'AES-GCM', iv },
    key,
    new TextEncoder().encode(plaintext),
  );
  return {
    ciphertext: toBase64(new Uint8Array(encrypted)),
    iv: toBase64(iv),
    salt: toBase64(salt),
    crypto_version: 1,
  };
}

export async function decryptProviderCredential(
  record: EncryptedProviderCredential,
  passphrase: string,
): Promise<string> {
  if (record.crypto_version !== 1) throw new Error('Unsupported encrypted credential version.');
  const key = await deriveVaultKey(passphrase, fromBase64(record.salt));
  const decrypted = await crypto.subtle.decrypt(
    { name: 'AES-GCM', iv: toArrayBuffer(fromBase64(record.iv)) },
    key,
    toArrayBuffer(fromBase64(record.ciphertext)),
  );
  return new TextDecoder().decode(decrypted);
}

export async function saveEncryptedGeminiCredential(
  session: SupabaseAccountSession,
  encrypted: EncryptedProviderCredential,
) {
  const response = await fetch(
    `${SUPABASE_URL}/rest/v1/user_provider_credentials?on_conflict=user_id,provider`,
    {
      method: 'POST',
      headers: headers(session.access_token, {
        'Content-Type': 'application/json',
        Prefer: 'resolution=merge-duplicates,return=minimal',
      }),
      body: JSON.stringify([{
        user_id: session.user.id,
        provider: PROVIDER,
        ...encrypted,
      }]),
    },
  );
  if (!response.ok) {
    const body = await response.text().catch(() => '');
    throw new Error(body || `Could not save encrypted backup (${response.status}).`);
  }
}

export async function fetchEncryptedGeminiCredential(
  session: SupabaseAccountSession,
): Promise<EncryptedProviderCredential | null> {
  const response = await fetch(
    `${SUPABASE_URL}/rest/v1/user_provider_credentials?select=ciphertext,iv,salt,crypto_version&provider=eq.${PROVIDER}&limit=1`,
    { headers: headers(session.access_token) },
  );
  if (!response.ok) throw new Error(`Could not load encrypted backup (${response.status}).`);
  const rows = await response.json() as EncryptedProviderCredential[];
  return rows[0] ?? null;
}

export async function removeEncryptedGeminiCredential(session: SupabaseAccountSession) {
  const response = await fetch(
    `${SUPABASE_URL}/rest/v1/user_provider_credentials?provider=eq.${PROVIDER}`,
    { method: 'DELETE', headers: headers(session.access_token) },
  );
  if (!response.ok) throw new Error(`Could not remove encrypted backup (${response.status}).`);
}

export async function testGeminiApiKey(apiKey: string): Promise<void> {
  const response = await fetch('https://generativelanguage.googleapis.com/v1beta/models', {
    headers: { 'x-goog-api-key': apiKey },
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({})) as { error?: { message?: string } };
    throw new Error(body.error?.message || `Gemini rejected the key (${response.status}).`);
  }
}
