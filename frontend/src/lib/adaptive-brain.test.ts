import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  approveTrainingCandidate,
  createTrainingCandidate,
  createAutomaticTrainingCandidate,
  exportApprovedTrainingExamples,
  isTrainingCandidateApproved,
  readAdaptiveLearningPreferences,
  readTrainingCandidates,
  recommendLocalModel,
  saveAdaptiveLearningPreferences,
  storeTrainingCandidate,
} from './adaptive-brain';

describe('recommendLocalModel', () => {
  it('chooses the smallest model when browser memory is unknown', () => {
    expect(recommendLocalModel({
      runtime: 'browser',
      webGpuAvailable: true,
    }).id).toBe('qwen3.5:0.8b');
  });

  it('chooses the 2B model for a capable WebGPU browser', () => {
    expect(recommendLocalModel({
      runtime: 'browser',
      deviceMemoryGb: 8,
      hardwareConcurrency: 8,
      webGpuAvailable: true,
    }).id).toBe('qwen3.5:2b');
  });

  it('does not recommend the 4B model in browser mode', () => {
    expect(recommendLocalModel({
      runtime: 'browser',
      deviceMemoryGb: 32,
      hardwareConcurrency: 16,
      webGpuAvailable: true,
    }).id).toBe('qwen3.5:2b');
  });

  it('selects a larger desktop model only when resources justify it', () => {
    expect(recommendLocalModel({
      runtime: 'desktop',
      deviceMemoryGb: 16,
      hardwareConcurrency: 12,
      webGpuAvailable: false,
    }).id).toBe('qwen3.5:4b');
  });
});

describe('createTrainingCandidate', () => {
  const conversation = {
    prompt: 'Explain photosynthesis simply.',
    assistantResponse: 'Photosynthesis is how plants use light to make food.',
    feedback: 'helpful' as const,
    sourceModelId: 'qwen3.5:2b',
  };
  const consent = { enabled: true, allowTraining: true };

  it('requires explicit consent and keeps candidates unapproved', () => {
    expect(createTrainingCandidate(conversation, {
      enabled: false,
      allowTraining: true,
    })).toBeNull();

    const candidate = createTrainingCandidate(
      conversation,
      consent,
      new Date('2026-12-29T12:00:00.000Z'),
    );
    expect(candidate).toMatchObject({
      approved: false,
      reviewRequired: true,
      reason: 'positive-feedback',
      createdAt: '2026-12-29T12:00:00.000Z',
    });
  });

  it('prefers a user correction over the model answer', () => {
    const candidate = createTrainingCandidate({
      ...conversation,
      feedback: 'none',
      correctedAnswer: 'Plants convert light energy into chemical energy.',
    }, consent);
    expect(candidate?.answer).toBe('Plants convert light energy into chemical energy.');
    expect(candidate?.reason).toBe('user-correction');
  });

  it('rejects unhelpful answers and likely personal data/secrets', () => {
    expect(createTrainingCandidate({
      ...conversation,
      feedback: 'unhelpful',
    }, consent)).toBeNull();

    expect(createTrainingCandidate({
      ...conversation,
      prompt: 'My email is alex@example.com. Explain this.',
    }, consent)).toBeNull();

    expect(createTrainingCandidate({
      ...conversation,
      assistantResponse: 'Use this key: AIza123456789012345678901234',
    }, consent)).toBeNull();
  });

  it('requires explicit review approval before training export', () => {
    const candidate = createTrainingCandidate(conversation, consent)!;
    expect(isTrainingCandidateApproved(candidate, false)).toBe(false);
    expect(isTrainingCandidateApproved(candidate, true)).toBe(true);
  });
});


