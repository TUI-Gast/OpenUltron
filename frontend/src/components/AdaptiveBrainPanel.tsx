import { useEffect, useMemo, useState } from 'react';
import { Download, Trash2 } from 'lucide-react';
import {
  approveTrainingCandidate,
  clearTrainingCandidates,
  deleteTrainingCandidate,
  detectRuntimeCapabilities,
  exportApprovedTrainingExamples,
  readAdaptiveLearningPreferences,
  readTrainingCandidates,
  recommendLocalModel,
  saveAdaptiveLearningPreferences,
  updateTrainingCandidate,
  type AdaptiveLearningPreferences,
  type TrainingCandidate,
} from '../lib/adaptive-brain';
import { clearLocalWorkerQueue, fetchLocalWorkerReport, fetchLocalWorkerStatus, localWorkerConfigured, promoteLocalBrain, readLocalWorkerConnection, rollbackLocalBrain, saveLocalWorkerConnection, sendLocalWorkerConsent, syncTrainingQueueToLocalWorker } from '../lib/local-brain-worker';

function Toggle({ checked, onChange, label, disabled = false }: { checked: boolean; onChange: (value: boolean) => void; label: string; disabled?: boolean }) {
  return (
    <button type="button" role="switch" aria-checked={checked} aria-label={label}
      onClick={() => onChange(!checked)} disabled={disabled}
      className="relative w-11 h-6 rounded-full transition-colors cursor-pointer shrink-0"
      style={{ background: checked ? 'var(--color-accent)' : 'var(--color-bg-tertiary)' }}>
      <span className="absolute top-0.5 left-0.5 w-5 h-5 rounded-full transition-transform bg-white"
        style={{ transform: checked ? 'translateX(20px)' : 'translateX(0)' }} />
    </button>
  );
}

