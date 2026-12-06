# ASURA — Personal Command Center

ASURA is an offline Windows desktop planner for projects, personal tasks, learning, deadlines and time tracking. The React dashboard and the classic interface share the existing ASURA workspace and Cyber Mission roadmap.

## Install or upgrade

Extract the Windows build and open ASURA.exe from its bundled folder. If Cyber Mission is already installed, close the older app first. ASURA snapshots the existing SQLite database before migrating it. See [UPGRADE.md](UPGRADE.md) for backup locations, recovery instructions and an isolated manual test.

## Run from source

Use 64-bit Python 3.12, Node.js 22.12 or newer, and Microsoft Edge WebView2. Enable Tcl/Tk in the Python installer to use the classic interface. Run these commands from the project folder in PowerShell.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run build
.\.venv\Scripts\python.exe desktop_main.py
```

Dependency installation needs internet access or local caches. ASURA runs offline after installation. The packaged build runs without Python or Node.js installed separately.

## Use the React dashboard

Choose **Customize** to reorder cards by dragging or using the up and down buttons. Clear a checkbox to hide its card. ASURA saves the layout in your local workspace. Click a dashboard count to open the corresponding view. Select a task or project to show its actions, and find completed Today tasks in **Done** below the open tasks.

Use **Ctrl+K** to search or run a command. Use **Ctrl+N** to add a task. Settings includes light and dark themes, custom colors, and reduced motion.

## Use the classic interface

Run `.\.venv\Scripts\python.exe desktop_main.py --classic` or launch the packaged `ASURA.exe --classic`. The classic interface supports the advanced workflows below.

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

- [Excel](templates/asura-project-template.xlsx)
- [Markdown](templates/asura-project-template.md)
- [CSV](templates/asura-project-template.csv)
- [JSON](templates/asura-project-template.json)

Use JSON for a full project transfer with nested tasks, repeat rules, completions and associated time entries. Spreadsheet exports represent deeper task levels with path text. A workspace backup captures the entire database. Project templates reset progress and time history and can shift planned dates relative to a new anchor.

## Data, backups, and exports

The writable database stays in the existing Cyber Mission AppData folder. Settings offers manual and optional daily local backups, restore preview, import and export. Daily backup retention applies to automatically generated files. Drop-in workspace JSON restore replaces the current workspace after confirmation and a safety backup. The default agenda export covers the next 60 days and respects active visibility.

Windows notification settings include quiet hours and optional tray operation. For reminders while the window is hidden, enable the tray and background reminders. The tray menu offers Quick Add, Focus Mode, the current timer, urgent tasks and a notification toggle. Full exit ends the local reminder process. Windows sign-in startup is an opt-in setting.

## Build the Windows executable

Activate the virtual environment and run the build script from the project folder.

```powershell
.\.venv\Scripts\Activate.ps1
.\build-react.bat
```

If PowerShell blocks activation, run `.venv\Scripts\activate.bat` and `build-react.bat` from Command Prompt. Launch `dist\React\ASURA\ASURA.exe`. Keep the entire `ASURA` directory together when copying or sharing the build. Use `build.bat` to package the classic version separately.

## Test and maintain

Run the tests in the activated virtual environment.

```powershell
python -m unittest discover -s tests -v
$env:CYBER_MISSION_TEST_UI = "1"
python -m unittest discover -s tests -v
Remove-Item Env:CYBER_MISSION_TEST_UI
```

The second run opens the Windows app and exercises navigation, task forms, search, filtering, resizing and theme changes. The tests use temporary databases.

- `cyber_mission/schema.py` defines the starting schema and `migrations.py` upgrades it. `store.py` validates edits, manages transactions, and recalculates parent status. `roadmap.json` contains the first-launch seed.
- `planning.py` handles timezone-aware countdowns and repeat rules. `agenda.py` expands the repeat series and supplies task lists to Calendar, the dashboard, and analytics. `progress.py` calculates leaf-only totals.
- `app.py` and the page modules build the interface with CustomTkinter. The roadmap uses a Tk tree for its expandable rows. `timer.py` uses a monotonic clock for elapsed time and saves duration independently of task completion.
- `transfer.py` handles SQLite snapshots and portable exports. Roadmap imports validate and save the tree in one transaction. An invalid entry rolls back the import.

## Implementation notes

- \`visibility.py\` and the SQLite project ownership views define which tasks appear in the active workspace. Muting changes project state and reminder eligibility while preserving deadlines and completed work.
- \`project_io.py\` validates inputs and saves imports in a transaction. Undo checks that the imported rows have stayed unchanged before removing them.
- \`work.py\` applies date overrides before weekday targets. \`timer.py\` uses a single session checkpoint and records work and breaks independently.

The interface is in English. Kanban uses status selectors to move cards. ASURA reads its native project JSON, legacy roadmap JSON, and workspace JSON through their matching import actions. For a repeat, edit one occurrence, split the series at a future occurrence, or edit the entire series. See [CHANGELOG.md](CHANGELOG.md) for release changes.
