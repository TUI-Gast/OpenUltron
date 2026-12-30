/**
 * Gast adaptive local-brain policy.
 *
 * This module only recommends a model and prepares review-gated training
 * candidates. It never downloads/runs a model or stores conversations.
 */

export type LocalRuntime = 'browser' | 'desktop';

export interface RuntimeCapabilities {
  runtime: LocalRuntime;
  deviceMemoryGb?: number;
  hardwareConcurrency?: number;
  webGpuAvailable: boolean;
}

export interface LocalModelOption {
  id: string;
  label: string;
  estimatedDownloadGb: number;
  minRecommendedMemoryGb: number;
  browserSupported: boolean;
  desktopSupported: boolean;
}

export const GAST_LOCAL_MODELS: readonly LocalModelOption[] = [
  {
    id: 'qwen3.5:0.8b',
    label: 'Qwen 3.5 0.8B',
    estimatedDownloadGb: 1,
    minRecommendedMemoryGb: 4,
    browserSupported: true,
    desktopSupported: true,
  },
  {
    id: 'qwen3.5:2b',
    label: 'Qwen 3.5 2B',
    estimatedDownloadGb: 2.7,
    minRecommendedMemoryGb: 8,
    browserSupported: true,
    desktopSupported: true,
  },
  {
    id: 'qwen3.5:4b',
    label: 'Qwen 3.5 4B',
    estimatedDownloadGb: 3.4,
    minRecommendedMemoryGb: 12,
    browserSupported: false,
    desktopSupported: true,
  },
] as const;

/**
 * Conservative selection: browser mode never assumes that WebGPU means
 * sufficient memory. Unknown memory selects the smallest model.
 */
export function recommendLocalModel(
  capabilities: RuntimeCapabilities,
): LocalModelOption {
  const memory = capabilities.deviceMemoryGb ?? 0;
  const cpu = capabilities.hardwareConcurrency ?? 0;

  if (capabilities.runtime === 'browser') {
    if (
      capabilities.webGpuAvailable &&
      memory >= 8 &&
      cpu >= 8
    ) {
      return GAST_LOCAL_MODELS[1];
    }
    return GAST_LOCAL_MODELS[0];
  }

  if (memory >= 12 && cpu >= 8) return GAST_LOCAL_MODELS[2];
  if (memory >= 8 && cpu >= 4) return GAST_LOCAL_MODELS[1];
  return GAST_LOCAL_MODELS[0];
}

export interface LearningConsent {
  /** User explicitly enabled learning for this account/device. */
  enabled: boolean;
  /** User explicitly allowed reviewed examples to be used for fine-tuning. */
  allowTraining: boolean;
}

export type AnswerFeedback = 'helpful' | 'unhelpful' | 'none';

export interface ConversationForReview {
  prompt: string;
  assistantResponse: string;
  feedback: AnswerFeedback;
  /** A user-supplied correction; preferred over the model's original answer. */
  correctedAnswer?: string;
  sourceModelId: string;
}

export interface TrainingCandidate {
  id: string;
  prompt: string;
  answer: string;
  sourceModelId: string;
  createdAt: string;
  approved: boolean;
  reviewRequired: boolean;
  /** Automatically captured after a completed reply; eligible for the next local training batch. */
  automatic?: boolean;
  reason: 'user-correction' | 'positive-feedback' | 'automatic-conversation';
}

const MAX_TEXT_LENGTH = 6000;
const MIN_PROMPT_LENGTH = 3;
const MIN_ANSWER_LENGTH = 8;

// Reject likely secrets and direct identifiers instead of trying to redact
// them imperfectly. This is a conservative first-pass filter, not a guarantee.
const SENSITIVE_PATTERNS = [
  /\bAIza[0-9A-Za-z_-]{20,}\b/i,
  /\bsk-[A-Za-z0-9_-]{16,}\b/i,
  /\bAKIA[0-9A-Z]{16}\b/,
  /\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b/i,
  /\b(?:\+?\d[\d ()-]{7,}\d)\b/,
];

function hasLikelySensitiveData(text: string): boolean {
  return SENSITIVE_PATTERNS.some((pattern) => pattern.test(text));
}

/**
 * Produces an unapproved candidate only after explicit consent and useful
 * feedback/correction. Callers must show it to the user for review before
 * persisting or exporting it.
 */
