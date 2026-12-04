"""Learning journal and project records."""

import json
from tkinter import filedialog, messagebox

import customtkinter as ctk

from .store import JOURNAL_FIELDS, PROJECT_FIELDS, STATUSES, validate_checklist
from .transfer import export_journal
from .widgets import ACCENT, BORDER, FIELD, MUTED, PRIMARY, TEXT, Form, button, card, entry, label, search_entry, table

JOURNAL_LABELS = (
    ("understood", "What I understood"), ("exercises", "Practical exercises completed"),
    ("problems", "Problems encountered"), ("solutions", "How I solved them"),
    ("commands", "Important commands"), ("resources", "Resource links"),
    ("tomorrow", "Tomorrow’s goals"),
)


class Checklist:
    def __init__(self, app, parent, encoded):
        self.app = app
        self.items = validate_checklist(encoded)
        self.frame = ctk.CTkFrame(parent, fg_color=FIELD)
        self.frame.pack(fill="x", pady=(4, 5))
        label(app, self.frame, "Project checklist", kind="small").pack(anchor="w", padx=8, pady=(6, 1))
        self.rows = ctk.CTkFrame(self.frame, fg_color="transparent")
        self.rows.pack(fill="x", padx=8, pady=2)
        controls = ctk.CTkFrame(self.frame, fg_color="transparent")
        controls.pack(fill="x", padx=8, pady=(3, 8))
        self.input = entry(app, controls, placeholder="Checklist item")
        self.input.pack(side="left", fill="x", expand=True, padx=(0, 5))
        self.input.bind("<Return>", lambda _event: self.add())
        button(app, controls, "Add item", self.add).pack(side="right")
        self.render()

    def render(self):
        for child in self.rows.winfo_children():
            child.destroy()
        for index, item in enumerate(self.items):
            row = ctk.CTkFrame(self.rows, fg_color="transparent")
            row.pack(fill="x", pady=2)
            check = ctk.CTkCheckBox(
                row, text=item["text"], font=self.app.fonts["small"], text_color=TEXT,
                fg_color=PRIMARY, hover_color=ACCENT,
                command=lambda i=index: self.toggle(i), checkbox_width=18, checkbox_height=18,
            )
            if item["done"]:
                check.select()
            check.pack(side="left", fill="x")
            button(self.app, row, "Remove", lambda i=index: self.remove(i), width=64).pack(side="right")

    def toggle(self, index):
        item = self.items[index]
        item["done"] = not item["done"]

    def add(self):
        text = self.input.get().strip()
        if text:
            self.items.append({"text": text, "done": False})
            self.input.delete(0, "end")
            self.render()

    def remove(self, index):
        del self.items[index]
        self.render()


