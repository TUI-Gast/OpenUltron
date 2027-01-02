# Gast Universal Device Control

## Goal

Provide one Gast task and permission system across web/PWA and optional native companion agents. Browser-only operation is intentionally limited to APIs the current browser and operating system expose.

## First milestone: passive detection + explicit permissions

Implemented in `frontend/src/lib/device/`:

- `detectDeviceCapabilities()` detects platform hints, browser/PWA state, secure-context status, hardware concurrency, exposed device-memory hints, browser-origin storage estimates, and supported browser APIs. Hardware values are hints, not a complete hardware inventory; iPadOS desktop-style Safari user agents are handled.
- WebGPU is reported usable only after requesting an adapter and successfully creating a temporary device. The temporary device is immediately destroyed.
- Storage estimates describe the current browser origin's quota/usage. They are not a measurement of total physical disk space.
- Detection does not request permissions or access user files, camera, microphone, clipboard, Bluetooth or USB.
- Device Agent permissions are disabled by default and each capability is granted separately.
- Disabling Device Agent clears all Gast-level grants. If browser storage cannot persist a permission change, the permission gate fails closed for the current page session and the settings UI reports the failure.
- Write, external and system-risk actions are marked as requiring a separate per-action confirmation.

## Permission layers

A Gast capability grant is not an operating-system permission. Before using a browser API, Gast must still invoke its native browser permission flow (for example, a file picker or media permission prompt). Native companion adapters must request the corresponding OS permission and must never treat a website toggle as OS authorization.

## Browser/PWA limits

A PWA cannot silently control the entire operating system. It can use supported browser APIs, user-selected files, and supported installed-app integrations. Full app/system automation requires a signed, separately installed companion agent with platform-specific permission handling. iOS and managed ChromeOS environments impose additional restrictions.

## Security invariants

1. No permissions are granted by default.
2. Detection is passive.
3. No background device control without explicit enablement.
4. Every capability is individually selectable and revocable.
5. High-impact actions require a separate confirmation at execution time.
6. Unsupported APIs are reported as unavailable; Gast must not fake support.