export function createTrainingCandidate(
  conversation: ConversationForReview,
  consent: LearningConsent,
  now = new Date(),
): TrainingCandidate | null {
  if (!consent.enabled || !consent.allowTraining) return null;
  if (conversation.feedback === 'unhelpful') return null;

  const prompt = conversation.prompt.trim();
  const original = conversation.assistantResponse.trim();
  const correction = conversation.correctedAnswer?.trim();
  const answer = correction || original;

  if (prompt.length < MIN_PROMPT_LENGTH || answer.length < MIN_ANSWER_LENGTH) return null;
  if (prompt.length > MAX_TEXT_LENGTH || answer.length > MAX_TEXT_LENGTH) return null;
  if (!correction && conversation.feedback !== 'helpful') return null;
  if (hasLikelySensitiveData(prompt) || hasLikelySensitiveData(answer)) return null;

  return {
    id: `${now.getTime().toString(36)}-${Math.random().toString(36).slice(2, 10)}`,
    prompt,
    answer,
    sourceModelId: conversation.sourceModelId,
    createdAt: now.toISOString(),
    approved: false,
    reviewRequired: true,
    reason: correction ? 'user-correction' : 'positive-feedback',
  };
}

/**
 * Captures a completed chat turn automatically when both learning consents are
 * enabled. This is a local learning queue, not proof that the answer is true:
 * the daily evaluation/report must detect regressions before an adapter is used.
 */
export function createAutomaticTrainingCandidate(
  conversation: ConversationForReview,
  consent: LearningConsent,
  messageId: string,
  now = new Date(),
): TrainingCandidate | null {
  if (!consent.enabled || !consent.allowTraining) return null;
  if (conversation.feedback === 'unhelpful') return null;

  const prompt = conversation.prompt.trim();
  const answer = conversation.assistantResponse.trim();
  if (prompt.length < MIN_PROMPT_LENGTH || answer.length < MIN_ANSWER_LENGTH) return null;
  if (prompt.length > MAX_TEXT_LENGTH || answer.length > MAX_TEXT_LENGTH) return null;
  if (hasLikelySensitiveData(prompt) || hasLikelySensitiveData(answer)) return null;
  // Skip obvious transient failures; they are not useful training targets.
  if (/^(error|request failed|network error|\[error\])/i.test(answer)) return null;

  return {
    id: `auto-${messageId}`,
    prompt,
    answer,
    sourceModelId: conversation.sourceModelId,
    createdAt: now.toISOString(),
    approved: false,
    reviewRequired: false,
    automatic: true,
    reason: 'automatic-conversation',
  };
}

/** Manual candidates require approval; automatic candidates enter export only under both opt-ins. */
export function isTrainingCandidateApproved(
  candidate: TrainingCandidate,
  userApproved: boolean,
): boolean {
  return candidate.approved === false && userApproved === true;
}


export interface AdaptiveLearningPreferences {
  enabled: boolean;
  allowTraining: boolean;
}

const LEARNING_PREFERENCES_KEY = 'gast.adaptive-learning.preferences.v1';
const TRAINING_CANDIDATES_KEY = 'gast.adaptive-learning.candidates.v1';

function browserStorage(): Storage | null {
  if (typeof window === 'undefined') return null;
  try {
    const storage = window.localStorage;
    const probe = '__gast_learning_probe__';
    storage.setItem(probe, '1');
    storage.removeItem(probe);
    return storage;
  } catch {
    return null;
  }
}

export function readAdaptiveLearningPreferences(): AdaptiveLearningPreferences {
  const storage = browserStorage();
  if (!storage) return { enabled: false, allowTraining: false };
  try {
    const parsed = JSON.parse(storage.getItem(LEARNING_PREFERENCES_KEY) || 'null');
    return {
      enabled: parsed?.enabled === true,
      allowTraining: parsed?.enabled === true && parsed?.allowTraining === true,
    };
  } catch {
    return { enabled: false, allowTraining: false };
  }
}

export function saveAdaptiveLearningPreferences(
  preferences: AdaptiveLearningPreferences,
): void {
  const storage = browserStorage();
  if (!storage) throw new Error('Local browser storage is unavailable.');
  const normalized = {
    enabled: preferences.enabled === true,
    allowTraining: preferences.enabled === true && preferences.allowTraining === true,
  };
  storage.setItem(LEARNING_PREFERENCES_KEY, JSON.stringify(normalized));
  if (!normalized.enabled || !normalized.allowTraining) clearTrainingCandidates();
}

