# Upgrade to Toodle 3.3

1. Close the previous app, including any copy running in the Windows tray.
2. Install and open Toodle. It opens your existing SAJORA workspace in place. If no current workspace exists, it checks the older ASURA and Cyber Mission locations.
3. Verify your tasks, projects, time entries, and settings. When Toodle copies an older database, it keeps the original and creates a separate SQLite backup in `%LOCALAPPDATA%\SAJORA\backups`.

An existing Toodle database takes precedence on the next launch. For a workspace stored in a custom location, use an exported backup and preview it under **Settings → Data & backups → Restore SQLite**.

If you enabled the previous application's Windows sign-in startup, use its settings to turn off that entry before enabling Toodle's sign-in startup.

Use a temporary folder to test a fresh workspace from the standalone bundle.

```powershell
$env:TOODLE_DATA_DIR = Join-Path $env:TEMP ("toodle-test-" + [guid]::NewGuid())
try {
    Start-Process -FilePath ".\dist\Toodle\Toodle.exe" -Wait
} finally {
    Remove-Item Env:TOODLE_DATA_DIR
}
```
