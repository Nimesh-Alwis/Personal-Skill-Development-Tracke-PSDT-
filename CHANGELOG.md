# Changelog

## 3.4.0 — Visual roadmaps

- Added a desktop roadmap canvas with vertical and horizontal trees, a mind map, a flowchart, a minimap, and keyboard-accessible properties and outline.
- Linked roadmap views to shared project, phase, task, deadline, and timer records. Added shared dependencies with optional enforcement.
- Added offline import previews, reusable templates, scoped image and document exports, and separate SQLite canvas storage with v3 migration backups.

## 3.3.0 — Toodle

- Rebranded the dashboard, Windows application, and installer with the official purple ribbon icon.
- Kept the existing workspace location and SQLite format so upgrades carry over projects, tasks, and preferences.
- Added an updated installer and a portable Windows bundle.

## 3.2.0 — SAJORA

- Rebranded the desktop application as SAJORA — Write Your Next Chapter.
- Added a per-user installer, original multi-size icon, local fonts, Windows metadata, and verified checksum generation.
- New installations start with an empty workspace. Compatible legacy databases are validated, backed up, and copied in place to the new local workspace.
- Added the Windows integration settings and About dialog to the React interface.

## 3.0.0

- Introduced the ASURA desktop interface with an orange-accent dark palette, light palette, custom colors, and a collapsible sidebar.
- Added shared project mute and archive visibility across active task, calendar, search, planning and notification surfaces.
- Added project cards, custom metadata, project hierarchy management, full-project JSON and reusable templates.
- Added Excel, Markdown, CSV, JSON and pasted-outline project imports with editable validation previews and guarded undo.
- Added separate work and break records, manual entries, persisted timer recovery, weekday work targets and date exceptions.
- Added Focus Mode, Time Tracker, Habits, Daily Review, command search, keyboard shortcuts and task undo.
- Added backup previews, optional automatic backup retention, and a compatible ASURA schema upgrade.

## 2.0.0

- Added independent tasks, customizable categories, multiple roadmaps, project task trees, quick entry, and global search.
- Added monthly, weekly, and agenda views, reusable date pickers, independent work dates and deadlines, and planned study sessions.
- Added automatic date and time countdowns with configurable thresholds and colors. Today, Upcoming, and Overdue show live counts.
- Added configurable dashboard sections, task filters, Kanban, a deadline timeline, daily workload planning, and task history and archiving.
- Extended recurring tasks to support weekdays, selected weekdays, weekly and monthly schedules, and custom day intervals. Individual occurrence changes retain the original occurrence ID and completion.
- Added persisted reminders with snooze, dismissal, and a notification center, plus optional Windows tray and sign-in startup.
- Extended analytics by category, project and roadmap, including on-time completion and recurring consistency.
- Added a V1-to-V2 SQLite migration with a pre-upgrade snapshot. Existing V1 snapshots open through the restore workflow. Workspace JSON now transfers tasks, settings, and history together.
- Retained the original cybersecurity roadmap, editable projects, journal, study timer, appearance settings, and existing export formats.
