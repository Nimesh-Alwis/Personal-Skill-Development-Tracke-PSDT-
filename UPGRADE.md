# Upgrade to ASURA 3.0

1. Close Cyber Mission, including any copy still running in the Windows tray.
2. Keep the ASURA executable and its bundled files in the same folder.
3. Open ASURA. It uses the existing database at `%LOCALAPPDATA%\Cyber Mission\cyber_mission.sqlite3`.
4. After the first launch, open **Projects** and **Roadmaps** to inspect the existing records.

ASURA makes a timestamped SQLite snapshot before changing an existing schema. Backups are placed in the `backups` directory next to the database. A V1 database first receives the V2 migration. V2 then receives the ASURA migration. ASURA adds a project entry for the original roadmap so you can mute it from Projects. Its underlying tasks, phase IDs, dates and completion records are preserved.

Under **Settings → Data and backups**, select **Restore backup** to review the schema version and record counts in an earlier snapshot. ASURA captures your current database before restoring and can upgrade compatible Cyber Mission snapshots. If returning to Cyber Mission itself, use a pre-upgrade snapshot with that app and keep the ASURA copy separately.

## Test with a fresh workspace

From the repository folder in PowerShell, run the following. The temporary path is retained so you can check persistence between test runs.

```powershell
$env:CYBER_MISSION_DATA_DIR = Join-Path $env:TEMP "ASURA-V3-ManualTest"
Start-Process -FilePath ".\dist\V3\ASURA\ASURA.exe" -Wait
Remove-Item Env:CYBER_MISSION_DATA_DIR
```

Create a test project and add a task due tomorrow. Check that it appears in Upcoming and Calendar. Mute the project from its card, then check both views again. Use **Projects → Muted** to unmute it and verify that its original deadline reappears.
