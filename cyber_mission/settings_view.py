"""Preferences and database tools."""

import json
from pathlib import Path
from tkinter import BooleanVar, filedialog, messagebox

import customtkinter as ctk

from . import transfer
from .store import PRIORITIES, duration
from .work_views import capacity_dialog
from .agenda_exports import export_agenda
from .project_wizard import open_wizard
from .task_view import named_choices, selected_choice
from .planning import COLORS, clock, deadline_rules
from .organization import categories_dialog
from .widgets import ACCENT, MUTED, PRIMARY, TEXT, PALETTE, DEFAULT_PALETTE, apply_palette, Form, button, card, entry, label, option


class Settings:
    def __init__(self, app, parent):
        self.app = app
        self.store = app.store
        scroll = app.scroll_page(parent)
        scroll.columnconfigure(0, weight=1)
        settings = self.store.settings()
        prefs = card(scroll)
        prefs.grid(row=0, column=0, sticky="ew", padx=4, pady=(5, 10))
        prefs.columnconfigure(1, weight=1)
        label(app, prefs, "Preferences", kind="heading").grid(
            row=0, column=0, columnspan=3, sticky="w", padx=16, pady=(13, 6),
        )
        self.inputs = {}
        for index, (key, caption, choices) in enumerate((
            ("display_name", "Display name", None),
            ("roadmap_start", "Roadmap start (YYYY-MM-DD)", None),
            ("roadmap_deadline", "Roadmap deadline (YYYY-MM-DD)", None),
            ("daily_target", "Default work target (minutes)", None),
            ("theme", "Theme", ("Dark", "Light")),
            ("font_size", "Font size (11–22)", None),
            ("default_priority", "Default priority", PRIORITIES),
            ("backup_location", "Backup folder", None),
        ), 1):
            label(app, prefs, caption, tone=MUTED).grid(row=index, column=0, sticky="w", padx=16, pady=4)
            value = settings[key]
            widget = option(app, prefs, choices, value) if choices else entry(app, prefs, value)
            widget.grid(row=index, column=1, sticky="ew", padx=(0, 9), pady=4)
            self.inputs[key] = widget
            if key == "backup_location":
                button(app, prefs, "Browse", self.choose_folder).grid(row=index, column=2, padx=(0, 12))
        self.notifications = BooleanVar(value=settings["notifications"] == "1")
        self.shift = BooleanVar(value=False)
        for index, (caption, var) in enumerate((
            ("Show focus session and break reminders", self.notifications),
            ("Shift dates in the original roadmap with its start", self.shift),
        ), 9):
            ctk.CTkCheckBox(prefs, text=caption, variable=var, font=app.fonts["body"],
                            text_color=TEXT, fg_color=PRIMARY, hover_color=ACCENT).grid(
                                row=index, column=0, columnspan=3, sticky="w", padx=16, pady=6,
                            )
        button(app, prefs, "Save preferences", self.save, primary=True, width=126).grid(
            row=11, column=0, columnspan=3, sticky="w", padx=16, pady=(5, 13),
        )

        tools = card(scroll)
        tools.grid(row=1, column=0, sticky="ew", padx=4, pady=(0, 10))
        tools.columnconfigure((0, 1, 2), weight=1)
        label(app, tools, "Data and backups", kind="heading").grid(
            row=0, column=0, columnspan=3, sticky="w", padx=16, pady=(13, 6),
        )
        actions = (
            ("Create backup", self.backup), ("Restore backup", self.restore), ("Reset roadmap and data", self.reset),
            ("Export tasks CSV", lambda: app.save_file("Export tasks", "tasks.csv", ".csv",
                                                       lambda p: transfer.export_tasks(self.store, p))),
            ("Export roadmap JSON", lambda: app.save_file("Export roadmap", "roadmap.json", ".json",
                                                          lambda p: transfer.export_roadmap(self.store, p))),
            ("Import roadmap JSON", self.import_roadmap),
            ("Export progress Markdown", lambda: app.save_file("Export progress", "progress.md", ".md",
                                                               lambda p: transfer.export_progress(self.store, p))),
            ("Export journal Markdown", lambda: app.save_file("Export journal", "learning-journal.md", ".md",
                                                              lambda p: transfer.export_journal(self.store, p))),
            ("Export workspace JSON", lambda: app.save_file("Export workspace", "cyber-mission.json", ".json",
                                                            lambda p: transfer.export_workspace(self.store, p))),
            ("Import workspace JSON", self.import_workspace),
            ("Manage categories", lambda: categories_dialog(app)),
            ("Deadline and Windows settings", self.advanced_settings),
            ("Appearance and startup", self.appearance),
            ("Work capacity", lambda: capacity_dialog(app)),
            ("Backup schedule and history", self.backup_settings),
            ("Export calendar agenda", lambda: app.save_file("Export agenda", "toodle-agenda.csv", ".csv",
                                                              lambda p: export_agenda(self.store, p))),
            ("Export all projects JSON", self.export_all),
            ("Import project or template", lambda: open_wizard(app)),
        )
        for index, (caption, command) in enumerate(actions):
            button(app, tools, caption, command).grid(
                row=1 + index // 3, column=index % 3, sticky="ew", padx=8, pady=5,
            )
        path = label(app, tools, f"Database: {self.store.path}", kind="small", tone=MUTED,
                     justify="left", anchor="w", wraplength=530)
        path.grid(row=1 + (len(actions) + 2) // 3, column=0, columnspan=3, sticky="ew", padx=16, pady=(5, 12))
        path.bind("<Configure>", lambda event: path.configure(wraplength=max(160, event.width)))

    def choose_folder(self):
        value = filedialog.askdirectory(parent=self.app, title="Choose backup folder")
        if value:
            box = self.inputs["backup_location"]
            box.delete(0, "end")
            box.insert(0, value)

    def save(self):
        def update():
            values = {key: widget.get() for key, widget in self.inputs.items()}
            values["notifications"] = self.notifications.get()
            self.store.save_settings(values, shift=self.shift.get())
            self.app.reload_appearance()

        self.app.action(update, success="Preferences saved.", refresh=False)

    def backup(self):
        def save():
            self.app.timer.checkpoint()
            path = transfer.automatic_backup(self.store)
            messagebox.showinfo("Backup saved", str(path), parent=self.app)

        self.app.action(save, refresh=False)

    def restore(self):
        path = filedialog.askopenfilename(parent=self.app, title="Choose backup database",
                                          filetypes=[("SQLite database", "*.sqlite3"), ("All files", "*.*")])
        if path:
            def confirm():
                summary = transfer.backup_summary(self.store, path)
                if messagebox.askyesno("Restore preview", summary + "\n\nReplace current data? Toodle will back it up first.",
                                      parent=self.app):
                    self.replace_data(lambda: transfer.restore(self.store, path), "Database restored")
            self.app.action(confirm, refresh=False)

    def reset(self):
        if messagebox.askyesno(
            "Reset Toodle", "Delete saved progress, projects, journal entries, and settings, and load the original roadmap? A backup will be saved first.",
            parent=self.app,
        ):
            self.replace_data(lambda: transfer.reset(self.store), "Database reset")

    def replace_data(self, command, title):
        def replace():
            self.app.timer.stop()
            path = command()
            self.app.timer_task = None
            self.app.reload_appearance()
            self.app.update_timer_bar()
            messagebox.showinfo(title, f"Previous data backed up to:\n{path}", parent=self.app)

        self.app.action(replace, refresh=False)

    def import_roadmap(self):
        path = filedialog.askopenfilename(parent=self.app, title="Import roadmap JSON",
                                          filetypes=[("Roadmap JSON", "*.json")])
        if path:
            self.app.action(lambda: transfer.import_roadmap(self.store, Path(path)), refresh=False,
                            success="Imported phases were added to your roadmap.")

    def import_workspace(self):
        path = filedialog.askopenfilename(parent=self.app, title="Choose workspace export",
                                          filetypes=[("Workspace JSON", "*.json")])
        if path and messagebox.askyesno(
            "Import workspace", "Replace the current workspace with this export? A backup will be created first.",
            parent=self.app,
        ):
            self.replace_data(lambda: transfer.import_workspace(self.store, path), "Workspace imported")

    def advanced_settings(self):
        old = self.store.settings()
        bounds, colors = deadline_rules(old["deadline_rules"])
        from .tray import startup

        def submit(values):
            try:
                thresholds = [int(part.strip()) for part in values.pop("thresholds").split(",")]
            except ValueError:
                raise ValueError("Enter four thresholds separated by commas.") from None
            values["deadline_rules"] = json.dumps(dict(
                thresholds=thresholds, colors={key: values.pop(key) for key in COLORS}
            ))
            for key in ("desktop_reminders", "tray", "start_with_windows", "background_reminders"):
                values[key] = str(int(values[key]))
            quiet = {key: clock(values[key]) for key in ("quiet_start","quiet_end")}
            switches = {key: str(int(values[key])) for key in ("minimize_to_tray","track_in_tray")}
            self.store.save_settings(old | values | {"notifications": old["notifications"] == "1"})
            with self.store.conn:
                self.store._set_settings(quiet | switches)
            if old["start_with_windows"] != values["start_with_windows"]:
                try:
                    startup(values["start_with_windows"] == "1")
                except OSError:
                    with self.store.conn:
                        self.store._set_settings({"start_with_windows": old["start_with_windows"]})
                    raise
            self.app.reload_appearance()
            self.app.notice("Preferences saved.")

        form = Form(self.app, "Deadlines and Windows preferences", submit)
        form.add("timezone", "Preferred timezone (IANA name)", old["timezone"])
        form.add("thresholds", "Urgency thresholds in days (far, later, week, near)",
                 ", ".join(map(str, bounds)))
        descriptions = {"far": "Far away", "later": "Coming up", "week": "One week",
                        "near": "Near", "urgent": "Urgent", "today": "Due today",
                        "overdue": "Overdue", "completed": "Completed", "none": "No deadline"}
        for key, caption in descriptions.items():
            form.add(key, f"{caption} color (#RRGGBB)", colors[key])
        for key, caption in (
            ("desktop_reminders", "Show local deadline reminders"),
            ("tray", "Keep running in the Windows tray when the window closes"),
            ("start_with_windows", "Start with Windows"),
            ("background_reminders", "Show reminders while running in the tray"),
        ):
            form.add(key, caption, old[key] == "1", check=True)

        form.add("quiet_start", "Quiet hours start (HH:MM)", old["quiet_start"])
        form.add("quiet_end", "Quiet hours end (HH:MM)", old["quiet_end"])
        form.add("minimize_to_tray", "Send minimized windows to the tray", old["minimize_to_tray"]=="1", check=True)
        form.add("track_in_tray", "Keep time tracking while in the tray", old["track_in_tray"]=="1", check=True)

    def appearance(self):
        from .app import PAGES

        settings = self.store.settings()
        mode = settings["theme"]
        data = json.loads(settings["custom_palette"] or "{}")
        options = named_choices(self.store,"categories","No default category")
        preferred_id = settings["default_category"]
        preferred_id = int(preferred_id) if preferred_id and preferred_id.isdecimal() else None

        def submit(values):
            custom = data | {mode: {key: values.pop(key) for key in PALETTE}}
            encoded = json.dumps(custom)
            values["default_category"] = options[values["default_category"]] or ""
            apply_palette(encoded)
            with self.store.conn:
                self.store._set_settings(values | {"custom_palette": encoded,
                                                    "animations": str(int(values["animations"]))})
            self.app.reload_appearance()

        form = Form(self.app, f"Appearance and startup · {mode}", submit)
        form.add("startup_page", "Startup page", settings["startup_page"], choices=tuple(name for name,_ in PAGES))
        form.add("density", "Interface density", settings["density"], choices=("Comfortable","Compact"))
        form.add("date_format", "Date display", settings["date_format"], choices=("ISO","Long","Day/month/year"))
        form.add("animations", "Enable sidebar motion", settings["animations"]=="1", check=True)
        form.add("default_category","Default task category",selected_choice(options,preferred_id), choices=options)
        index = int(mode == "Dark")
        for key in PALETTE:
            form.add(key, f"{key.capitalize()} (#RRGGBB)", data.get(mode,{}).get(key, DEFAULT_PALETTE[key][index]))
        def reset():
            with self.store.conn:
                self.store._set_settings({"custom_palette": ""})
            form.destroy()
            self.app.reload_appearance()
        def import_theme():
            file = filedialog.askopenfilename(parent=form, filetypes=[("Theme JSON","*.json")])
            if file:
                def run():
                    encoded = Path(file).read_text(encoding="utf-8")
                    apply_palette(encoded)
                    with self.store.conn:
                        self.store._set_settings({"custom_palette":encoded})
                    form.destroy()
                    self.app.reload_appearance()
                self.app.action(run, refresh=False)
        button(self.app, form.body, "Restore default colors", reset, width=140).pack(anchor="w", pady=4)
        button(self.app, form.body, "Import theme JSON", import_theme, width=125).pack(anchor="w", pady=4)
        button(self.app, form.body, "Export saved theme", lambda: self.app.save_file(
            "Export theme", "toodle-theme.json", ".json",
            lambda p: Path(p).write_text(settings["custom_palette"] or "{}", encoding="utf-8")
        ), width=125).pack(anchor="w", pady=4)

    def backup_settings(self):
        settings = self.store.settings()
        def submit(values):
            keep = duration(values["backup_retention"], "Automatic backups to keep", 1, 365)
            with self.store.conn:
                self.store._set_settings({"automatic_backups": str(int(values["automatic_backups"])),
                                          "backup_retention": keep})
            self.app.after(100, self.app.check_backup)
        form = Form(self.app, "Backup schedule and history", submit)
        form.add("automatic_backups", "Create one backup per day when Toodle runs",
                 settings["automatic_backups"]=="1", check=True)
        form.add("backup_retention", "Automatic backups to keep", settings["backup_retention"])
        folder = Path(settings["backup_location"]).expanduser()
        for file in sorted(folder.glob("*.sqlite3"), key=lambda p: p.stat().st_mtime, reverse=True)[:20]:
            label(self.app, form.body, file.name, kind="small", tone=MUTED).pack(anchor="w", pady=2)

    def export_all(self):
        from .project_io import project_document
        def write(path):
            documents = [project_document(self.store,row["id"]) for row in self.store.rows("SELECT id FROM projects ORDER BY position,id")]
            Path(path).write_text(json.dumps({"format":"asura-project-library","version":1,"projects":documents},
                                             ensure_ascii=False,indent=2),encoding="utf-8")
        self.app.save_file("Export projects", "toodle-projects.json", ".json", write)
