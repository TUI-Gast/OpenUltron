import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  DEVICE_PERMISSION_KEY,
  decideDeviceAction,
  disableDeviceAgent,
  enableDeviceAgent,
  getDevicePermissionState,
  setDeviceCapability,
} from './permissions';

afterEach(() => {
  vi.unstubAllGlobals();
});

function installStorage() {
  const values = new Map<string, string>();
  const storage = {
    getItem: (key: string) => values.get(key) ?? null,
    setItem: (key: string, value: string) => { values.set(key, value); },
    removeItem: (key: string) => { values.delete(key); },
    clear: () => values.clear(),
    key: (index: number) => [...values.keys()][index] ?? null,
    get length() { return values.size; },
  } as Storage;
  vi.stubGlobal('localStorage', storage);
  return storage;
}

describe('Gast Device Agent permissions', () => {
  it('starts disabled with no capabilities', () => {
    installStorage();
    expect(getDevicePermissionState().enabled).toBe(false);
    expect(decideDeviceAction('files.read').reason).toBe('agent-disabled');
  });

  it('requires explicit opt-in and individual capability grants', () => {
    installStorage();
    enableDeviceAgent(['files.read']);
    expect(decideDeviceAction('files.read').allowed).toBe(true);
    expect(decideDeviceAction('files.write').reason).toBe('capability-not-granted');
  });

  it('requires confirmation for write, external and system actions', () => {
    installStorage();
    enableDeviceAgent(['files.write', 'browser.control', 'system.settings']);
    expect(decideDeviceAction('files.write', 'write').requiresConfirmation).toBe(true);
    expect(decideDeviceAction('browser.control', 'external').requiresConfirmation).toBe(true);
    expect(decideDeviceAction('system.settings', 'system').requiresConfirmation).toBe(true);
    expect(decideDeviceAction('browser.control', 'read').requiresConfirmation).toBe(false);
  });

  it('revokes all capabilities immediately when disabled', () => {
    const storage = installStorage();
    enableDeviceAgent(['files.read', 'files.write']);
    disableDeviceAgent();
    expect(decideDeviceAction('files.read').allowed).toBe(false);
    expect(getDevicePermissionState().capabilities).toEqual([]);
    expect(JSON.parse(storage.getItem(DEVICE_PERMISSION_KEY) || '{}').enabled).toBe(false);
  });

  it('removes a capability without disabling the whole agent', () => {
    installStorage();
    enableDeviceAgent(['files.read', 'files.write']);
    setDeviceCapability('files.write', false);
    expect(decideDeviceAction('files.read').allowed).toBe(true);
    expect(decideDeviceAction('files.write').allowed).toBe(false);
  });
});
