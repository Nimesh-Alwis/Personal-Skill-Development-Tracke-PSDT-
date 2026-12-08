# Toodle — Plan Better. Achieve More.

Toodle 3.4.0 is an offline Windows desktop planner for projects, personal tasks, visual roadmaps, learning, deadlines, and time tracking. Its customizable dashboard brings together today's priorities, upcoming deadlines, work targets, a focus timer, and productivity charts.

![Toodle dashboard in a custom dark theme, showing work capacity, progress, weekly productivity, and the focus timer](docs/screenshots/dashboard.png)

[View the dashboard in light mode](docs/screenshots/dashboard-light.png)

## Install or upgrade

Toodle supports 64-bit Windows 10 and 11 and uses Microsoft Edge WebView2. The packaged app includes its frontend, Python runtime, fonts, quotes, and project templates.

1. Run `Toodle-Setup.exe`. Choose an install location and, optionally, a desktop shortcut.
2. Open **Toodle** from the Start menu. **Toodle Classic** opens the same workspace with advanced import and recurring-task tools.
3. For the portable build, extract the entire `Toodle-Portable-x64.zip` archive and run `Toodle\Toodle.exe`.

The installer is unsigned, so Windows may show a publisher warning. Verify the installer against `SHA256SUMS.txt` from the same release. When building locally, find the installer, ZIP, and checksum in `release\Toodle`.

Close the previous app before upgrading. Toodle opens an existing SAJORA workspace in place. If it finds only a compatible ASURA or Cyber Mission workspace, it copies the database, keeps the original, and creates a backup. New users start with an empty workspace. [Installation guide](INSTALLATION_GUIDE.md) · [Upgrade notes](UPGRADE.md) · [Release notes](RELEASE_NOTES.md)

## Run from source

Use 64-bit Python 3.12, Node.js 22.12 or newer, and Microsoft Edge WebView2. Enable Tcl/Tk in the Python installer to use the classic interface. Run these commands from the project folder in PowerShell.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run build
.\.venv\Scripts\python.exe desktop_main.py
```

Dependency installation needs internet access or local caches. Toodle runs offline after installation. The packaged build runs without Python or Node.js installed separately.

To check the new roadmap features from VS Code, open **Terminal → New Terminal** in the repository folder and run the commands above. The last command opens Toodle in its own desktop window; choose **Roadmaps** in the sidebar. After editing React files, run `npm.cmd --prefix frontend run build` again and restart the app to see the changes. The Vite browser preview alone does not provide the Python desktop API used by Roadmaps.

## Use the React dashboard

Choose **Customize** to reorder cards by dragging or using the up and down buttons. Clear a checkbox to hide its card. Toodle saves the layout in your local workspace. Click a dashboard count to open the corresponding view. Select a task or project to show its actions, and find completed Today tasks in **Done** below the open tasks.

Use **Ctrl+K** to search or run a command, **Ctrl+N** to add a task, and **Refresh** to reload the dashboard. In **Settings**, you can set a workspace name, switch themes, customize colors, and reduce motion. The dashboard rotates through 1,000 bundled quotes with pause and next controls.

### Screenshots

| Projects | Focus Mode |
| --- | --- |
| [![Project cards and the selected project's actions](docs/screenshots/projects.png)](docs/screenshots/projects.png) | [![Focus Mode with a 25-minute timer and break controls](docs/screenshots/focus-mode.png)](docs/screenshots/focus-mode.png) |

[![Settings in light mode, showing appearance, workspace preferences, reminders, and backups](docs/screenshots/settings.png)](docs/screenshots/settings.png)

## Visual roadmaps (new in 3.4.0)

Open **Roadmaps** from the sidebar, or open a project and choose **Roadmap**. Create a standalone plan or several views of one project. Linked views share the same phases, tasks, deadlines, progress, and timer records; each view saves its own layout and canvas settings.

- Switch between vertical tree, horizontal tree, mind map, and flowchart layouts. Drag and resize cards, zoom and pan, navigate with the minimap, and use the outline, search, and focus controls to find work.
- Edit tasks and phases from the canvas. Add task dependencies as warnings or enforce them when starting or completing work.
- Import an outline from pasted text, Markdown, plain text, CSV, Excel, or JSON. Review and edit the preview before saving, or start with a built-in template.
- Export a selection, branch, visible canvas, or full roadmap as PNG, SVG, PDF, Markdown, or portable JSON.

To try it, open **Roadmaps**, create a roadmap, add a few tasks, and switch layouts. For a sample import, use [toodle-roadmap-example.json](templates/toodle-roadmap-example.json). The [roadmap guide](docs/roadmaps.md) explains editing, project links, imports, exports, and recovery in detail.

## Use the classic interface

Run `.\.venv\Scripts\python.exe desktop_main.py --classic` or launch the packaged `Toodle.exe --classic`. The classic interface supports the advanced workflows below.

- **Quick Add** opens with Ctrl+N. Enter a title and press Enter to save. Expand **More options** for a project, deadline, duration, priority, category or repeat schedule.
- **Projects** provides project cards, project metadata, checklists, linked tasks, and phase management. Mute a card to hide its tasks, work blocks, and reminders from the active workspace. The **Muted** filter brings the cards back for management. Historical analytics retain their records.
- **Add project** opens the creation wizard. Choose a manual outline, paste formatted text, duplicate an existing project, apply a template, or import Excel, CSV, Markdown or JSON. Review the hierarchy and validation messages before saving. Spreadsheet imports support header mapping, worksheet selection and a configurable CSV delimiter. Windows file selection supports a drop target when TkDND is available.
- **Calendar** shows month, week, month agenda, and daily agenda. A date cell labels deadlines with **D**, scheduled work with **W**, and planned focus blocks with **＋**. Drag a task row to a date cell and review the date change in the editor. Select the drag mode to distinguish scheduled work from a deadline change.
- **Focus Mode** runs a stopwatch or a 25-, 50-, 90-minute or custom session. Pause the timer for interruptions or use a separate break session. If the session was interrupted when the app exited, the next launch offers to retain or resume the saved portion.
- **Time Tracker** records productive minutes and breaks. **Work capacity** supports different weekday targets, date overrides and zero-minute rest days. **Daily Review** shows an overview, reflection, and planning controls for tomorrow.
- **Habits** gives you a seven-day completion grid for repeat occurrences. **Learning Journal** supports search, dates, project and task links, and Markdown export.
- **Analytics** includes active task counts and historical reports. The original V1 and V2 task, calendar, study and roadmap views continue through the updated navigation.
- **Ctrl+K** opens commands and workspace search. **Include muted results** enables an explicit search of muted project content. Use Ctrl+F for page search and Ctrl+1–4 for Dashboard, Today, Calendar and Projects. Ctrl+Z and Ctrl+Y operate on supported edits when focus is outside a text field.

## Project import templates

- [Excel](templates/toodle-project-template.xlsx)
- [Markdown](templates/toodle-project-template.md)
- [CSV](templates/toodle-project-template.csv)
- [JSON](templates/toodle-project-template.json)

Use JSON for a full project transfer with nested tasks, repeat rules, completions and associated time entries. Spreadsheet exports represent deeper task levels with path text. A workspace backup captures the entire database. Project templates reset progress and time history and can shift planned dates relative to a new anchor.

## Data, backups, and exports

Toodle keeps the database in the established `%LOCALAPPDATA%\SAJORA\data` folder. Settings offers local backups, restore previews, and import and export. Restoring workspace JSON replaces the current workspace after confirmation and a safety backup. Uninstalling Toodle preserves the workspace and backups.

Windows notification settings include quiet hours and optional tray operation. For reminders while the window is hidden, enable the tray and background reminders. The tray menu offers Quick Add, Focus Mode, the current timer, urgent tasks and a notification toggle. Full exit ends the local reminder process. Windows sign-in startup is an opt-in setting.

## Build the Windows executable

Install 64-bit Python 3.12, Node.js 22.12 or newer, and Inno Setup 6.7 or newer. From the project folder:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\build.bat -Python .\.venv\Scripts\python.exe
```