describe('local adaptive-learning consent and review storage', () => {
  const conversation = {
    prompt: 'Explain photosynthesis simply.',
    assistantResponse: 'Photosynthesis is how plants use light to make food.',
    feedback: 'helpful' as const,
    sourceModelId: 'qwen3.5:2b',
  };
  const consent = { enabled: true, allowTraining: true };
  const values = new Map<string, string>();
  const dispatchEvent = vi.fn();

  beforeEach(() => {
    values.clear();
    dispatchEvent.mockClear();
    vi.stubGlobal('window', {
      localStorage: {
        getItem: (key: string) => values.get(key) ?? null,
        setItem: (key: string, value: string) => { values.set(key, value); },
        removeItem: (key: string) => { values.delete(key); },
      },
      dispatchEvent,
    });
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('starts disabled and never stores candidates without both consents', () => {
    expect(readAdaptiveLearningPreferences()).toEqual({ enabled: false, allowTraining: false });
    const candidate = createTrainingCandidate(conversation, consent)!;
    expect(storeTrainingCandidate(candidate)).toBe(false);
    expect(readTrainingCandidates()).toHaveLength(0);
  });

  it('stores only explicitly approved examples in a training export', () => {
    saveAdaptiveLearningPreferences({ enabled: true, allowTraining: true });
    const candidate = createTrainingCandidate(conversation, consent)!;
    expect(storeTrainingCandidate(candidate)).toBe(true);
    expect(exportApprovedTrainingExamples()).toBe('');
    expect(approveTrainingCandidate(candidate.id)).toBe(true);
    const exported = exportApprovedTrainingExamples();
    expect(exported).toContain('"role":"user"');
    expect(exported).toContain('Explain photosynthesis simply.');
    expect(exported.split('\n')).toHaveLength(1);
  });

  it('clears saved candidates when either consent is withdrawn', () => {
    saveAdaptiveLearningPreferences({ enabled: true, allowTraining: true });
    const candidate = createTrainingCandidate(conversation, consent)!;
    expect(storeTrainingCandidate(candidate)).toBe(true);
    dispatchEvent.mockClear();
    saveAdaptiveLearningPreferences({ enabled: true, allowTraining: false });
    expect(readTrainingCandidates()).toHaveLength(0);
    expect(dispatchEvent).toHaveBeenCalledWith(expect.objectContaining({ type: 'gast-learning-queue-updated' }));
  });

  it('clears all candidates when the user disables learning', () => {
    saveAdaptiveLearningPreferences({ enabled: true, allowTraining: true });
    const candidate = createTrainingCandidate(conversation, consent)!;
    storeTrainingCandidate(candidate);
    dispatchEvent.mockClear();
    saveAdaptiveLearningPreferences({ enabled: false, allowTraining: false });
    expect(readTrainingCandidates()).toHaveLength(0);
    expect(dispatchEvent).toHaveBeenCalledWith(expect.objectContaining({ type: 'gast-learning-queue-updated' }));
  });
});


describe('automatic conversation learning', () => {
  const automaticValues = new Map<string, string>();
  const consent = { enabled: true, allowTraining: true };
  const conversation = {
    prompt: 'Explain photosynthesis simply.',
    assistantResponse: 'Photosynthesis is how plants use light to make food.',
    feedback: 'none' as const,
    sourceModelId: 'qwen3.5:2b',
  };

  beforeEach(() => {
    automaticValues.clear();
    vi.stubGlobal('window', {
      localStorage: {
        getItem: (key: string) => automaticValues.get(key) ?? null,
        setItem: (key: string, value: string) => { automaticValues.set(key, value); },
        removeItem: (key: string) => { automaticValues.delete(key); },
      },
    });
    saveAdaptiveLearningPreferences(consent);
  });

  afterEach(() => { vi.unstubAllGlobals(); });

  it('captures a completed reply automatically when both consents are enabled', () => {
    const candidate = createAutomaticTrainingCandidate(
      conversation,
      consent,
      'assistant-message-123',
      new Date('2026-12-29T12:00:00.000Z'),
    );
    expect(candidate).toMatchObject({
      id: 'auto-assistant-message-123',
      automatic: true,
      approved: false,
      reviewRequired: false,
      reason: 'automatic-conversation',
    });
    expect(storeTrainingCandidate(candidate!)).toBe(true);
    expect(readTrainingCandidates()).toHaveLength(1);
    expect(exportApprovedTrainingExamples()).toContain('Explain photosynthesis simply.');
  });

  it('does not capture anything unless both consents remain enabled', () => {
    expect(createAutomaticTrainingCandidate(conversation, {
      enabled: false,
      allowTraining: true,
    }, 'message-1')).toBeNull();
    saveAdaptiveLearningPreferences({ enabled: true, allowTraining: false });
    expect(createAutomaticTrainingCandidate(conversation, {
      enabled: true,
      allowTraining: false,
    }, 'message-2')).toBeNull();
  });

  it('rejects likely private data and obvious failed responses', () => {
    expect(createAutomaticTrainingCandidate({
      ...conversation,
      prompt: 'My email is alex@example.com. Explain this.',
    }, consent, 'message-3')).toBeNull();
    expect(createAutomaticTrainingCandidate({
      ...conversation,
      assistantResponse: 'Network error: request failed',
    }, consent, 'message-4')).toBeNull();
  });

  it('does not duplicate the same completed assistant message', () => {
    const candidate = createAutomaticTrainingCandidate(conversation, consent, 'stable-id')!;
    expect(storeTrainingCandidate(candidate)).toBe(true);
    expect(storeTrainingCandidate(candidate)).toBe(false);
    expect(readTrainingCandidates()).toHaveLength(1);
  });
});
