"""Preferences and database tools."""

from pathlib import Path
from tkinter import BooleanVar, filedialog, messagebox

import customtkinter as ctk

from . import transfer
from .store import PRIORITIES
from .widgets import ACCENT, MUTED, PRIMARY, TEXT, button, card, entry, label, option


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
            ("daily_target", "Daily study target (300–360 min)", None),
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
            ("Shift phase and task dates with the roadmap start", self.shift),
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
        )
        for index, (caption, command) in enumerate(actions):
            button(app, tools, caption, command).grid(
                row=1 + index // 3, column=index % 3, sticky="ew", padx=8, pady=5,
            )
        path = label(app, tools, f"Database: {self.store.path}", kind="small", tone=MUTED,
                     justify="left", anchor="w", wraplength=530)
        path.grid(row=4, column=0, columnspan=3, sticky="ew", padx=16, pady=(5, 12))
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
        if path and messagebox.askyesno(
            "Restore database", "Replace your current data with this backup? A copy of your current data will be saved first.",
            parent=self.app,
        ):
            self.replace_data(lambda: transfer.restore(self.store, path), "Database restored")

    def reset(self):
        if messagebox.askyesno(
            "Reset Cyber Mission", "Delete saved progress, projects, journal entries, and settings, and load the original roadmap? A backup will be saved first.",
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