The build runs the Python and frontend tests, packages `dist\Toodle\Toodle.exe`, and creates the installer, portable ZIP, and checksum under `release\Toodle`. Keep the standalone folder together if testing without the installer. Pass `-WebView2Installer` to use an official standalone WebView2 installer for an offline-capable setup. To sign a release, pass `-SignTool` and `-CertificateThumbprint`.

## Test and maintain

Run the tests in the activated virtual environment.

```powershell
python -m unittest discover -s tests -v
npm.cmd --prefix frontend test

$env:CYBER_MISSION_TEST_UI = "1"
try {
    python -m unittest discover -s tests -p test_ui.py -v
} finally {
    Remove-Item Env:CYBER_MISSION_TEST_UI
}
```

The optional desktop suite opens the Classic interface and exercises navigation, task forms, search, filtering, resizing, and themes. It uses temporary databases.

- `cyber_mission/schema.py` defines the starting schema and `migrations.py` upgrades it. `store.py` validates edits, manages transactions, and recalculates parent status. `roadmap.json` contains the classic learning plan.
- `planning.py` handles timezone-aware countdowns and repeat rules. `agenda.py` expands the repeat series and supplies task lists to Calendar, the dashboard, and analytics. `progress.py` calculates leaf-only totals.
- `app.py` and the page modules build the interface with CustomTkinter. The roadmap uses a Tk tree for its expandable rows. `timer.py` uses a monotonic clock for elapsed time and saves duration independently of task completion.
- `transfer.py` handles SQLite snapshots and portable exports. Roadmap imports validate and save the tree in one transaction. An invalid entry rolls back the import.

## Implementation notes

- `visibility.py` and the SQLite project ownership views define which tasks appear in the active workspace. Muting changes project state and reminder eligibility while preserving deadlines and completed work.
- `project_io.py` validates inputs and saves imports in a transaction. Undo checks that the imported rows have stayed unchanged before removing them.
- `work.py` applies date overrides before weekday targets. `timer.py` uses a single session checkpoint and records work and breaks independently.

The interface is in English. Kanban uses status selectors to move cards. Toodle reads its native project JSON, legacy roadmap JSON, and workspace JSON through their matching import actions. For a repeat, edit one occurrence, split the series at a future occurrence, or edit the entire series. See [CHANGELOG.md](CHANGELOG.md) for release changes.
