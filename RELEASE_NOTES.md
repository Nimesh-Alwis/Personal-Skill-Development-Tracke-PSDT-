# Toodle 3.4.0

Toodle adds a visual Roadmap Workspace for organizing projects and tasks on a tree, mind map, or flowchart.

- Create standalone roadmaps, open a visual view of an existing project, or start with a built-in or saved template.
- Edit, arrange, and focus nodes on the canvas. Use the outline, search, zoom, and minimap to navigate a larger roadmap.
- Work with shared project and task records. Complete tasks, update deadlines, track time, and manage prerequisite dependencies from a roadmap.
- Preview and edit Markdown, text, JSON, CSV, and Excel imports. Download a sample file from the import dialog.
- Export a roadmap or selection as PNG, SVG, PDF, Markdown, or JSON. Private notes and links are opt-in for document exports.
- Toodle upgrades its SQLite workspace to schema 4 and backs up the previous schema. The Windows installation identity, publisher metadata, and Toodle icon are retained.

The installer and application are unsigned. Check `SHA256SUMS.txt` against the installer before distributing or installing a downloaded copy. Core roadmap features run offline once WebView2 is present. The bundled Microsoft bootstrapper needs a connection if it has to install WebView2.

Verification covered 44 Python tests, including three Classic desktop regression tests, four frontend tests, and a Windows WebView2 smoke test. The smoke test exercised task synchronization, dragging, resizing, layout switching, minimap navigation, focus, undo and redo, both built-in themes, import cancellation, and all five export formats.

The packaged executable started with development tools off PATH and preserved the tasks in an isolated schema 3 workspace while migrating it to schema 4. The installer and portable archive were built and the installer checksum was verified. Installer upgrade and uninstall testing stopped after detecting an existing installation on the test account. A clean machine without WebView2 remains untested.

See the [installation guide](INSTALLATION_GUIDE.md) and the [roadmap guide](docs/roadmaps.md).
