import { readAdaptiveLearningPreferences, readTrainingCandidates, type TrainingCandidate } from './adaptive-brain';

const CONNECTION_KEY = 'gast.local-brain-worker.connection.v1';
const DEFAULT_URL = 'http://127.0.0.1:8765';
const SYNC_HASH_KEY = 'gast.local-brain-worker.last-sync.v1';

export interface LocalWorkerConnection {
  baseUrl: string;
  token: string;
}

export function readLocalWorkerConnection(): LocalWorkerConnection {
  if (typeof window === 'undefined') return { baseUrl: DEFAULT_URL, token: '' };
  try {
    const value = JSON.parse(window.sessionStorage.getItem(CONNECTION_KEY) || 'null');
    return {
      baseUrl: typeof value?.baseUrl === 'string' ? value.baseUrl : DEFAULT_URL,
      token: typeof value?.token === 'string' ? value.token : '',
    };
  } catch {
    return { baseUrl: DEFAULT_URL, token: '' };
  }
}

export function saveLocalWorkerConnection(baseUrl: string, token: string): void {
  if (typeof window === 'undefined') throw new Error('Browser session storage is unavailable.');
  const parsed = new URL(baseUrl.trim());
  if (!['127.0.0.1', 'localhost', '[::1]'].includes(parsed.hostname) ||
      parsed.port !== '8765' || parsed.pathname !== '/' ||
      !['http:', 'https:'].includes(parsed.protocol)) {
    throw new Error('For security, Gast only connects to the local worker at loopback port 8765.');
  }
  if (token.trim().length < 32) throw new Error('Paste the local worker token printed when the service starts.');
  window.sessionStorage.setItem(CONNECTION_KEY, JSON.stringify({
    baseUrl: parsed.origin,
    token: token.trim(),
  }));
}

async function workerRequest(path: string, init: RequestInit = {}): Promise<any> {
  const connection = readLocalWorkerConnection();
  if (!connection.token) throw new Error('Local worker token is not configured in this browser session.');
  const response = await fetch(connection.baseUrl + path, {
    ...init,
    mode: 'cors',
    credentials: 'omit',
    cache: 'no-store',
    headers: {
      Authorization: 'Bearer ' + connection.token,
      'Content-Type': 'application/json',
      ...(init.headers || {}),
    },
  });
  const result = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(result.error || 'Local worker request failed (' + response.status + ').');
  return result;
}

export async function sendLocalWorkerConsent(enabled: boolean): Promise<void> {
  if (!enabled && typeof window !== 'undefined') window.sessionStorage.removeItem(SYNC_HASH_KEY);
  const connection = readLocalWorkerConnection();
  if (!connection.token) return;
  await workerRequest('/v1/consent', {
    method: 'POST',
    body: JSON.stringify({ enabled }),
  });
}

export async function pushTrainingCandidateToLocalWorker(candidate: TrainingCandidate): Promise<void> {
  await workerRequest('/v1/interactions', {
    method: 'POST',
    body: JSON.stringify({
      id: candidate.id,
      prompt: candidate.prompt,
      answer: candidate.answer,
      sourceModelId: candidate.sourceModelId,
      createdAt: candidate.createdAt,
    }),
  });
}

export async function clearLocalWorkerQueue(): Promise<void> {
  if (typeof window !== 'undefined') window.sessionStorage.removeItem(SYNC_HASH_KEY);
  await workerRequest('/v1/queue/clear', { method: 'POST', body: JSON.stringify({}) });
}

export async function fetchLocalWorkerStatus(): Promise<any> {
  return workerRequest('/v1/status', { method: 'GET' });
}

export async function fetchLocalWorkerReport(): Promise<any> {
  return workerRequest('/v1/report/latest', { method: 'GET' });
}

export async function promoteLocalBrain(version: string): Promise<any> {
  if (!version.trim()) throw new Error('Choose an evaluated candidate version first.');
  return workerRequest('/v1/brain/promote', {
    method: 'POST',
    body: JSON.stringify({ version }),
  });
}

export async function rollbackLocalBrain(): Promise<any> {
  return workerRequest('/v1/brain/rollback', {
    method: 'POST',
    body: JSON.stringify({}),
  });
}

export async function localWorkerChatResponse(request: {
  model: string;
  messages: Array<{ role: string; content: string }>;
  stream: true;
  temperature?: number;
  max_tokens?: number;
}, signal?: AbortSignal): Promise<Response> {
  const connection = readLocalWorkerConnection();
  if (!connection.token) throw new Error('Local worker token is not configured in this browser session.');
  const response = await fetch(connection.baseUrl + '/v1/chat/completions', {
    method: 'POST',
    mode: 'cors',
    credentials: 'omit',
    cache: 'no-store',
    headers: {
      Authorization: 'Bearer ' + connection.token,
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(request),
    signal,
  });
  if (!response.ok) {
    const result = await response.json().catch(() => ({}));
    throw new Error(result.error || 'Gast local inference failed (' + response.status + ').');
  }
  if (!response.body) throw new Error('Gast local inference returned an empty stream.');
  return response;
}

export function localWorkerConfigured(): boolean {
  return !!readLocalWorkerConnection().token;
}

export async function syncTrainingQueueToLocalWorker(): Promise<number> {
  const consent = readAdaptiveLearningPreferences();
  if (!consent.enabled || !consent.allowTraining) return 0;
  const candidates = readTrainingCandidates().filter((candidate) => candidate.automatic || candidate.approved);
  const signature = candidates.map((candidate) => candidate.id).join('|');
  if (typeof window !== 'undefined' && window.sessionStorage.getItem(SYNC_HASH_KEY) === signature) return 0;
  let accepted = 0;
  for (const candidate of candidates) {
    try {
      await pushTrainingCandidateToLocalWorker(candidate);
      accepted += 1;
    } catch {
      // Keep local browser copies; the next sync can retry safely by stable ID.
      break;
    }
  }
  if (accepted === candidates.length && typeof window !== 'undefined') window.sessionStorage.setItem(SYNC_HASH_KEY, signature);
  return accepted;
}
