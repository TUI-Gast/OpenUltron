/**
 * Gast Universal Device Control — browser/PWA capability detection.
 *
 * Detection is deliberately passive: it never requests permissions, reads files,
 * opens devices, or starts background control. Browser storage figures are
 * estimates for this origin, not total physical device storage.
 */

export type DevicePlatform =
  | 'android' | 'ios' | 'chromeos' | 'windows' | 'macos' | 'linux' | 'unknown';

export interface DeviceCapabilities {
  detectedAt: number;
  platform: DevicePlatform;
  platformSource: 'user-agent-hints' | 'user-agent' | 'unknown';
  browserName: 'chrome' | 'edge' | 'firefox' | 'safari' | 'unknown';
  isPwa: boolean;
  isSecureContext: boolean;
  hardwareConcurrency: number | null;
  deviceMemoryGiB: number | null;
  browserStorage: {
    usageBytes: number | null;
    quotaBytes: number | null;
    availableBytes: number | null;
    estimateAvailable: boolean;
  };
  features: {
    webGpuApi: boolean;
    webGpuAdapterAvailable: boolean;
    webGpuDeviceAvailable: boolean;
    filePicker: boolean;
    directoryPicker: boolean;
    clipboardRead: boolean;
    clipboardWrite: boolean;
    notifications: boolean;
    serviceWorker: boolean;
    mediaDevices: boolean;
    microphoneApi: boolean;
    cameraApi: boolean;
    bluetoothApi: boolean;
    usbApi: boolean;
  };
}

type NavigatorWithHints = Navigator & {
  deviceMemory?: number;
  userAgentData?: {
    platform?: string;
    brands?: Array<{ brand: string; version: string }>;
  };
  gpu?: {
    requestAdapter: () => Promise<{
      requestDevice: () => Promise<{ destroy?: () => void }>;
    } | null>;
  };
};

type ExtendedWindow = Window & {
  showOpenFilePicker?: unknown;
  showDirectoryPicker?: unknown;
};

function detectPlatform(nav: NavigatorWithHints): {
  platform: DevicePlatform;
  source: DeviceCapabilities['platformSource'];
} {
  const hinted = nav.userAgentData?.platform?.toLowerCase() ?? '';
  const ua = nav.userAgent.toLowerCase();
  const value = hinted || ua;

  if (/android/.test(value)) return { platform: 'android', source: hinted ? 'user-agent-hints' : 'user-agent' };
  // iPadOS may present a desktop-style Macintosh user agent in Safari.
  if (/iphone|ipad|ipod|ios/.test(value)
    || (!hinted && /macintosh|mac os/.test(ua) && (nav.maxTouchPoints ?? 0) > 1)) {
    return { platform: 'ios', source: hinted ? 'user-agent-hints' : 'user-agent' };
  }
  if (/cros/.test(ua) || /chrome.?os/.test(value)) return { platform: 'chromeos', source: 'user-agent' };
  if (/windows/.test(value)) return { platform: 'windows', source: hinted ? 'user-agent-hints' : 'user-agent' };
  if (/macintosh|mac os|macos/.test(value)) return { platform: 'macos', source: hinted ? 'user-agent-hints' : 'user-agent' };
  if (/linux/.test(value)) return { platform: 'linux', source: hinted ? 'user-agent-hints' : 'user-agent' };
  return { platform: 'unknown', source: value ? 'user-agent' : 'unknown' };
}

function detectBrowser(nav: NavigatorWithHints): DeviceCapabilities['browserName'] {
  const ua = nav.userAgent.toLowerCase();
  if (/edg\//.test(ua)) return 'edge';
  if (/firefox\//.test(ua)) return 'firefox';
  if (/chrome\//.test(ua) && !/edg\//.test(ua)) return 'chrome';
  if (/safari\//.test(ua) && !/chrome\//.test(ua)) return 'safari';
  return 'unknown';
}

async function probeWebGpu(nav: NavigatorWithHints): Promise<{
  api: boolean; adapter: boolean; device: boolean;
}> {
  if (!nav.gpu || typeof nav.gpu.requestAdapter !== 'function') {
    return { api: false, adapter: false, device: false };
  }
  try {
    const adapter = await nav.gpu.requestAdapter();
    if (!adapter) return { api: true, adapter: false, device: false };
    try {
      const device = await adapter.requestDevice();
      device.destroy?.();
      return { api: true, adapter: true, device: true };
    } catch {
      return { api: true, adapter: true, device: false };
    }
  } catch {
    return { api: true, adapter: false, device: false };
  }
}

export async function detectDeviceCapabilities(): Promise<DeviceCapabilities> {
  const nav = navigator as NavigatorWithHints;
  const win = window as ExtendedWindow;
  const platform = detectPlatform(nav);
  let usageBytes: number | null = null;
  let quotaBytes: number | null = null;
  let estimateAvailable = false;

  try {
    if (nav.storage?.estimate) {
      const estimate = await nav.storage.estimate();
      usageBytes = typeof estimate.usage === 'number' && Number.isFinite(estimate.usage) && estimate.usage >= 0
        ? estimate.usage : null;
      quotaBytes = typeof estimate.quota === 'number' && Number.isFinite(estimate.quota) && estimate.quota >= 0
        ? estimate.quota : null;
      estimateAvailable = true;
    }
  } catch {
    // Storage estimates are optional and may be denied by the browser.
  }

  const gpu = await probeWebGpu(nav);
  const standalone = window.matchMedia?.('(display-mode: standalone)').matches ?? false;
  const legacyStandalone = (nav as Navigator & { standalone?: boolean }).standalone === true;
  const mediaDevices = !!nav.mediaDevices;
  const secure = window.isSecureContext === true;

  return {
    detectedAt: Date.now(),
    platform: platform.platform,
    platformSource: platform.source,
    browserName: detectBrowser(nav),
    isPwa: standalone || legacyStandalone,
    isSecureContext: secure,
    hardwareConcurrency: Number.isInteger(nav.hardwareConcurrency) && nav.hardwareConcurrency > 0
      ? nav.hardwareConcurrency : null,
    deviceMemoryGiB: typeof nav.deviceMemory === 'number' && Number.isFinite(nav.deviceMemory) && nav.deviceMemory > 0
      ? nav.deviceMemory : null,
    browserStorage: {
      usageBytes,
      quotaBytes,
      availableBytes: quotaBytes !== null && usageBytes !== null
        ? Math.max(0, quotaBytes - usageBytes) : null,
      estimateAvailable,
    },
    features: {
      webGpuApi: gpu.api,
      webGpuAdapterAvailable: gpu.adapter,
      webGpuDeviceAvailable: gpu.device,
      filePicker: typeof win.showOpenFilePicker === 'function',
      directoryPicker: typeof win.showDirectoryPicker === 'function',
      clipboardRead: !!nav.clipboard?.read,
      clipboardWrite: !!nav.clipboard?.write,
      notifications: 'Notification' in window,
      serviceWorker: 'serviceWorker' in nav,
      mediaDevices,
      microphoneApi: mediaDevices && !!nav.mediaDevices?.getUserMedia,
      cameraApi: mediaDevices && !!nav.mediaDevices?.getUserMedia,
      bluetoothApi: 'bluetooth' in nav,
      usbApi: 'usb' in nav,
    },
  };
}
