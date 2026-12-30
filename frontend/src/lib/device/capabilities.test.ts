import { afterEach, describe, expect, it, vi } from 'vitest';
import { detectDeviceCapabilities } from './capabilities';

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('detectDeviceCapabilities', () => {
  it('reports conservative defaults when optional browser APIs are missing', async () => {
    vi.stubGlobal('navigator', {
      userAgent: 'Mozilla/5.0 (X11; Linux x86_64) Firefox/130.0',
      hardwareConcurrency: 4,
      storage: { estimate: vi.fn().mockRejectedValue(new Error('blocked')) },
    });
    vi.stubGlobal('window', {
      isSecureContext: false,
      matchMedia: () => ({ matches: false }),
    });

    const result = await detectDeviceCapabilities();
    expect(result.platform).toBe('linux');
    expect(result.browserName).toBe('firefox');
    expect(result.hardwareConcurrency).toBe(4);
    expect(result.browserStorage.estimateAvailable).toBe(false);
    expect(result.features.webGpuDeviceAvailable).toBe(false);
    expect(result.features.filePicker).toBe(false);
  });

  it('does not claim GPU usability when adapter/device creation fails', async () => {
    vi.stubGlobal('navigator', {
      userAgent: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/130.0',
      gpu: { requestAdapter: vi.fn().mockResolvedValue({
        requestDevice: vi.fn().mockRejectedValue(new Error('device unavailable')),
      }) },
    });
    vi.stubGlobal('window', {
      isSecureContext: true,
      matchMedia: () => ({ matches: false }),
    });

    const result = await detectDeviceCapabilities();
    expect(result.features.webGpuApi).toBe(true);
    expect(result.features.webGpuAdapterAvailable).toBe(true);
    expect(result.features.webGpuDeviceAvailable).toBe(false);
  });

  it('reports available browser storage only from quota minus usage', async () => {
    vi.stubGlobal('navigator', {
      userAgent: 'Mozilla/5.0 (CrOS x86_64 14541.0.0) Chrome/130.0',
      storage: { estimate: vi.fn().mockResolvedValue({ usage: 30, quota: 100 }) },
    });
    vi.stubGlobal('window', {
      isSecureContext: true,
      matchMedia: () => ({ matches: true }),
    });

    const result = await detectDeviceCapabilities();
    expect(result.platform).toBe('chromeos');
    expect(result.isPwa).toBe(true);
    expect(result.browserStorage.availableBytes).toBe(70);
  });
});
