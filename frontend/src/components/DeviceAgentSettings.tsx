import { useCallback, useEffect, useState } from 'react';
import { ShieldCheck, RefreshCw, MonitorSmartphone, Cpu, HardDrive, Zap } from 'lucide-react';
import { detectDeviceCapabilities, type DeviceCapabilities } from '../lib/device/capabilities';
import {
  disableDeviceAgent,
  enableDeviceAgent,
  getDevicePermissionState,
  setDeviceCapability,
  type DeviceCapability,
  type DevicePermissionState,
} from '../lib/device/permissions';

const OPTIONS: Array<{ id: DeviceCapability; label: string; detail: string }> = [
  { id: 'browser.control', label: 'Browser interactions', detail: 'Use browser features and interact with supported Gast-controlled pages.' },
  { id: 'files.read', label: 'Selected file access', detail: 'Read files only after you choose them in a browser file picker.' },
  { id: 'files.write', label: 'Create and edit selected files', detail: 'Write only through supported, user-authorized file handles or downloads.' },
  { id: 'clipboard.read', label: 'Read clipboard', detail: 'Only when the browser supports it and its permission is granted.' },
  { id: 'clipboard.write', label: 'Write clipboard', detail: 'Copy content after a user action and browser permission.' },
  { id: 'notifications', label: 'Notifications', detail: 'Show Gast notifications after browser permission is granted.' },
  { id: 'camera', label: 'Camera', detail: 'Use only after a separate browser camera prompt.' },
  { id: 'microphone', label: 'Microphone', detail: 'Use only after a separate browser microphone prompt.' },
];

function formatBytes(bytes: number | null): string {
  if (bytes === null) return 'Unavailable';
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  let value = bytes;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) { value /= 1024; unit += 1; }
  return `${value.toFixed(value >= 10 || unit === 0 ? 0 : 1)} ${units[unit]}`;
}

function platformLabel(device: DeviceCapabilities): string {
  const platform = device.platform === 'unknown' ? 'Unknown platform' : device.platform;
  return `${platform} · ${device.browserName} · ${device.isPwa ? 'PWA' : 'browser'}`;
}

