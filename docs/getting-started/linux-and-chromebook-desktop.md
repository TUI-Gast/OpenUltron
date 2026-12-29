# Gast Desktop on Linux and Gast on Chromebooks

Gast Desktop is built with Tauri for Linux x86_64. The desktop release workflow already builds the Linux package and publishes Debian `.deb` and AppImage downloads alongside the other desktop installers.

## Linux laptops and desktop PCs

1. Open the [OpenUltron desktop releases](https://github.com/TUI-Gast/OpenUltron/releases).
2. Download the Linux **`.deb`** package for a Debian/Ubuntu-based distribution, or the **AppImage** for a compatible Linux desktop.
3. For a Debian/Ubuntu-based system, open a terminal in the download folder and run:

   ```bash
   sudo apt install ./Ultron_amd64.deb
   ```

   Use the exact downloaded filename if its version number is included.
4. Launch **Gast** from the desktop app menu.

The AppImage alternative can be started from a terminal after making it executable:

```bash
chmod +x ./Ultron_*_amd64.AppImage
./Ultron_*_amd64.AppImage
```

## Chromebooks (ChromeOS) — no Linux required

The Chromebook route is the **Gast web app installed as a Progressive Web App (PWA)**. It uses ChromeOS and Chrome only: no Linux development environment, Terminal, Developer Mode, .deb, or AppImage.

Once a supported HTTPS Gast web deployment is available:

1. Open the Gast website in **Google Chrome**.
2. If Chrome shows the **Install Gast** button inside the app, click it and confirm **Install**.
3. If the button is not shown, open Chrome's **⋮** menu and choose **Install page as app** or **Install Gast** (wording depends on ChromeOS version).
4. Open **Gast** from the ChromeOS Launcher. Chrome runs it in its own app window and can pin it to the shelf.

The install button uses Chrome's native beforeinstallprompt event and appears only when Chrome considers the site installable. The PWA manifest and app icons are included in the frontend.

**Important backend requirement:** installing the PWA installs the web interface, not the Python Ultron server. A working Chromebook experience also requires Gast to be served from an HTTPS deployment with its API endpoints available on the same origin (or a correctly configured secure API origin). The current development setup proxies API requests to a local Ultron process; a static frontend-only host will open the interface but will not make AI chat work. Do not enter a localhost API URL in a hosted Chromebook app—localhost would refer to the Chromebook itself.

**Current status:** The native Chrome install-button code, manifest icons, and setup instructions are committed on the feature branch. No public Chromebook URL has been deployed, and hosted AI/API functionality has not been verified.

## Optional Linux desktop route

The native Tauri app can still be used inside ChromeOS's Linux development environment on supported devices, but this is optional and is not the recommended route for a Chromebook user who cannot or does not want to enable Linux.

1. Open **Settings → About ChromeOS → Developers** and set up **Linux development environment** if your device administrator permits it.
2. Download the Linux **.deb** package from the [desktop releases](https://github.com/TUI-Gast/OpenUltron/releases).
3. Install it from the Linux Terminal with `sudo apt install ./Ultron_amd64.deb`, using the exact downloaded filename.
4. Launch Gast from the ChromeOS Launcher under Linux apps.

The automated Linux desktop release is **x86_64 / amd64**. ARM64 Chromebooks are not covered by this package.

## Notes

- The Linux desktop package uses the Linux system's native credential-storage integration. A desktop keyring/Secret Service provider should be available for secure saved credentials.
- The Chromebook route runs Gast inside the Linux container; it is not a native ChromeOS `.crx` or Play Store app.
- Installing the Linux package does not require changing ChromeOS developer mode.