export function AdaptiveBrainPanel() {
  const [preferences, setPreferences] = useState<AdaptiveLearningPreferences>(() => readAdaptiveLearningPreferences());
  const [candidates, setCandidates] = useState<TrainingCandidate[]>(() => readTrainingCandidates());
  const [editing, setEditing] = useState<Record<string, { prompt: string; answer: string }>>({});
  const [notice, setNotice] = useState('');
  const [workerUrl, setWorkerUrl] = useState(() => readLocalWorkerConnection().baseUrl);
  const [workerToken, setWorkerToken] = useState(() => readLocalWorkerConnection().token);
  const [workerStatus, setWorkerStatus] = useState<any>(null);
  const [workerReport, setWorkerReport] = useState<any>(null);
  const capabilities = useMemo(() => detectRuntimeCapabilities(), []);
  const recommendation = useMemo(() => recommendLocalModel(capabilities), [capabilities]);

  const refresh = () => setCandidates(readTrainingCandidates());

  useEffect(() => {
    const onQueueUpdated = () => setCandidates(readTrainingCandidates());
    window.addEventListener('gast-learning-queue-updated', onQueueUpdated);
    return () => window.removeEventListener('gast-learning-queue-updated', onQueueUpdated);
  }, []);

  const connectWorker = async () => {
    try {
      saveLocalWorkerConnection(workerUrl, workerToken);
      await sendLocalWorkerConsent(preferences.enabled && preferences.allowTraining);
      if (preferences.enabled && preferences.allowTraining) await syncTrainingQueueToLocalWorker();
      const status = await fetchLocalWorkerStatus();
      setWorkerStatus(status);
      setNotice('Connected to Gast Local Brain Worker.');
    } catch (error) {
      setNotice(error instanceof Error ? error.message : 'Could not connect to the local worker.');
    }
  };

  const refreshWorker = async () => {
    try {
      const [status, report] = await Promise.all([fetchLocalWorkerStatus(), fetchLocalWorkerReport()]);
      setWorkerStatus(status);
      setWorkerReport(report);
      setNotice('Local worker status refreshed.');
    } catch (error) {
      setNotice(error instanceof Error ? error.message : 'Local worker is unavailable.');
    }
  };

  const promoteCandidate = async () => {
    const version = workerStatus?.candidate_version;
    if (!version) return;
    try {
      await promoteLocalBrain(version);
      await refreshWorker();
      setNotice('Evaluated adapter promoted. Inference will use it when the worker is started with --serve-adapter.');
    } catch (error) {
      setNotice(error instanceof Error ? error.message : 'Could not promote the adapter.');
    }
  };

  const rollbackBrain = async () => {
    try {
      await rollbackLocalBrain();
      await refreshWorker();
      setNotice('Gast Brain rolled back to the previous version.');
    } catch (error) {
      setNotice(error instanceof Error ? error.message : 'Could not roll back Gast Brain.');
    }
  };

  const updatePreferences = (next: AdaptiveLearningPreferences) => {
    try {
      saveAdaptiveLearningPreferences(next);
      void sendLocalWorkerConsent(next.enabled && next.allowTraining).catch(() => {});
      setPreferences(readAdaptiveLearningPreferences());
      refresh();
      setNotice(next.enabled ? 'Learning preferences saved on this device.' : 'Learning disabled; saved training candidates were cleared.');
    } catch (error) {
      setNotice(error instanceof Error ? error.message : 'Could not save learning preferences.');
    }
  };

  const exportApproved = () => {
    const data = exportApprovedTrainingExamples();
    if (!data) {
      setNotice('There are no eligible learning examples to export yet.');
      return;
    }
    const blob = new Blob([data + '\\n'], { type: 'application/x-ndjson' });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = 'gast-training-data.jsonl';
    anchor.click();
    URL.revokeObjectURL(url);
    setNotice('Exported eligible automatic captures and manually approved examples.');
  };

  const saveEdit = async (candidate: TrainingCandidate) => {
    const value = editing[candidate.id];
    if (!value) return;
    updateTrainingCandidate(candidate.id, value);
    try { await clearLocalWorkerQueue(); await syncTrainingQueueToLocalWorker(); } catch { /* local browser edits remain saved */ }
    setEditing((current) => { const next = { ...current }; delete next[candidate.id]; return next; });
    refresh();
    setNotice('Edited example saved. It must be approved again.');
  };

  const approve = (candidate: TrainingCandidate) => {
    if (!approveTrainingCandidate(candidate.id)) {
      setNotice('This example could not be approved. Check for private details or empty text.');
      return;
    }
    refresh();
    setNotice('Example approved for a future training export.');
  };

  return (
    <section className="rounded-xl p-5 space-y-4"
      style={{ background: 'var(--color-surface)', border: '1px solid var(--color-border)' }}>
      <div>
        <h3 className="text-sm font-semibold" style={{ color: 'var(--color-text)' }}>Gast Adaptive Brain</h3>
        <p className="text-xs mt-1" style={{ color: 'var(--color-text-secondary)' }}>
          When both switches are enabled, Gast automatically queues eligible completed replies locally for its next training cycle. You can inspect the learning queue each morning.
        </p>
      </div>
      <div className="flex items-center justify-between gap-4 py-2" style={{ borderBottom: '1px solid var(--color-border-subtle)' }}>
        <div>
          <div className="text-sm" style={{ color: 'var(--color-text)' }}>Conversation learning</div>
          <div className="text-xs mt-0.5" style={{ color: 'var(--color-text-tertiary)' }}>Automatically capture eligible completed conversations on this device.</div>
        </div>
        <Toggle checked={preferences.enabled} label="Conversation learning"
          onChange={(enabled) => updatePreferences({ enabled, allowTraining: enabled && preferences.allowTraining })} />
      </div>
      <div className="flex items-center justify-between gap-4 py-2" style={{ borderBottom: '1px solid var(--color-border-subtle)' }}>
        <div>
          <div className="text-sm" style={{ color: 'var(--color-text)' }}>Allow fine-tuning use</div>
          <div className="text-xs mt-0.5" style={{ color: 'var(--color-text-tertiary)' }}>Allow automatically captured examples to be used in local fine-tuning batches.</div>
        </div>
        <Toggle checked={preferences.allowTraining} label="Allow fine-tuning use" disabled={!preferences.enabled}
          onChange={(allowTraining) => updatePreferences({ ...preferences, allowTraining })} />
      </div>
      <div className="rounded-lg p-3 text-xs" style={{ background: 'var(--color-bg-secondary)', color: 'var(--color-text-secondary)' }}>
        Privacy: eligible examples stay in this browser/device's local storage and are not uploaded by this feature. Browser storage is not encrypted. Turning off either consent clears the queue. Filters are first-pass checks, not guaranteed anonymization. Automatic capture does not mean every answer is correct; inspect the daily report and compare each new adapter before using it.
      </div>
      <div className="rounded-lg p-3 space-y-3" style={{ background: 'var(--color-bg-secondary)' }}>
        <div>
          <div className="text-sm font-medium" style={{ color: 'var(--color-text)' }}>Local training worker</div>
          <p className="text-xs mt-1" style={{ color: 'var(--color-text-secondary)' }}>
            Connect this browser to the worker running on your own computer. The token is kept in this browser tab's session storage.
          </p>
        </div>
        <label className="block text-xs" style={{ color: 'var(--color-text-secondary)' }}>Worker address
          <input value={workerUrl} onChange={(event) => setWorkerUrl(event.target.value)} className="block w-full mt-1 rounded p-2 text-xs"
            placeholder="http://127.0.0.1:8765" style={{ background: 'var(--color-bg)', color: 'var(--color-text)', border: '1px solid var(--color-border)' }} />
        </label>
        <label className="block text-xs" style={{ color: 'var(--color-text-secondary)' }}>Local worker token
          <input type="password" value={workerToken} onChange={(event) => setWorkerToken(event.target.value)} className="block w-full mt-1 rounded p-2 text-xs"
            placeholder="Paste the token printed by local_worker.py" style={{ background: 'var(--color-bg)', color: 'var(--color-text)', border: '1px solid var(--color-border)' }} />
        </label>
        <div className="flex flex-wrap gap-2">
          <button type="button" onClick={() => void connectWorker()} className="px-3 py-1.5 rounded-lg text-xs"
            style={{ background: 'var(--color-accent)', color: 'var(--color-on-accent)' }}>Connect worker</button>
          <button type="button" onClick={() => void refreshWorker()} className="px-3 py-1.5 rounded-lg text-xs"
            style={{ border: '1px solid var(--color-border)', color: 'var(--color-text)' }}>Refresh status / report</button>
        </div>
        {workerStatus && <p className="text-xs" style={{ color: 'var(--color-text-secondary)' }}>
          Worker: {workerStatus.training ? 'training' : 'idle'} · {workerStatus.pending_examples} pending · Active brain: {workerStatus.active_version || 'base model'} · Candidate: {workerStatus.candidate_version || 'none'} · Inference: {workerStatus.inference_ready ? 'ready' : workerStatus.inference_enabled ? 'not ready' : 'disabled'}
        </p>}
        {workerStatus && (
          <div className="flex flex-wrap gap-2">
            {workerStatus.candidate_version && (
              <button type="button" onClick={() => void promoteCandidate()}
                className="px-3 py-1.5 rounded-lg text-xs"
                style={{ background: 'var(--color-accent)', color: 'var(--color-on-accent)' }}>
                Promote evaluated candidate
              </button>
            )}
            {workerStatus.previous_version && (
              <button type="button" onClick={() => void rollbackBrain()}
                className="px-3 py-1.5 rounded-lg text-xs"
                style={{ border: '1px solid var(--color-border)', color: 'var(--color-text)' }}>
                Roll back brain
              </button>
            )}
          </div>
        )}

        {workerReport?.available && <p className="text-xs" style={{ color: 'var(--color-text-secondary)' }}>
          Latest report: {workerReport.latest_run?.status || workerReport.status || 'available'} · {workerReport.latest_run?.run_id || workerReport.date || 'daily inspection'}
        </p>}
      </div>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="text-sm" style={{ color: 'var(--color-text)' }}>Hardware recommendation</div>
          <div className="text-xs mt-0.5" style={{ color: 'var(--color-text-secondary)' }}>
            {recommendation.label} · {capabilities.runtime} · {capabilities.webGpuAvailable ? 'WebGPU available' : 'WebGPU unavailable or unreported'}
          </div>
          <div className="text-[11px] mt-0.5" style={{ color: 'var(--color-text-tertiary)' }}>
            Recommendation only. Training still requires the separate local desktop training service; this browser queue does not run Python fine-tuning.
          </div>
        </div>
        <span className="text-xs px-2 py-1 rounded" style={{ background: 'var(--color-bg-tertiary)', color: 'var(--color-text-secondary)' }}>
          {candidates.length} learning item{candidates.length === 1 ? '' : 's'}
        </span>
      </div>
      <div className="flex flex-wrap gap-2">
        <button type="button" onClick={exportApproved}
          className="inline-flex items-center gap-2 px-3 py-1.5 rounded-lg text-xs cursor-pointer"
          style={{ background: 'var(--color-accent)', color: 'var(--color-on-accent)' }}>
          <Download size={14} /> Export training JSONL
        </button>
        <button type="button" onClick={() => {
          clearTrainingCandidates();
          void clearLocalWorkerQueue().catch(() => {});
          refresh();
          setEditing({});
          setNotice('All saved training examples were deleted from this device.');
        }} disabled={candidates.length === 0}
          className="inline-flex items-center gap-2 px-3 py-1.5 rounded-lg text-xs cursor-pointer disabled:opacity-50"
          style={{ border: '1px solid var(--color-border)', color: 'var(--color-error)' }}>
          <Trash2 size={14} /> Delete all examples
        </button>
      </div>
      {candidates.length > 0 && (
        <div className="space-y-3">
          {candidates.map((candidate) => {
            const value = editing[candidate.id] || { prompt: candidate.prompt, answer: candidate.answer };
            const isEditing = !!editing[candidate.id];
            return (
              <article key={candidate.id} className="rounded-lg p-3 space-y-2"
                style={{ border: '1px solid var(--color-border)', background: 'var(--color-bg-secondary)' }}>
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[11px]" style={{ color: 'var(--color-text-tertiary)' }}>
                    {candidate.reason === 'automatic-conversation' ? 'Automatic capture' : candidate.reason === 'user-correction' ? 'Your correction' : 'Marked helpful'} · {candidate.sourceModelId}
                  </span>
                  <span className="text-[11px]" style={{ color: candidate.approved ? 'var(--color-success)' : 'var(--color-text-secondary)' }}>
                    {candidate.automatic ? 'Queued for training' : candidate.approved ? 'Approved' : 'Needs review'}
                  </span>
                </div>
                <label className="block text-xs" style={{ color: 'var(--color-text-secondary)' }}>Question
                  <textarea value={value.prompt} onChange={(e) => setEditing((current) => ({ ...current, [candidate.id]: { ...value, prompt: e.target.value } }))}
                    readOnly={!isEditing} rows={2} className="block w-full mt-1 p-2 rounded text-xs"
                    style={{ background: 'var(--color-bg)', color: 'var(--color-text)', border: '1px solid var(--color-border)' }} />
                </label>
                <label className="block text-xs" style={{ color: 'var(--color-text-secondary)' }}>Training answer
                  <textarea value={value.answer} onChange={(e) => setEditing((current) => ({ ...current, [candidate.id]: { ...value, answer: e.target.value } }))}
                    readOnly={!isEditing} rows={3} className="block w-full mt-1 p-2 rounded text-xs"
                    style={{ background: 'var(--color-bg)', color: 'var(--color-text)', border: '1px solid var(--color-border)' }} />
                </label>
                <div className="flex flex-wrap gap-2">
                  {isEditing ? (
                    <button type="button" onClick={() => saveEdit(candidate)} className="text-xs px-2 py-1 rounded cursor-pointer"
                      style={{ background: 'var(--color-accent)', color: 'var(--color-on-accent)' }}>Save edit</button>
                  ) : (
                    <button type="button" onClick={() => setEditing((current) => ({ ...current, [candidate.id]: { prompt: candidate.prompt, answer: candidate.answer } }))}
                      className="text-xs px-2 py-1 rounded cursor-pointer" style={{ border: '1px solid var(--color-border)', color: 'var(--color-text)' }}>Edit</button>
                  )}
                  {!candidate.approved && !candidate.automatic && !isEditing && (
                    <button type="button" onClick={() => approve(candidate)} className="text-xs px-2 py-1 rounded cursor-pointer"
                      style={{ background: 'var(--color-accent)', color: 'var(--color-on-accent)' }}>Approve for training</button>
                  )}
                  <button type="button" onClick={() => { deleteTrainingCandidate(candidate.id); void clearLocalWorkerQueue().then(syncTrainingQueueToLocalWorker).catch(() => {}); refresh(); }}
                    className="text-xs px-2 py-1 rounded cursor-pointer" style={{ color: 'var(--color-error)' }}>Delete</button>
                </div>
              </article>
            );
          })}
        </div>
      )}
      {notice && <p role="status" className="text-xs" style={{ color: 'var(--color-text-secondary)' }}>{notice}</p>}
    </section>
  );
}
