# Install Toodle

## Requirements

Windows 10 or 11 on a 64-bit, x64-compatible system and Microsoft Edge WebView2 Runtime. Windows 10 builds must be 1809 or later and supported by the installed WebView2 version. Toodle bundles its application dependencies, fonts, project templates, and quotes.

## Install and launch

1. Download `Toodle-Setup.exe` and `SHA256SUMS.txt` from the same release. Compare the published checksum with `Get-FileHash .\Toodle-Setup.exe -Algorithm SHA256` in PowerShell.
2. Open `Toodle-Setup.exe`. Choose the install folder and whether to create a desktop shortcut. The default is `%LOCALAPPDATA%\Programs\Toodle`.
3. Launch Toodle at the end of the wizard or from Start. The **Toodle Classic** shortcut opens the advanced desktop interface using the same workspace. Close one interface before switching to the other.

If WebView2 is missing, Setup runs Microsoft's signed bootstrapper. On an offline PC, first install the architecture-appropriate **Evergreen Standalone Installer** from Microsoft, then run Toodle Setup again. After the runtime is installed, normal workspace use is offline. [Microsoft WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/)

## Upgrade an existing workspace

Close the previous app before opening Toodle for the first time. Toodle opens your existing SAJORA workspace under `%LOCALAPPDATA%\SAJORA\data`. If no current workspace exists, Toodle validates and copies a compatible database from the older ASURA or Cyber Mission locations. It keeps the older database and saves a pre-migration backup in `%LOCALAPPDATA%\SAJORA\backups`. Existing custom backup locations carry over.

If you used a custom data location, open the old app first and export a SQLite backup. Then use **Settings → Data & backups → Restore SQLite** in Toodle. Restoring a backup replaces the open workspace after confirmation, with a safety backup.

## Uninstall

Open **Settings → Apps → Installed apps → Toodle → Uninstall**. Windows removes the program, shortcuts, and Toodle startup entry. Your workspace and backups stay in the local application data folder so they are available if you reinstall.

## Portable build

Extract all of `Toodle-Portable-x64.zip`, then run `Toodle\Toodle.exe`. The portable bundle uses the same local workspace and requires an installed WebView2 Runtime.