export function readTrainingCandidates(): TrainingCandidate[] {
  const storage = browserStorage();
  if (!storage) return [];
  try {
    const parsed = JSON.parse(storage.getItem(TRAINING_CANDIDATES_KEY) || '[]');
    if (!Array.isArray(parsed)) return [];
    return parsed.filter((item): item is TrainingCandidate =>
      !!item &&
      typeof item.id === 'string' &&
      typeof item.prompt === 'string' &&
      typeof item.answer === 'string' &&
      typeof item.sourceModelId === 'string' &&
      typeof item.createdAt === 'string' &&
      typeof item.approved === 'boolean' &&
      (item.reviewRequired === true || item.reviewRequired === false) &&
      (item.automatic !== true || item.reason === 'automatic-conversation'),
    );
  } catch {
    return [];
  }
}

function writeTrainingCandidates(candidates: TrainingCandidate[]): void {
  const storage = browserStorage();
  if (!storage) throw new Error('Local browser storage is unavailable.');
  storage.setItem(TRAINING_CANDIDATES_KEY, JSON.stringify(candidates.slice(-100)));
  notifyTrainingQueueUpdated();
}

export function storeTrainingCandidate(candidate: TrainingCandidate): boolean {
  const consent = readAdaptiveLearningPreferences();
  if (!consent.enabled || !consent.allowTraining) return false;
  const candidates = readTrainingCandidates();
  if (candidates.some((item) => item.id === candidate.id)) return false;
  writeTrainingCandidates([...candidates, candidate]);
  return true;
}

export function updateTrainingCandidate(
  id: string,
  changes: Pick<TrainingCandidate, 'prompt' | 'answer'>,
): void {
  const candidates = readTrainingCandidates();
  writeTrainingCandidates(candidates.map((candidate) =>
    candidate.id === id
      ? { ...candidate, prompt: changes.prompt.trim(), answer: changes.answer.trim(), approved: false, reviewRequired: true, automatic: false }
      : candidate,
  ));
}

export function approveTrainingCandidate(id: string): boolean {
  const consent = readAdaptiveLearningPreferences();
  if (!consent.enabled || !consent.allowTraining) return false;
  const candidates = readTrainingCandidates();
  const candidate = candidates.find((item) => item.id === id);
  if (!candidate) return false;
  if (!candidate.prompt.trim() || !candidate.answer.trim()) return false;
  if (candidate.prompt.length > MAX_TEXT_LENGTH || candidate.answer.length > MAX_TEXT_LENGTH) return false;
  if (hasLikelySensitiveData(candidate.prompt) || hasLikelySensitiveData(candidate.answer)) return false;
  writeTrainingCandidates(candidates.map((item) =>
    item.id === id ? { ...item, approved: true, reviewRequired: false } : item,
  ));
  return true;
}

export function deleteTrainingCandidate(id: string): void {
  writeTrainingCandidates(readTrainingCandidates().filter((candidate) => candidate.id !== id));
}

function notifyTrainingQueueUpdated(): void {
  if (typeof window !== 'undefined' && typeof window.dispatchEvent === 'function') {
    window.dispatchEvent(new CustomEvent('gast-learning-queue-updated'));
  }
}

export function clearTrainingCandidates(): void {
  browserStorage()?.removeItem(TRAINING_CANDIDATES_KEY);
  notifyTrainingQueueUpdated();
}

export function exportApprovedTrainingExamples(): string {
  const consent = readAdaptiveLearningPreferences();
  if (!consent.enabled || !consent.allowTraining) return '';
  return readTrainingCandidates()
    .filter((candidate) => candidate.approved === true || candidate.automatic === true)
    .map(({ prompt, answer, sourceModelId }) => JSON.stringify({
      messages: [
        { role: 'user', content: prompt },
        { role: 'assistant', content: answer },
      ],
      source_model: sourceModelId,
    }))
    .join('\n');
}

export function detectRuntimeCapabilities(): RuntimeCapabilities {
  if (typeof window === 'undefined' || typeof navigator === 'undefined') {
    return { runtime: 'browser', webGpuAvailable: false };
  }
  const nav = navigator as Navigator & {
    deviceMemory?: number;
    gpu?: unknown;
  };
  const desktop = !!(window as Window & { __TAURI_INTERNALS__?: unknown }).__TAURI_INTERNALS__;
  return {
    runtime: desktop ? 'desktop' : 'browser',
    deviceMemoryGb: typeof nav.deviceMemory === 'number' ? nav.deviceMemory : undefined,
    hardwareConcurrency: typeof nav.hardwareConcurrency === 'number' ? nav.hardwareConcurrency : undefined,
    webGpuAvailable: !!nav.gpu,
  };
}
