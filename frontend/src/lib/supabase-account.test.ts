import { describe, expect, it } from 'vitest';
import {
  decryptProviderCredential,
  encryptProviderCredential,
} from './supabase-account';

describe('encrypted provider credential backup', () => {
  it('encrypts and decrypts with the same vault passphrase', async () => {
    const record = await encryptProviderCredential('test-gemini-key', 'a sufficiently long vault passphrase');
    expect(record.ciphertext).not.toContain('test-gemini-key');
    await expect(decryptProviderCredential(record, 'a sufficiently long vault passphrase'))
      .resolves.toBe('test-gemini-key');
  });

  it('rejects a wrong vault passphrase', async () => {
    const record = await encryptProviderCredential('test-gemini-key', 'correct passphrase length');
    await expect(decryptProviderCredential(record, 'incorrect passphrase length'))
      .rejects.toBeDefined();
  });

  it('requires a long vault passphrase', async () => {
    await expect(encryptProviderCredential('key', 'short'))
      .rejects.toThrow('at least 12 characters');
  });
});
