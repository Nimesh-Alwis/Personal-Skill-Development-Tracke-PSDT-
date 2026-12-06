"""Learning journal and project records."""

import json
from tkinter import filedialog, messagebox

import customtkinter as ctk

from .agenda import deadlines
from .task_view import show_task_form, show_phase_form, named_choices, selected_choice
from .visibility import set_muted, project_ids
from .project_io import PROJECT_EXTRA, import_project, project_document
from .project_wizard import open_wizard, save_template, export_project_file, confirm_undo
from .store import JOURNAL_FIELDS, PROJECT_FIELDS, PRIORITIES, STATUSES, validate_checklist
from .transfer import export_journal
from .widgets import ACCENT, BORDER, FIELD, MUTED, PRIMARY, TEXT, Form, button, card, entry, label, option, search_entry, table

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
        self.dates = ("","")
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
            button(app, toolbar, "Dates", self.journal_dates, width=48).pack(side="left", padx=4)
            button(app, toolbar, "Export journal", self.export, width=105).pack(side="left")

        if not journal:
            self.scope = option(app, toolbar, ("Active", "Muted", "Archived", "All"), command=lambda _c: self.refresh(), width=98)
            self.scope.pack(side="left", padx=3)
            project_bar = app.line(parent, 1)
            for caption, call in (
                ("Linked tasks", self.tasks), ("Add task", self.add_linked_task), ("Copy", self.copy_project),
                ("Mute / unmute", self.mute), ("Archive / restore", self.archive), ("More actions", self.more),
            ):
                button(app, project_bar, caption, call, width=65).pack(side="left", padx=(0, 4))
            parent.rowconfigure(1, weight=0)
            parent.rowconfigure(2, weight=2)
            parent.rowconfigure(3, weight=1)
        columns = (
            [("title", "Topic", 260), ("day", "Date", 110), ("minutes", "Minutes", 80)]
            if journal else
            [("title", "Project", 280), ("status", "Status", 110), ("progress", "Progress", 85),
             ("due_date", "Deadline", 110), ("countdown", "Countdown", 135), ("mute", "Visibility", 75)]
        )
        wrapper, self.tree = table(parent, columns, height=9)
        self.wrapper = wrapper
        wrapper.grid(row=1 if journal else 2, column=0, sticky="nsew")
        if not journal:
            self.cards = app.scroll_page(parent, row=2)
            self.cards.columnconfigure((0, 1), weight=1, uniform="projects")
            self.layout = option(app, project_bar, ("Cards", "List"), width=78, command=lambda _v: self.refresh())
            self.layout.pack(side="left", padx=4)
        self.tree.bind("<<TreeviewSelect>>", self.update_preview)
        self.tree.bind("<Double-1>", lambda event: self.edit() if self.tree.identify_row(event.y) else None)
        preview_card = card(parent)
        preview_card.grid(row=2 if journal else 3, column=0, sticky="nsew", pady=(9, 0))
        self.preview = ctk.CTkTextbox(
            preview_card, height=88, wrap="word", font=app.fonts["body"], text_color=TEXT, fg_color="transparent",
            scrollbar_button_color=BORDER,
        )
        self.preview.pack(fill="both", expand=True, padx=9, pady=6)
        self.refresh()

    def refresh(self, selection=None):
        current = self.current()
        identifier = selection or (current["id"] if current else None)
        order = "day DESC, id DESC" if self.journal else "position,id"
        query = self.search.get().strip().casefold()
        data = self.store.rows(f"SELECT * FROM {self.table_name} ORDER BY {order}")
        if not self.journal:
            scope = self.scope.get()
            data = [row for row in data if scope == "All"
                    or scope == "Muted" and row["is_muted"]
                    or scope == "Archived" and row["archived"]
                    or scope == "Active" and not row["is_muted"] and not row["archived"]]
        if self.journal:
            from .progress import date_range

            allowed = date_range(*self.dates)
            data = [row for row in data if allowed(row["day"])]
        self.records = {row["id"]: row for row in data if not query or query in " ".join(
            str(value) for value in row.values()
        ).casefold()}
        self.tree.delete(*self.tree.get_children())
        paint = deadlines(self.store)
        for key, row in self.records.items():
            details = (
                (row["day"], row["minutes"]) if self.journal else
                (row["status"], f'{row["progress"]}%', row["due_date"])
            )
            tags = ()
            if not self.journal:
                remaining = paint(row | {"due_time": ""})
                hidden = row["is_muted"] or row["archived"]
                shown_status = "Archived" if row["archived"] else "Active" if row["status"] in ("Not Started","In Progress") else row["status"]
                details = (shown_status, f'{row["progress"]}%', row["due_date"],
                           "—" if hidden else remaining.text, "Muted" if row["is_muted"] else "Visible")
                tags = () if hidden else (remaining.state,)
                self.tree.tag_configure(remaining.state, foreground=remaining.color)
            self.tree.insert("", "end", iid=str(key), values=(row["title"], *details), tags=tags)
        if identifier in self.records:
            self.tree.selection_set(str(identifier))
            self.tree.see(str(identifier))
        self.update_preview()
        if not self.journal:
            if self.layout.get() == "Cards":
                self.wrapper.grid_remove()
                self.cards.grid()
                self.render_cards()
            else:
                self.cards.grid_remove()
                self.wrapper.grid()

    def render_cards(self):
        app = self.app
        for child in self.cards.winfo_children():
            child.destroy()
        if not self.records:
            label(app, self.cards, "No projects in this view.", tone=MUTED).grid(row=0,column=0,sticky="w")
        paint = deadlines(self.store)
        for index, row in enumerate(self.records.values()):
            frame = card(self.cards)
            frame.grid(row=index//2,column=index%2,sticky="nsew",padx=5,pady=5)
            ctk.CTkFrame(frame,fg_color=row["color"],height=3).pack(fill="x",padx=10,pady=(9,0))
            name = f'{row["icon"] or "◇"}  {row["title"]}'
            label(app, frame, name, kind="heading", wraplength=230, justify="left").pack(anchor="w",padx=10,pady=(9,3))
            info = ["Archived" if row["archived"] else "Muted" if row["is_muted"] else "Active",
                    f'{row["progress"]}% progress']
            if not row["is_muted"] and not row["archived"]:
                info.append(paint(row | {"due_time": ""}).text)
            label(app, frame, " · ".join(info), kind="small", tone=MUTED, wraplength=240).pack(anchor="w",padx=10)
            menu = ctk.CTkFrame(frame,fg_color="transparent")
            menu.pack(fill="x",padx=7,pady=7)
            button(app, menu, "Details", lambda item=row: self.select_card(item, edit=True), width=55).pack(side="left",padx=2)
            button(app, menu, "Unmute" if row["is_muted"] else "Mute", lambda item=row: self.mute(item), width=55).pack(side="left",padx=2)
            button(app, menu, "Select", lambda item=row: self.select_card(item), width=52).pack(side="left",padx=2)

    def select_card(self, row, edit=False):
        self.tree.selection_set(str(row["id"]))
        self.update_preview()
        if edit:
            self.open_form(row)

    def current(self):
        selected = self.tree.selection()
        return self.records.get(int(selected[0])) if selected else None

    def edit(self):
        record = self.current()
        if record:
            self.open_form(record)

    def edit_new(self):
        if self.journal:
            self.open_form({})
        else:
            open_wizard(self.app, lambda identifier: self.refresh(identifier))

    def open_form(self, record):
        app = self.app
        if self.journal:
            def submit(values):
                values["project_id"] = project_choices[values.pop("project")]
                values["task_id"] = task_choices[values.pop("task")]
                identifier = self.store.save_journal(values, record.get("id"))
                self.refresh(identifier)

            initial = dict(JOURNAL_FIELDS, day=self.store.today().isoformat()) | record
            form = Form(app, "Edit journal entry" if record else "New journal entry", submit)
            form.add("title", "Topic learned", initial["title"])
            form.add("day", "Date", initial["day"], date_picker=True)
            form.add("minutes", "Time spent (minutes)", initial["minutes"])
            project_choices = named_choices(self.store, "projects", "No project")
            task_choices = named_choices(self.store, "tasks", "No task")
            form.add("project", "Project", selected_choice(project_choices, record.get("project_id")), choices=project_choices)
            form.add("task", "Task", selected_choice(task_choices, record.get("task_id")), choices=task_choices)
            form.add("notes", "Notes", record.get("notes", ""), multiline=True)
            for key, caption in JOURNAL_LABELS:
                form.add(key, caption, initial[key], multiline=True)
        else:
            def submit(values):
                if checklist.input.get().strip():
                    checklist.add()
                values["checklist"] = json.dumps(checklist.items, ensure_ascii=False)
                values["category_id"] = choices[values.pop("category")]
                if values["status"] == "Active":
                    values["status"] = "In Progress"
                identifier = self.store.save_project(values, record.get("id"))
                self.refresh(identifier)

            initial = PROJECT_FIELDS | PROJECT_EXTRA | record
            if initial["status"] in ("Not Started", "In Progress"):
                initial["status"] = "Active"
            form = Form(app, "Project details" if record else "New project", submit)
            if record:
                button(app, form.body, "Unmute project" if record["is_muted"] else "Mute project",
                       lambda: (form.destroy(), self.mute(record)), width=113).pack(anchor="w", pady=5)
                button(app, form.body, "Start project timer", lambda: (form.destroy(), app.start_project_timer(record["id"])),
                       width=118).pack(anchor="w", pady=3)
            choices = named_choices(self.store, "categories", "No category", record.get("category_id"))
            form.add("category", "Category", selected_choice(choices, record.get("category_id")), choices=choices)
            for key, caption in (
                ("title", "Project name"), ("description", "Description"), ("technologies", "Technologies"),
                ("github", "GitHub URL"), ("start_date", "Start date (YYYY-MM-DD)"),
                ("due_date", "Deadline (YYYY-MM-DD)"), ("progress", "Progress (%)"), ("status", "Status"),
                ("icon", "Icon"), ("color", "Project color (#RRGGBB)"), ("priority", "Priority"),
                ("estimate_minutes", "Estimated minutes"), ("resources", "Resource links"), ("tags", "Tags"),
                ("notes", "Notes"), ("files", "Screenshots or local file references"),
            ):
                form.add(key, caption, initial[key], choices=("Active", "On Hold", "Completed") if key == "status" else PRIORITIES if key == "priority" else None,
                         multiline=key in ("description", "notes", "files"), date_picker=key in ("start_date", "due_date"))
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
                *(f"{caption}\n{row[key]}" for key, caption in (*JOURNAL_LABELS,("notes","Notes")) if row[key]),
            ])
        else:
            items = validate_checklist(row["checklist"])
            progress = self.store.conn.execute(
                """SELECT count(*) AS total, sum(t.status='Completed') AS done FROM tasks t
                   JOIN effective_projects e ON e.task_id=t.id
                   WHERE e.project_id=? AND NOT EXISTS(SELECT 1 FROM tasks c WHERE c.parent_id=t.id)""",
                (row["id"],),
            ).fetchone()
            actual = self.store.conn.execute(
                "SELECT COALESCE(sum(seconds),0) FROM study_sessions WHERE project_id=? AND kind='Work'", (row["id"],)
            ).fetchone()[0]
            text = "\n\n".join(filter(None, (
                f'{row["icon"]} {row["title"]} · {row["progress"]}% · {"Muted" if row["is_muted"] else "Visible"}',
                f'{progress["done"] or 0}/{progress["total"]} leaf tasks complete · {actual / 3600:.2f} h recorded',
                row["description"],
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
            self.app.action(lambda: self.app.destructive(lambda: self.store.delete(self.table_name, record["id"])))

    def tasks(self):
        project = self.current()
        if project:
            self.app.show("All Tasks")
            self.app.view.groups["project"] = project["id"]
            self.app.view.include_muted = True
            self.app.view.style.set("Tree")
            self.app.view.refresh()

    def add_linked_task(self):
        project = self.current()
        if project:
            show_task_form(self.app, project_id=project["id"])

    def move(self, offset):
        project = self.current()
        if project:
            self.app.action(lambda: self.store.reorder("projects", project["id"], offset), selection=project["id"])

    def copy_project(self):
        row = self.current()
        if row:
            def copy():
                document=project_document(self.store,row["id"],template=True)
                document["project"]["title"] += " (copy)"
                identifier,_,_=import_project(self.store,document,skip_duplicates=False)
                self.refresh(identifier)
            self.app.action(copy,refresh=False)

    def journal_dates(self):
        from .progress import date_range

        def submit(values):
            date_range(values["first"],values["last"])
            self.dates=(values["first"],values["last"])
            self.refresh()
        form=Form(self.app,"Journal dates",submit,"Apply")
        form.add("first","From",self.dates[0],date_picker=True)
        form.add("last","Through",self.dates[1],date_picker=True)

    def mute(self, row=None):
        row = row or self.current()
        if not row:
            return
        if row["is_muted"]:
            self.apply_mute(row, False)
            return
        form = Form(self.app, "Mute project", lambda v: self.apply_mute(row, True, v["reason"]))
        form.add("reason", "Reason (optional)", row["mute_reason"])
        label(self.app, form.body, "The project will leave your active views while its history stays available.",
              wraplength=440, tone=MUTED).pack(anchor="w", pady=5)

    def apply_mute(self, row, muted, reason=None):
        app, identifier = self.app, row["id"]
        def apply(value, why):
            task_id = app.timer.task_id
            if value and (app.timer.project_id == identifier or
                          task_id is not None and identifier in project_ids(self.store, task_id)):
                app.timer.stop()
            if value and (app.timer_task is not None and identifier in project_ids(self.store, app.timer_task)):
                app.timer_task = None
            set_muted(self.store, identifier, value, why)
            app.update_timer_bar()
            app.refresh()
        apply(muted, reason)
        app.remember(lambda: apply(bool(row["is_muted"]), row["mute_reason"]), lambda: apply(muted, reason),
                     "Project muted." if muted else "Project unmuted.")

    def archive(self):
        row = self.current()
        if not row:
            return
        if not row["archived"] and (self.app.timer.project_id == row["id"] or
                self.app.timer.task_id is not None and row["id"] in project_ids(self.store, self.app.timer.task_id)):
            self.app.timer.stop()
        with self.store.conn:
            self.store._update("projects", row["id"], {"archived": int(not row["archived"]), "updated_at": self.store.stamp()})
        self.app.refresh()

    def more(self):
        row = self.current()
        form = Form(self.app, "Project actions", lambda _v: None, "Close")
        actions = [
            ("Undo latest import", lambda: confirm_undo(self.app)),
            ("Create or import project", self.edit_new),
        ]
        if row:
            actions.extend((
                ("Manage phases", lambda: self.manage_phases(row)),
                ("Add phase", lambda: show_phase_form(self.app, project_id=row["id"])),
                ("Save as template", lambda: save_template(self.app, row["id"])),
                ("Duplicate project", self.copy_project),
                ("Move project up", lambda: self.move(-1)),
                ("Move project down", lambda: self.move(1)),
            ))
            for ext in ("json","md","csv","xlsx"):
                actions.append(("Export " + ext.upper(), lambda ext=ext: self.app.save_file(
                    "Export project", "asura-project." + ext, "." + ext,
                    lambda path: export_project_file(project_document(self.store, row["id"]), path)
                )))
        for caption, command in actions:
            button(self.app, form.body, caption, lambda call=command: (form.destroy(), call()),
                   width=150).pack(anchor="w", pady=3)

    def manage_phases(self, project):
        app = self.app
        from .groups import group_duplicate
        form = Form(app, "Project phases", lambda _v: None, "Close")
        wrapper, tree = table(form.body, (("name","Phase",240),("due","Deadline",115)), height=8)
        wrapper.pack(fill="both",expand=True)

        def populate():
            tree.delete(*tree.get_children())
            for row in self.store.rows(
                """SELECT f.* FROM phases f LEFT JOIN roadmaps r ON r.id=f.roadmap_id
                   WHERE f.project_id=? OR r.project_id=? ORDER BY f.position,f.id""",
                (project["id"],project["id"]),
            ):
                tree.insert("", "end", iid=str(row["id"]), values=(row["title"],row["due_date"]))

        def action(name):
            selected = tree.selection()
            if not selected:
                return
            identifier=int(selected[0])
            phase=self.store.row("phases",identifier)
            if name=="Edit":
                form.destroy()
                show_phase_form(app, phase)
            elif name=="Duplicate":
                group_duplicate(self.store,"phases",identifier)
            elif name=="Delete":
                if messagebox.askyesno("Delete phase","Delete this phase and all of its tasks?",parent=form):
                    from .transfer import automatic_backup
                    automatic_backup(self.store)
                    self.store.delete("phases",identifier)
            else:
                self.store.reorder("phases",identifier,-1 if name=="Move up" else 1)
            if form.winfo_exists():
                populate()
        bar=ctk.CTkFrame(form.body,fg_color="transparent")
        bar.pack(fill="x",pady=6)
        for name in ("Edit","Duplicate","Move up","Move down","Delete"):
            button(app,bar,name,lambda name=name: app.action(lambda: action(name),refresh=False),
                   width=64).pack(side="left",padx=3)
        populate()

    def export(self):
        self.app.save_file("Export learning journal", "learning-journal.md", ".md",
                           lambda path: export_journal(self.store, path))