export function DeviceAgentSettings() {
  const [device, setDevice] = useState<DeviceCapabilities | null>(null);
  const [permission, setPermission] = useState<DevicePermissionState>(() => getDevicePermissionState());
  const [scanning, setScanning] = useState(false);
  const [permissionError, setPermissionError] = useState('');

  const refresh = useCallback(async () => {
    setScanning(true);
    try {
      setDevice(await detectDeviceCapabilities());
    } finally {
      setScanning(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const toggleAgent = (enabled: boolean) => {
    setPermissionError('');
    const next = enabled ? enableDeviceAgent([]) : disableDeviceAgent();
    setPermission(next);
    if (enabled && !next.enabled) {
      setPermissionError('Gast could not save this permission choice in browser storage. Device access remains disabled.');
    }
  };

  const toggleCapability = (capability: DeviceCapability, checked: boolean) => {
    setPermissionError('');
    const next = setDeviceCapability(capability, checked);
    setPermission(next);
    if (permission.enabled && !next.enabled) {
      setPermissionError('Gast could not save this permission change. Device access has been disabled for safety.');
    }
  };

  return (
    <section className="rounded-xl p-5" style={{ background: 'var(--color-surface)', border: '1px solid var(--color-border)' }}>
      <div className="flex items-start justify-between gap-3 mb-4">
        <div>
          <div className="flex items-center gap-2">
            <ShieldCheck size={17} style={{ color: 'var(--color-accent)' }} />
            <h3 className="text-sm font-semibold" style={{ color: 'var(--color-text)' }}>Gast Device Agent</h3>
          </div>
          <p className="text-xs mt-1" style={{ color: 'var(--color-text-secondary)' }}>
            Choose what Gast may do in this browser or PWA. Nothing is enabled until you opt in.
          </p>
        </div>
        <button type="button" onClick={() => void refresh()} disabled={scanning}
          className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs cursor-pointer disabled:opacity-50"
          style={{ border: '1px solid var(--color-border)', color: 'var(--color-text-secondary)' }}>
          <RefreshCw size={12} className={scanning ? 'animate-spin' : ''} /> Refresh
        </button>
      </div>

      <div className="rounded-lg p-3 mb-4" style={{ background: 'var(--color-bg-secondary)' }}>
        <div className="flex items-center gap-2 text-xs font-medium" style={{ color: 'var(--color-text)' }}>
          <MonitorSmartphone size={14} /> {device ? platformLabel(device) : 'Detecting device…'}
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 mt-3">
          <div className="flex items-center gap-2">
            <Cpu size={14} style={{ color: 'var(--color-text-tertiary)' }} />
            <div className="text-[11px]" style={{ color: 'var(--color-text-secondary)' }}>
              {device?.hardwareConcurrency ?? '—'} CPU threads · {device?.deviceMemoryGiB ?? '—'} GB memory hint
            </div>
          </div>
          <div className="flex items-center gap-2">
            <HardDrive size={14} style={{ color: 'var(--color-text-tertiary)' }} />
            <div className="text-[11px]" style={{ color: 'var(--color-text-secondary)' }}>
              {formatBytes(device?.browserStorage.availableBytes ?? null)} browser storage estimate
            </div>
          </div>
          <div className="flex items-center gap-2">
            <Zap size={14} style={{ color: 'var(--color-text-tertiary)' }} />
            <div className="text-[11px]" style={{ color: 'var(--color-text-secondary)' }}>
              {device?.features.webGpuDeviceAvailable ? 'WebGPU device test passed' : 'WebGPU device unavailable'}
            </div>
          </div>
        </div>
        <p className="text-[10px] mt-2" style={{ color: 'var(--color-text-tertiary)' }}>
          Browser storage is this site's quota estimate, not the device's total free disk space. Detection does not open files or request device permissions.
        </p>
      </div>

      <label className="flex items-center justify-between gap-3 py-3 cursor-pointer" style={{ borderBottom: '1px solid var(--color-border-subtle)' }}>
        <span>
          <span className="block text-sm font-medium" style={{ color: 'var(--color-text)' }}>Enable Gast Device Agent</span>
          <span className="block text-xs mt-0.5" style={{ color: 'var(--color-text-tertiary)' }}>You can turn it off at any time. All Gast permissions are revoked when disabled.</span>
        </span>
        <input type="checkbox" checked={permission.enabled} onChange={(e) => toggleAgent(e.target.checked)} />
      </label>

      {permissionError && (
        <p role="alert" className="text-xs mt-2" style={{ color: 'var(--color-error)' }}>
          {permissionError}
        </p>
      )}

      {permission.enabled && (
        <div className="pt-2">
          <p className="text-xs mb-2" style={{ color: 'var(--color-text-secondary)' }}>Select individual capabilities:</p>
          {OPTIONS.map((option) => (
            <label key={option.id} className="flex items-start justify-between gap-3 py-2 cursor-pointer">
              <span>
                <span className="block text-xs font-medium" style={{ color: 'var(--color-text)' }}>{option.label}</span>
                <span className="block text-[11px] mt-0.5" style={{ color: 'var(--color-text-tertiary)' }}>{option.detail}</span>
              </span>
              <input type="checkbox" checked={permission.capabilities.includes(option.id)}
                onChange={(e) => toggleCapability(option.id, e.target.checked)} />
            </label>
          ))}
        </div>
      )}

      <p className="text-[10px] mt-3" style={{ color: 'var(--color-text-tertiary)' }}>
        Gast's choices do not replace browser or operating-system permission prompts. Writing, external and system-level actions will require separate confirmation. Full device control needs a separately installed companion agent and is not provided by a website toggle.
      </p>
    </section>
  );
}
