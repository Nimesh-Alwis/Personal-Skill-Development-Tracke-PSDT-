# Upgrade to Toodle 3.4

1. Close the previous app, including any copy running in the Windows tray.
2. Install and open Toodle. It opens your existing SAJORA workspace in place. If no current workspace exists, it checks the older ASURA and Cyber Mission locations.
3. Verify your tasks, projects, time entries, and settings. When Toodle copies an older database, it keeps the original and creates a separate SQLite backup in `%LOCALAPPDATA%\SAJORA\backups`.

Toodle 3.4 adds schema 4 for visual canvas state and task dependencies. It saves a `before-roadmaps-v4-*.sqlite3` copy in the workspace backup folder before upgrading a schema 3 database. To return to an older Toodle version, use the pre-upgrade copy with that version in a separate workspace.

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
