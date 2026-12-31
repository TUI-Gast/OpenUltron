import { useState } from 'react';
import { createTrainingCandidate, readAdaptiveLearningPreferences, storeTrainingCandidate } from '../../lib/adaptive-brain';
import type { ChatMessage } from '../../types';
import { stripThinkTags } from '../../lib/message-text';

export function ConversationLearningActions({ message, prompt }: { message: ChatMessage; prompt: string }) {
  const [correctionOpen, setCorrectionOpen] = useState(false);
  const [correction, setCorrection] = useState('');
  const [notice, setNotice] = useState('');
  const consent = readAdaptiveLearningPreferences();
  if (!consent.enabled || !consent.allowTraining || !prompt.trim() || !message.content.trim()) return null;

  const addCandidate = (correctedAnswer?: string) => {
    const candidate = createTrainingCandidate({
      prompt,
      assistantResponse: stripThinkTags(message.content),
      feedback: correctedAnswer ? 'none' : 'helpful',
      correctedAnswer,
      sourceModelId: message.telemetry?.model_id || 'unknown',
    }, consent);
    if (!candidate) {
      setNotice('This example was not added. It may be empty or contain private information.');
      return;
    }
    try {
      setNotice(storeTrainingCandidate(candidate) ? 'Added to your local review queue.' : 'This example was already saved or learning is disabled.');
    } catch {
      setNotice('Could not save this example in local browser storage.');
      return;
    }
    setCorrectionOpen(false);
    setCorrection('');
  };

  return (
    <div className="flex flex-wrap items-center gap-2 mt-2">
      <button type="button" onClick={() => addCandidate()}
        className="text-[11px] px-2 py-1 rounded cursor-pointer"
        style={{ border: '1px solid var(--color-border)', color: 'var(--color-text-secondary)' }}>
        Helpful — teach Gast
      </button>
      <button type="button" onClick={() => setCorrectionOpen((open) => !open)}
        className="text-[11px] px-2 py-1 rounded cursor-pointer"
        style={{ border: '1px solid var(--color-border)', color: 'var(--color-text-secondary)' }}>
        Correct this answer
      </button>
      {correctionOpen && (
        <div className="w-full space-y-2">
          <textarea value={correction} onChange={(event) => setCorrection(event.target.value)}
            rows={3} placeholder="Write the corrected answer Gast should learn from…"
            className="w-full p-2 rounded text-xs"
            style={{ background: 'var(--color-bg-secondary)', color: 'var(--color-text)', border: '1px solid var(--color-border)' }} />
          <button type="button" disabled={!correction.trim()} onClick={() => addCandidate(correction)}
            className="text-[11px] px-2 py-1 rounded cursor-pointer disabled:opacity-50"
            style={{ background: 'var(--color-accent)', color: 'var(--color-on-accent)' }}>
            Add correction for review
          </button>
        </div>
      )}
      {notice && <span role="status" className="text-[11px]" style={{ color: 'var(--color-text-secondary)' }}>{notice}</span>}
    </div>
  );
}
