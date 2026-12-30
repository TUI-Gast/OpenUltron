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

  it('detects iPadOS when Safari reports a desktop Macintosh user agent', async () => {
    vi.stubGlobal('navigator', {
      userAgent: 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15) AppleWebKit/605.1.15 Version/17.0 Safari/605.1.15',
      maxTouchPoints: 5,
    });
    vi.stubGlobal('window', {
      isSecureContext: true,
      matchMedia: () => ({ matches: false }),
    });

    const result = await detectDeviceCapabilities();
    expect(result.platform).toBe('ios');
  });

  it('rejects invalid hardware hints and invalid storage numbers', async () => {
    vi.stubGlobal('navigator', {
      userAgent: 'Mozilla/5.0 (X11; Linux x86_64) Chrome/130.0',
      hardwareConcurrency: 0,
      deviceMemory: Number.POSITIVE_INFINITY,
      storage: { estimate: vi.fn().mockResolvedValue({ usage: -10, quota: Number.POSITIVE_INFINITY }) },
    });
    vi.stubGlobal('window', {
      isSecureContext: true,
      matchMedia: () => ({ matches: false }),
    });

    const result = await detectDeviceCapabilities();
    expect(result.hardwareConcurrency).toBeNull();
    expect(result.deviceMemoryGiB).toBeNull();
    expect(result.browserStorage.usageBytes).toBeNull();
    expect(result.browserStorage.quotaBytes).toBeNull();
    expect(result.browserStorage.availableBytes).toBeNull();
  });

  it('destroys a temporary WebGPU device after a successful capability probe', async () => {
    const destroy = vi.fn();
    vi.stubGlobal('navigator', {
      userAgent: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/130.0',
      gpu: { requestAdapter: vi.fn().mockResolvedValue({
        requestDevice: vi.fn().mockResolvedValue({ destroy }),
      }) },
    });
    vi.stubGlobal('window', {
      isSecureContext: true,
      matchMedia: () => ({ matches: false }),
    });

    const result = await detectDeviceCapabilities();
    expect(result.features.webGpuDeviceAvailable).toBe(true);
    expect(destroy).toHaveBeenCalledOnce();
  });
});
