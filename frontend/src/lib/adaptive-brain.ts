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
  prompt: string;
  answer: string;
  sourceModelId: string;
  createdAt: string;
  approved: false;
  reviewRequired: true;
  reason: 'user-correction' | 'positive-feedback';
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
    prompt,
    answer,
    sourceModelId: conversation.sourceModelId,
    createdAt: now.toISOString(),
    approved: false,
    reviewRequired: true,
    reason: correction ? 'user-correction' : 'positive-feedback',
  };
}

/** Only explicitly reviewed and approved candidates may enter a training export. */
export function isTrainingCandidateApproved(
  candidate: TrainingCandidate,
  userApproved: boolean,
): boolean {
  return candidate.approved === false && userApproved === true;
}
