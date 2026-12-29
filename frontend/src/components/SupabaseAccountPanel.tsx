import { useCallback, useEffect, useState } from 'react';
import { Check, Cloud, KeyRound, LogOut, RefreshCw, ShieldCheck } from 'lucide-react';
import { saveCloudKey } from '../lib/api';
import {
  decryptProviderCredential,
  encryptProviderCredential,
  fetchEncryptedGeminiCredential,
  getFreshSupabaseSession,
  removeEncryptedGeminiCredential,
  saveEncryptedGeminiCredential,
  signInSupabaseAccount,
  signOutSupabaseAccount,
  signUpSupabaseAccount,
  testGeminiApiKey,
  type SupabaseAccountSession,
} from '../lib/supabase-account';

export function SupabaseAccountPanel() {
  const [session, setSession] = useState<SupabaseAccountSession | null>(null);
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [vaultPassphrase, setVaultPassphrase] = useState('');
  const [apiKey, setApiKey] = useState('');
  const [hasBackup, setHasBackup] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [mode, setMode] = useState<'signin' | 'signup'>('signin');

  const refreshBackupStatus = useCallback(async (active: SupabaseAccountSession) => {
    try {
      setHasBackup(!!(await fetchEncryptedGeminiCredential(active)));
    } catch {
      setHasBackup(false);
    }
  }, []);

  useEffect(() => {
    let alive = true;
    getFreshSupabaseSession().then((fresh) => {
      if (!alive) return;
      setSession(fresh);
      if (fresh) void refreshBackupStatus(fresh);
    }).catch(() => {});
    return () => { alive = false; };
  }, [refreshBackupStatus]);

  const runAuth = async () => {
    setBusy(true); setError(''); setMessage('');
    try {
      if (mode === 'signup') {
        const result = await signUpSupabaseAccount(email.trim(), password);
        setPassword('');
        if (!result.session) {
          setMessage('Account created. Check your email to confirm it, then sign in.');
          return;
        }
        setSession(result.session);
        setMessage('Account created and signed in.');
        await refreshBackupStatus(result.session);
      } else {
        const next = await signInSupabaseAccount(email.trim(), password);
        setSession(next);
        setPassword('');
        setMessage('Signed in.');
        await refreshBackupStatus(next);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Account request failed.');
    } finally { setBusy(false); }
  };

  const testKey = async () => {
    if (!apiKey.trim()) return;
    setBusy(true); setError(''); setMessage('');
    try {
      await testGeminiApiKey(apiKey.trim());
      setMessage('Gemini API key works.');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Gemini key test failed.');
    } finally { setBusy(false); }
  };

  const saveKey = async () => {
    if (!session) { setError('Sign in first.'); return; }
    if (!apiKey.trim()) { setError('Enter a Gemini API key first.'); return; }
    if (vaultPassphrase.length < 12) { setError('Vault passphrase must be at least 12 characters. Keep it safe: it cannot be reset by Supabase.'); return; }
    setBusy(true); setError(''); setMessage('');
    try {
      // Prepare the encrypted backup before changing either stored copy.
      const encrypted = await encryptProviderCredential(apiKey.trim(), vaultPassphrase);
      // Save locally first. A failed cloud backup must never leave the user
      // believing the only copy is safely backed up when the local save failed.
      await saveCloudKey('GEMINI_API_KEY', apiKey.trim());
      window.dispatchEvent(new Event('openjarvis-cloud-key-status-changed'));
      try {
        await saveEncryptedGeminiCredential(session, encrypted);
        setHasBackup(true);
        setApiKey('');
        setMessage('Gemini key saved in this device’s secure storage and backed up encrypted to your account.');
      } catch (backupError) {
        setApiKey('');
        setMessage('Gemini key saved on this device, but cloud backup failed. Your local key is safe; retry backup when connected.');
        setError(backupError instanceof Error ? backupError.message : 'Cloud backup failed.');
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not save the Gemini key.');
    } finally { setBusy(false); }
  };

  const restoreKey = async () => {
    if (!session) return;
    if (vaultPassphrase.length < 12) { setError('Enter your vault passphrase to unlock the backup.'); return; }
    setBusy(true); setError(''); setMessage('');
    try {
      const record = await fetchEncryptedGeminiCredential(session);
      if (!record) throw new Error('No Gemini backup was found for this account.');
      const decrypted = await decryptProviderCredential(record, vaultPassphrase);
      await saveCloudKey('GEMINI_API_KEY', decrypted);
      window.dispatchEvent(new Event('openjarvis-cloud-key-status-changed'));
      setMessage('Gemini key restored to this device’s secure storage.');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not restore the Gemini key.');
    } finally { setBusy(false); }
  };

  const removeKey = async () => {
    if (!session) return;
    setBusy(true); setError(''); setMessage('');
    try {
      // Remove the device copy first. If the cloud delete fails, keep the
      // backup status visible so the user knows it still exists.
      await saveCloudKey('GEMINI_API_KEY', '');
      window.dispatchEvent(new Event('openjarvis-cloud-key-status-changed'));
      try {
        await removeEncryptedGeminiCredential(session);
        setHasBackup(false);
        setMessage('Gemini key removed from this device and encrypted cloud backup.');
      } catch (backupError) {
        setHasBackup(true);
        setMessage('Gemini key removed from this device, but its encrypted cloud backup could not be deleted.');
        setError(backupError instanceof Error ? backupError.message : 'Cloud backup deletion failed.');
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not remove the Gemini key.');
    } finally { setBusy(false); }
  };

  const signOut = async () => {
    setBusy(true); setError(''); setMessage('');
    try {
      await signOutSupabaseAccount();
      setSession(null); setHasBackup(false); setVaultPassphrase('');
      setMessage('Signed out. Your local Gemini key remains in desktop secure storage.');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Sign out failed.');
    } finally { setBusy(false); }
  };

  const inputStyle = {
    background: 'var(--color-bg-secondary)',
    color: 'var(--color-text)',
    border: '1px solid var(--color-border)',
  };

  return (
    <section className="rounded-xl p-5" style={{ background: 'var(--color-surface)', border: '1px solid var(--color-border)' }}>
      <div className="flex items-center gap-2 mb-2">
        <Cloud size={16} style={{ color: 'var(--color-accent)' }} />
        <h3 className="text-sm font-semibold" style={{ color: 'var(--color-text)' }}>OpenUltron Cloud Account</h3>
      </div>
      <p className="text-xs mb-4" style={{ color: 'var(--color-text-secondary)' }}>
        Optional email/password sign-in for encrypted Gemini-key backup. Your custom inference server settings stay on this device and are not synced.
      </p>

      {!session ? (
        <div className="flex flex-col gap-2">
          <div className="flex gap-2">
            <input value={email} onChange={(e) => setEmail(e.target.value)} type="email" autoComplete="email" placeholder="Email" className="min-w-0 flex-1 px-3 py-2 rounded-lg text-xs" style={inputStyle} />
            <input value={password} onChange={(e) => setPassword(e.target.value)} type="password" autoComplete={mode === 'signup' ? 'new-password' : 'current-password'} placeholder="Password" className="min-w-0 flex-1 px-3 py-2 rounded-lg text-xs" style={inputStyle} />
          </div>
          <div className="flex items-center gap-2">
            <button type="button" disabled={busy || !email.trim() || !password} onClick={() => void runAuth()} className="px-3 py-2 rounded-lg text-xs font-medium disabled:opacity-50" style={{ background: 'var(--color-accent)', color: 'white' }}>
              {busy ? 'Please wait…' : mode === 'signup' ? 'Create account' : 'Sign in'}
            </button>
            <button type="button" onClick={() => setMode(mode === 'signup' ? 'signin' : 'signup')} className="text-xs underline" style={{ color: 'var(--color-accent)' }}>
              {mode === 'signup' ? 'Already have an account?' : 'Create account'}
            </button>
          </div>
        </div>
      ) : (
        <div className="flex flex-col gap-3">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs" style={{ color: 'var(--color-text-secondary)' }}>Signed in as <strong>{session.user.email || 'OpenUltron account'}</strong></span>
            <button type="button" disabled={busy} onClick={() => void signOut()} className="flex items-center gap-1 text-xs" style={{ color: 'var(--color-text-secondary)' }}><LogOut size={13} /> Sign out</button>
          </div>
          <div className="rounded-lg p-3" style={{ background: 'var(--color-bg-secondary)' }}>
            <div className="flex items-center gap-2 mb-2">
              <KeyRound size={14} style={{ color: 'var(--color-accent)' }} />
              <span className="text-xs font-medium" style={{ color: 'var(--color-text)' }}>Gemini API key</span>
              <span className="text-[10px]" style={{ color: hasBackup ? 'var(--color-success)' : 'var(--color-text-tertiary)' }}>{hasBackup ? 'Encrypted backup saved' : 'No cloud backup'}</span>
            </div>
            <input value={apiKey} onChange={(e) => setApiKey(e.target.value)} type="password" autoComplete="off" placeholder="Paste Gemini API key" className="w-full px-3 py-2 rounded-lg text-xs mb-2" style={inputStyle} />
            <input value={vaultPassphrase} onChange={(e) => setVaultPassphrase(e.target.value)} type="password" autoComplete="off" placeholder="Vault passphrase (12+ characters)" className="w-full px-3 py-2 rounded-lg text-xs mb-2" style={inputStyle} />
            <p className="text-[10px] mb-3" style={{ color: 'var(--color-text-tertiary)' }}>
              This passphrase encrypts the backup on your device. It is never sent to Supabase. If you lose it, the backup cannot be decrypted.
            </p>
            <div className="flex flex-wrap gap-2">
              <button type="button" disabled={busy || !apiKey.trim()} onClick={() => void testKey()} className="px-3 py-2 rounded-lg text-xs disabled:opacity-50" style={{ border: '1px solid var(--color-border)', color: 'var(--color-text)' }}>Test key</button>
              <button type="button" disabled={busy || !apiKey.trim() || vaultPassphrase.length < 12} onClick={() => void saveKey()} className="px-3 py-2 rounded-lg text-xs disabled:opacity-50" style={{ background: 'var(--color-accent)', color: 'white' }}>Save & backup</button>
              <button type="button" disabled={busy || !hasBackup || vaultPassphrase.length < 12} onClick={() => void restoreKey()} className="flex items-center gap-1 px-3 py-2 rounded-lg text-xs disabled:opacity-50" style={{ border: '1px solid var(--color-border)', color: 'var(--color-text)' }}><RefreshCw size={12} /> Restore</button>
              <button type="button" disabled={busy || !hasBackup} onClick={() => void removeKey()} className="px-3 py-2 rounded-lg text-xs disabled:opacity-50" style={{ border: '1px solid var(--color-error)', color: 'var(--color-error)' }}>Remove</button>
            </div>
          </div>
          <div className="flex items-center gap-2 text-[10px]" style={{ color: 'var(--color-text-tertiary)' }}>
            <ShieldCheck size={13} /> AES-256-GCM client-side encryption · per-account RLS · local OS secure storage
          </div>
        </div>
      )}
      {busy && <p className="text-xs mt-3" style={{ color: 'var(--color-text-secondary)' }}>Working…</p>}
      {message && <p className="flex items-center gap-1 text-xs mt-3" style={{ color: 'var(--color-success)' }}><Check size={13} /> {message}</p>}
      {error && <p className="text-xs mt-3" style={{ color: 'var(--color-error)' }}>{error}</p>}
    </section>
  );
}