class Records:
    def __init__(self, app, parent, journal):
        self.app = app
        self.store = app.store
        self.journal = journal
        self.table_name = "journal" if journal else "projects"
        self.records = {}
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(1, weight=2)
        parent.rowconfigure(2, weight=1)
        toolbar = app.line(parent, 0)
        self.search = search_entry(app, toolbar, self.refresh, "Search journal…" if journal else "Search projects…")
        self.search.pack(side="left", fill="x", expand=True, padx=(0, 9))
        button(app, toolbar, "New entry" if journal else "New project",
               self.edit_new, primary=True).pack(side="left", padx=(0, 6))
        button(app, toolbar, "Edit", self.edit, width=55).pack(side="left", padx=(0, 6))
        button(app, toolbar, "Delete", self.delete, width=59).pack(side="left", padx=(0, 6))
        if journal:
            button(app, toolbar, "Export journal", self.export, width=105).pack(side="left")

        columns = (
            [("title", "Topic", 260), ("day", "Date", 110), ("minutes", "Minutes", 80)]
            if journal else
            [("title", "Project", 280), ("status", "Status", 110), ("progress", "Progress", 85),
             ("due_date", "Deadline", 110)]
        )
        wrapper, self.tree = table(parent, columns, height=9)
        wrapper.grid(row=1, column=0, sticky="nsew")
        self.tree.bind("<<TreeviewSelect>>", self.update_preview)
        self.tree.bind("<Double-1>", lambda event: self.edit() if self.tree.identify_row(event.y) else None)
        preview_card = card(parent)
        preview_card.grid(row=2, column=0, sticky="nsew", pady=(9, 0))
        self.preview = ctk.CTkTextbox(
            preview_card, height=88, wrap="word", font=app.fonts["body"], text_color=TEXT, fg_color="transparent",
            scrollbar_button_color=BORDER,
        )
        self.preview.pack(fill="both", expand=True, padx=9, pady=6)
        self.refresh()

    def refresh(self, selection=None):
        current = self.current()
        identifier = selection or (current["id"] if current else None)
        order = "day DESC, id DESC" if self.journal else "id"
        query = self.search.get().strip().casefold()
        data = self.store.rows(f"SELECT * FROM {self.table_name} ORDER BY {order}")
        self.records = {row["id"]: row for row in data if not query or query in " ".join(
            str(value) for value in row.values()
        ).casefold()}
        self.tree.delete(*self.tree.get_children())
        for key, row in self.records.items():
            details = (
                (row["day"], row["minutes"]) if self.journal else
                (row["status"], f'{row["progress"]}%', row["due_date"])
            )
            self.tree.insert("", "end", iid=str(key), values=(row["title"], *details))
        if identifier in self.records:
            self.tree.selection_set(str(identifier))
            self.tree.see(str(identifier))
        self.update_preview()

    def current(self):
        selected = self.tree.selection()
        return self.records.get(int(selected[0])) if selected else None

    def edit(self):
        record = self.current()
        if record:
            self.open_form(record)

    def edit_new(self):
        self.open_form({})

    def open_form(self, record):
        app = self.app
        if self.journal:
            def submit(values):
                identifier = self.store.save_journal(values, record.get("id"))
                self.refresh(identifier)

            initial = dict(JOURNAL_FIELDS, day=self.store.today().isoformat()) | record
            form = Form(app, "Edit journal entry" if record else "New journal entry", submit)
            form.add("title", "Topic learned", initial["title"])
            form.add("day", "Date (YYYY-MM-DD)", initial["day"])
            form.add("minutes", "Time spent (minutes)", initial["minutes"])
            for key, caption in JOURNAL_LABELS:
                form.add(key, caption, initial[key], multiline=True)
        else:
            def submit(values):
                if checklist.input.get().strip():
                    checklist.add()
                values["checklist"] = json.dumps(checklist.items, ensure_ascii=False)
                identifier = self.store.save_project(values, record.get("id"))
                self.refresh(identifier)

            initial = PROJECT_FIELDS | record
            form = Form(app, "Edit project" if record else "New project", submit)
            for key, caption in (
                ("title", "Project name"), ("description", "Description"), ("technologies", "Technologies"),
                ("github", "GitHub URL"), ("start_date", "Start date (YYYY-MM-DD)"),
                ("due_date", "Deadline (YYYY-MM-DD)"), ("progress", "Progress (%)"), ("status", "Status"),
                ("notes", "Notes"), ("files", "Screenshots or local file references"),
            ):
                form.add(key, caption, initial[key], choices=STATUSES if key == "status" else None,
                         multiline=key in ("description", "notes", "files"))
            files = form.inputs["files"]

            def attach():
                paths = filedialog.askopenfilenames(parent=form, title="Add local references")
                for path in paths:
                    if files.get("1.0", "end-1c").strip():
                        files.insert("end", "\n")
                    files.insert("end", path)

            button(app, form.body, "Choose local files", attach, width=120).pack(anchor="w")
            checklist = Checklist(app, form.body, initial["checklist"])

    def update_preview(self, _event=None):
        row = self.current()
        if not row:
            text = "Select an entry to view details." if self.records else "No matching entries."
        elif self.journal:
            text = "\n\n".join([
                f'{row["title"]} · {row["day"]} · {row["minutes"]} min',
                *(f"{caption}\n{row[key]}" for key, caption in JOURNAL_LABELS if row[key]),
            ])
        else:
            items = validate_checklist(row["checklist"])
            text = "\n\n".join(filter(None, (
                f'{row["title"]} · {row["progress"]}% · {row["status"]}', row["description"],
                f'Technologies\n{row["technologies"]}' if row["technologies"] else "",
                row["github"], f'Start: {row["start_date"] or "—"}   Deadline: {row["due_date"] or "—"}',
                "\n".join(("☑ " if item["done"] else "☐ ") + item["text"] for item in items),
                row["notes"], f'Local references\n{row["files"]}' if row["files"] else "",
            )))
        self.preview.configure(state="normal")
        self.preview.delete("1.0", "end")
        self.preview.insert("1.0", text)
        self.preview.configure(state="disabled")

    def delete(self):
        record = self.current()
        if record and messagebox.askyesno("Delete item", f'Delete “{record["title"]}”?', parent=self.app):
            self.app.action(lambda: self.store.delete(self.table_name, record["id"]))

    def export(self):
        self.app.save_file("Export learning journal", "learning-journal.md", ".md",
                           lambda path: export_journal(self.store, path))
