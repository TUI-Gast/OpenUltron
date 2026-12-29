# Gast Desktop on Linux and Chromebooks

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

## Chromebooks (ChromeOS)

ChromeOS does not run Tauri desktop applications natively. On supported Chromebooks, Gast Desktop can run inside ChromeOS's Linux development environment (Crostini):

1. Open **Settings → About ChromeOS → Developers**.
2. Find **Linux development environment** and choose **Set up**. If this option is missing or disabled, the Chromebook may be managed by a school or organization; its administrator controls whether Linux can be enabled.
3. After Linux is ready, open the Linux Terminal.
4. Download the Linux **`.deb`** build from the [desktop releases](https://github.com/TUI-Gast/OpenUltron/releases) into the Linux files area. If the browser saved it to Downloads, use the Files app to copy it into **Linux files**.
5. In Terminal, install it (replace the filename with the exact downloaded name):

   ```bash
   sudo apt install ./Ultron_amd64.deb
   ```

6. Open **Gast** from the ChromeOS launcher, usually under the Linux apps folder.

### Device compatibility

- The current automated Linux desktop release is **x86_64 / amd64**.
- This covers most Intel- and AMD-based Linux laptops and Chromebooks.
- ARM64 Chromebooks are **not covered by the current Linux desktop build**. Do not try to install the amd64 package on an ARM Chromebook.
- Linux development environment availability depends on the Chromebook model, ChromeOS version, available storage, and device-management policy.
- If Linux cannot be enabled, use the OpenUltron web app in Chrome where available; that is separate from the native desktop application.

## Notes

- The Linux desktop package uses the Linux system's native credential-storage integration. A desktop keyring/Secret Service provider should be available for secure saved credentials.
- The Chromebook route runs Gast inside the Linux container; it is not a native ChromeOS `.crx` or Play Store app.
- Installing the Linux package does not require changing ChromeOS developer mode.