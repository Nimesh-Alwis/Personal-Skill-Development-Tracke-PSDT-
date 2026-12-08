# Roadmaps in Toodle

Open **Roadmaps** in the workspace sidebar, or open a project and choose **Roadmap**. A project can have several visual views. They use the same project, phase, and task records while each view keeps its own positions, styling, viewport, expansion, and preferences. A standalone roadmap has its own hierarchy. Use **Roadmap actions → Link to project** when you want to associate that hierarchy with a project.

## Plan on the canvas

- Select a node title to inspect it and toggle its branch. Use the arrow on the card to expand or collapse it. The checkbox, deadline, and timer controls work independently.
- Drag a card to move it, or drag its lower-right corner to resize it. Ctrl-click to select several nodes, or Shift-drag an empty area to select a region.
- Use the wheel to zoom, Space-drag or middle-drag to pan, and click or drag inside the minimap to move across the canvas. Canvas options include scroll behavior, snap, layout spacing, alignment, distribution, and expansion by hierarchy level.
- Use the layout selector to switch among vertical tree, horizontal tree, mind map, and flowchart. Smart auto-layout rewrites the current layout for visible nodes and keeps pinned coordinates. Positions in other layouts are saved independently.
- Search from the canvas toolbar to reveal a node and its ancestors. Use the outline for keyboard navigation. Focus shows a branch or filtered set temporarily. Use the breadcrumbs or **Exit focus** to return.
- Right-click a card to edit, add children, duplicate, copy, paste, move, lock, or delete. Delete on the keyboard hides the selected nodes in this canvas. Use the explicit delete action to remove a task or phase from the database after confirmation. Toodle writes a backup before the underlying deletion.
- Use Ctrl+Z and Ctrl+Shift+Z for roadmap history, Ctrl+C and Ctrl+V to copy and paste, Ctrl+D to duplicate, F2 to rename, and Ctrl+S to flush pending canvas changes. A shared edit can be reversed if its affected fields and hierarchy still match the recorded change.

Roadmap progress uses active actionable task records. A task with no child tasks counts once. For linked projects with actionable work, the desktop Projects view shows that calculated percentage. Existing projects without a roadmap continue to use their saved progress value. Recurring series appear as one task node with the series' status. Completion actions on a recurring node use the existing occurrence rules for the current day. Roadmap cards use the same deadlines and timer as the rest of Toodle.

An arrow between tasks can be a finish-to-start, start-to-start, finish-to-finish, or start-to-finish dependency. A warning dependency displays a blocked state. An enforced dependency checks the prerequisite when the relevant task action starts or finishes. Dependency arrows do not reschedule tasks. A connection involving a phase or project is informational. Project mute and archive state apply across linked views. Use the library filters to find muted and archived views.

## Import and templates

Use the import dialog to pick or drop a Markdown, plain text, JSON, CSV, or Excel file. You can also paste an outline. Select **Example** to save a sample in any supported format. With tables, choose the worksheet and map headers before generating the preview. One tab is imported per preview. Inspect or edit titles, hierarchy, dates, estimates, priorities, statuses, and dependencies before confirmation.

A merge matches phases and tasks by title within the same parent path and adds missing work. Existing matches keep their task metadata. Duplicate paths within an import are combined and appear as warnings in the preview. The entire write uses one SQLite transaction.

Built-in templates cover blank, learning, research, software development, and career roadmaps. Edit a template in preview, or use **Save as template** on any roadmap. Instantiating a template creates new task and phase identifiers. Private notes and links are optional in custom templates.

### Portable JSON v1

The JSON root has a `format` of `toodle-roadmap`, numeric `version` 1, a `nodes` array, a `dependencies` array, and optional `canvas`. The [JSON example](../templates/toodle-roadmap-example.json) is an importable file.

Each node contains a unique string `id`, `type` (`project`, `phase`, or `task`), `parent` (another node ID or null for the project root), and a nonempty `title`. Optional task fields include `description`, `start_date`, `due_date`, `due_time`, `scheduled_date`, `status`, `priority`, `estimate_minutes`, `notes`, `tags`, and the supported scheduling fields in a Toodle project document. Dates use YYYY-MM-DD. A dependency points to two task IDs via `source` and `target`, with `kind` chosen from `FS`, `SS`, `FF`, or `SF`. Optional `enforce` defaults to false.

Canvas data includes keyed `positions` per layout (`tree`, `horizontal`, `mind`, `flow`), `styles`, `viewport`, `preferences`, `collapsed`, `hidden`, and informational `relations`. Import allocates new database identifiers as needed and remaps the view. Use a full workspace JSON export or SQLite backup to carry complete timer sessions, history, and settings between installations.

## Export and recovery

Export the visible canvas, entire roadmap, selected branch, or selected nodes. PNG supports scale and background. SVG preserves vector shapes, labels, and lines. PDF has page size, orientation, margin, scaling, and pagination controls. Markdown saves the outline and completion checkboxes. JSON supports optional canvas settings. Review the export scope and opt in if private notes and links belong in the file.

Toodle migrates schema 3 to schema 4 in place. It writes a `before-roadmaps-v4-*.sqlite3` snapshot in the workspace backup folder before changing the database. Workspace backups include visual canvases, shared dependencies, and reusable templates. The desktop restore dialog accepts supported older workspace files.

## Verification

Run the Python and frontend checks from the repository root.

```powershell
python -m unittest discover -s tests -q
npm.cmd --prefix frontend test
npm.cmd --prefix frontend run build
```

For the WebView2 roadmap smoke test, build the frontend and run `python -m tests.roadmap_desktop_smoke` in a Windows desktop session with the application dependencies installed. The smoke test uses a temporary workspace.

The release build's headless benchmark averaged the following layout calculation times for expanded diagrams on its Windows build machine. The timings measure node placement and exclude rendering and file I/O.

| Nodes | Vertical tree | Horizontal tree | Mind map | Flowchart |
| ---: | ---: | ---: | ---: | ---: |
| 40 | 0.70 ms | 0.17 ms | 0.17 ms | 0.37 ms |
| 349 | 1.18 ms | 1.11 ms | 1.93 ms | 1.48 ms |
| 1,753 | 5.62 ms | 3.98 ms | 3.58 ms | 5.53 ms |

## Architecture

The workspace uses the bundled React runtime, HTML node controls, and SVG connections. The built-in layout service supports Toodle's fixed-depth work hierarchy and dependency ranks. It preserves the desktop runtime and avoids adding a graph or layout dependency. React Flow's viewport and custom-node APIs and ELK's layered layout were evaluated as compatible alternatives. [React Flow component reference](https://reactflow.dev/api-reference/react-flow) · [ELK Layered reference](https://eclipse.dev/elk/reference/algorithms/org-eclipse-elk-layered.html)
