# Toodle 3.3.0

Toodle — Plan Better. Achieve More. is an offline-first Windows application for organizing tasks, managing projects, tracking deadlines, and recording productive time.

- Toodle uses the official purple ribbon icon. The existing Bento dashboard, focus timer, calendar, journal, import tools, and local quotes are available in the new build.
- First-time users start with an empty workspace and can import a project template.
- Toodle opens an existing SAJORA workspace in place. If no current workspace exists, it copies and validates a compatible ASURA or Cyber Mission database, keeps the original, and creates a migration backup.
- The per-user installer offers an optional desktop shortcut, Start Menu shortcuts, and a Windows uninstaller.
- The Classic Start Menu shortcut opens the same workspace with advanced tools including spreadsheet column mapping, recurring-series actions, and drag-and-drop project import.

This build is unsigned unless its release publisher supplies a verified Authenticode signature. Windows may show an unrecognized-publisher warning. Use the checksum provided with the release to verify the download. SHA-256 confirms file integrity and does not establish publisher identity.

Release testing on Windows 11 covered per-user setup, Start Menu launch, shortcut targets, an in-place upgrade from the previous installer, and uninstallation that preserved the workspace. The Python suite passed 33 tests with three optional Classic desktop tests skipped in the release build. The frontend tests and WebView2 smoke tests covered the main dashboard, tasks, project visibility, calendar, themes, reminders, imports, time tracking, and backup and restore. The test machine already had WebView2. A clean Windows machine and automatic runtime installation remain unverified.

See the [installation guide](INSTALLATION_GUIDE.md) for system requirements, migration, and uninstall details.
