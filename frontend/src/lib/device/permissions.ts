/**
 * Gast Device Agent permission policy.
 *
 * These are Gast-level consent choices, not operating-system permissions.
 * A selected capability still needs the relevant browser/OS permission at the
 * moment an operation is requested. No capability is enabled by default.
 */

export const DEVICE_PERMISSION_KEY = 'gast.device-agent.permissions.v1';

export type DeviceCapability =
  | 'browser.control'
  | 'files.read'
  | 'files.write'
  | 'clipboard.read'
  | 'clipboard.write'
  | 'notifications'
  | 'camera'
  | 'microphone'
  | 'native-agent'
  | 'applications.launch'
  | 'system.settings';

export interface DevicePermissionState {
  schemaVersion: 1;
  enabled: boolean;
  capabilities: DeviceCapability[];
  updatedAt: number;
}

export type DeviceActionRisk = 'read' | 'write' | 'external' | 'system';

export interface PermissionDecision {
  allowed: boolean;
  requiresConfirmation: boolean;
  reason: 'agent-disabled' | 'capability-not-granted' | 'invalid-risk' | 'allowed';
}

const DEFAULT_STATE: DevicePermissionState = {
  schemaVersion: 1,
  enabled: false,
  capabilities: [],
  updatedAt: 0,
};

const VALID_CAPABILITIES = new Set<DeviceCapability>([
  'browser.control', 'files.read', 'files.write', 'clipboard.read',
  'clipboard.write', 'notifications', 'camera', 'microphone',
  'native-agent', 'applications.launch', 'system.settings',
]);

const VALID_ACTION_RISKS = new Set<DeviceActionRisk>(['read', 'write', 'external', 'system']);
const CONFIRMATION_RISKS = new Set<DeviceActionRisk>(['write', 'external', 'system']);
let failClosedInMemory = false;

function storageOrNull(): Storage | null {
  try {
    return typeof localStorage === 'undefined' ? null : localStorage;
  } catch {
    return null;
  }
}

function normalizeState(value: unknown): DevicePermissionState {
  if (!value || typeof value !== 'object') return { ...DEFAULT_STATE };
  const raw = value as Partial<DevicePermissionState>;
  const capabilities = Array.isArray(raw.capabilities)
    ? raw.capabilities.filter((item): item is DeviceCapability =>
        typeof item === 'string' && VALID_CAPABILITIES.has(item as DeviceCapability))
    : [];
  return {
    schemaVersion: 1,
    enabled: raw.enabled === true,
    capabilities: raw.enabled === true ? [...new Set(capabilities)] : [],
    updatedAt: typeof raw.updatedAt === 'number' && Number.isFinite(raw.updatedAt) && raw.updatedAt >= 0
      ? raw.updatedAt : 0,
  };
}

export function getDevicePermissionState(): DevicePermissionState {
  if (failClosedInMemory) return { ...DEFAULT_STATE };
  const storage = storageOrNull();
  if (!storage) return { ...DEFAULT_STATE };
  try {
    return normalizeState(JSON.parse(storage.getItem(DEVICE_PERMISSION_KEY) || 'null'));
  } catch {
    return { ...DEFAULT_STATE };
  }
}

export function saveDevicePermissionState(
  enabled: boolean,
  capabilities: DeviceCapability[],
): DevicePermissionState {
  const next = normalizeState({
    schemaVersion: 1,
    enabled,
    capabilities: enabled ? capabilities : [],
    updatedAt: Date.now(),
  });
  const storage = storageOrNull();
  if (!storage) {
    failClosedInMemory = true;
    return { ...DEFAULT_STATE };
  }
  try {
    storage.setItem(DEVICE_PERMISSION_KEY, JSON.stringify(next));
    failClosedInMemory = false;
    return next;
  } catch {
    // Never report a grant that cannot be persisted and re-checked by the
    // action gate. Also clear any older grant if the browser permits removal.
    failClosedInMemory = true;
    try {
      storage.removeItem(DEVICE_PERMISSION_KEY);
    } catch {
      // The in-memory gate remains closed for this page session.
    }
    return { ...DEFAULT_STATE };
  }
}

export function setDeviceCapability(
  capability: DeviceCapability,
  granted: boolean,
): DevicePermissionState {
  const current = getDevicePermissionState();
  const selected = new Set(current.capabilities);
  if (granted) selected.add(capability);
  else selected.delete(capability);
  return saveDevicePermissionState(current.enabled, [...selected]);
}

export function enableDeviceAgent(capabilities: DeviceCapability[]): DevicePermissionState {
  return saveDevicePermissionState(true, capabilities);
}

export function disableDeviceAgent(): DevicePermissionState {
  return saveDevicePermissionState(false, []);
}

export function decideDeviceAction(
  capability: DeviceCapability,
  risk: DeviceActionRisk = 'read',
): PermissionDecision {
  const state = getDevicePermissionState();
  if (!state.enabled) {
    return { allowed: false, requiresConfirmation: false, reason: 'agent-disabled' };
  }
  if (!state.capabilities.includes(capability)) {
    return { allowed: false, requiresConfirmation: false, reason: 'capability-not-granted' };
  }
  if (!VALID_ACTION_RISKS.has(risk)) {
    return { allowed: false, requiresConfirmation: false, reason: 'invalid-risk' };
  }
  return {
    allowed: true,
    requiresConfirmation: CONFIRMATION_RISKS.has(risk),
    reason: 'allowed',
  };
}
