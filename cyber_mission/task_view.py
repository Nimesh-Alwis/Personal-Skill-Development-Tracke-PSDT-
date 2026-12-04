"""Roadmap tree and task lists share editing, filters, and completion controls."""

from collections import defaultdict
from datetime import date
from tkinter import messagebox

import customtkinter as ctk

from .store import DAY, PHASE_FIELDS, PRIORITIES, STATUSES, TASK_FIELDS, iso, schedule
from .widgets import FIELD, PRIORITY_COLORS, SUCCESS, MUTED, Form, button, color, entry, label, option, search_entry, table

DEADLINES = ("Any deadline", "Overdue", "Due today", "Next 7 days", "No deadline")
DATE_FIELDS = (("start_date", "Start date (YYYY-MM-DD)"), ("due_date", "Due date (YYYY-MM-DD)"))


def show_phase_form(app, phase=None):
    phase = phase or {}

    def submit(values):
        identifier = app.store.save_phase(values, phase.get("id"))
        app.refresh(f"p{identifier}")

    form = Form(app, "Edit phase" if phase else "New phase", submit)
    form.add("title", "Phase title", phase.get("title", ""))
    form.add("description", "Description", phase.get("description", ""), multiline=True)
    for key, caption in DATE_FIELDS:
        form.add(key, caption, phase.get(key, ""))


def show_task_form(app, task=None, phase_id=None, parent_id=None, day=""):
    task = task or {}
    phases, tasks = app.store.tree()
    if not phases:
        show_phase_form(app)
        return
    phase_id = task.get("phase_id", phase_id) or phases[0]["id"]
    parent_id = task.get("parent_id", parent_id)
    phase_choices = {f'{phase["title"]}   ·   #{phase["id"]}': phase["id"] for phase in phases}
    phase_choice = next(name for name, identifier in phase_choices.items() if identifier == phase_id)
    by_id = {item["id"]: item for item in tasks}
    tasks_with_children = {item["parent_id"] for item in tasks}
    locked = {item["id"] for item in app.store.subtree(task["id"])} if task else set()
    parents = {}

    def submit(values):
        new_phase = phase_choices[values.pop("phase")]
        parent = parents[values.pop("parent")]
        identifier = app.store.save_task(new_phase, parent, dict(task, **values), task.get("id"))
        app.refresh(f"t{identifier}")

    def phase_changed(choice, selected_parent=None):
        parents.clear()
        parents["No parent · Main task"] = None
        for item in tasks:
            if item["phase_id"] != phase_choices[choice] or item["recurring"] or item["id"] in locked:
                continue
            ancestor = by_id.get(item["parent_id"])
            if ancestor and ancestor["parent_id"] is not None:
                continue
            path = f'{ancestor["title"]} / ' if ancestor else ""
            parents[f'{path}{item["title"]}   ·   #{item["id"]}'] = item["id"]
        parent_menu.configure(values=list(parents))
        parent_menu.set(next((name for name, identifier in parents.items() if identifier == selected_parent),
                             next(iter(parents))))

    form = Form(app, "Edit task" if task else "New task", submit)
    form.add("title", "Task title", task.get("title", ""))
    form.add("phase", "Phase", phase_choice, choices=phase_choices, command=phase_changed)
    parent_menu = form.add("parent", "Parent task", "", choices=("",))
    phase_changed(phase_choice, parent_id)
    form.add("description", "Description", task.get("description", ""), multiline=True)
    form.add("priority", "Priority", task.get("priority", app.store.settings()["default_priority"]), choices=PRIORITIES)
    if task.get("id") not in tasks_with_children:
        form.add("status", "Status", task.get("status", "Not Started"), choices=STATUSES)
        form.add("recurring", "Repeat daily between the start and due dates", task.get("recurring", 0), check=True)
        form.add("completed_on", "Completion date (optional, YYYY-MM-DD)", task.get("completed_on", ""))
    for key, caption in DATE_FIELDS + (
        ("estimate_minutes", "Estimated time (minutes)"), ("actual_minutes", "Manually logged study (minutes)"),
        ("actual_on", "Manually logged study date (optional, YYYY-MM-DD)"),
        ("tags", "Tags"),
    ):
        form.add(key, caption, task.get(key, day if key in ("start_date", "due_date") else TASK_FIELDS[key]))
    if task:
        seconds = app.store.conn.execute(
            "SELECT COALESCE(SUM(seconds), 0) FROM study_sessions WHERE task_id=?", (task["id"],)
        ).fetchone()[0]
        label(app, form.body, f"Study timer total: {seconds // 60} min", tone=MUTED).pack(anchor="w")
    form.add("notes", "Notes", task.get("notes", ""), multiline=True)
    form.add("resources", "Resource links", task.get("resources", ""), multiline=True)


class TaskView:
    def __init__(self, app, parent, mode):
        self.app = app
        self.store = app.store
        self.mode = mode
        self.tasks = {}
        self.phases = {}
        self.rows = {}
        self.selected_day = self.store.today().isoformat()
        self.open_ids = None
        self.updating = False
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(3, weight=1)

        filters = app.line(parent, 0)
        filters.columnconfigure(0, weight=1)
        self.search = search_entry(app, filters, self.refresh, "Search titles, notes, tags…")
        self.search.grid(row=0, column=0, sticky="ew", padx=(0, 7))
        self.phase_filter = option(app, filters, ("All phases",), width=132, command=self.refresh)
        self.phase_filter.grid(row=0, column=1, padx=(0, 7))
        self.status_filter = option(app, filters, ("All statuses", *STATUSES), width=112, command=self.refresh)
        self.status_filter.grid(row=0, column=2, padx=(0, 7))
        self.priority_filter = option(app, filters, ("All priorities", *PRIORITIES), width=110, command=self.refresh)
        self.priority_filter.grid(row=0, column=3, padx=(0, 7))
        self.deadline_filter = option(app, filters, DEADLINES, width=111, command=self.refresh)
        self.deadline_filter.grid(row=0, column=4)

        actions = app.line(parent, 1)
        button(app, actions, "Add task", self.add_task, primary=True).pack(side="left", padx=(0, 6))
        if mode != "today":
            button(app, actions, "Add phase", lambda: show_phase_form(app)).pack(side="left", padx=(0, 6))
        for text, command, width in (
            ("Edit", self.edit, 49), ("Duplicate", self.duplicate, 79), ("Delete", self.delete, 54),
            ("Move up", lambda: self.reorder(-1), 72), ("Move down", lambda: self.reorder(1), 82),
            ("Use timer", self.use_timer, 74),
        ):
            button(app, actions, text, command, width=width).pack(side="left", padx=(0, 6))

        dates = app.line(parent, 2)
        if mode == "roadmap":
            button(app, dates, "Expand all", lambda: self.expand(True)).pack(side="left", padx=(0, 6))
            button(app, dates, "Collapse all", lambda: self.expand(False)).pack(side="left", padx=(0, 12))
        label(app, dates, "Task date" if mode == "today" else "Daily repeat date", tone=MUTED,
              kind="small").pack(side="left", padx=(0, 6))
        self.day_field = entry(app, dates, self.selected_day, width=112)
        self.day_field.pack(side="left", padx=(0, 6))
        self.day_field.bind("<Return>", lambda _event: self.apply_day())
        button(app, dates, "Go", self.apply_day, width=42).pack(side="left", padx=(0, 6))
        button(app, dates, "Today", self.use_today, width=56).pack(side="left")

        columns = [
            ("#0" if mode == "roadmap" else "title", "Roadmap" if mode == "roadmap" else "Task", 305),
            ("check", "Done", 58), ("status", "Status", 110), ("priority", "Priority", 75),
            ("due", "Due date", 100),
        ]
        if mode != "roadmap":
            columns.append(("phase", "Phase", 180))
        wrapper, self.tree = table(parent, columns, tree=mode == "roadmap")
        wrapper.grid(row=3, column=0, sticky="nsew")
        self.tree.column("check", anchor="center")
        for priority, paint in PRIORITY_COLORS.items():
            self.tree.tag_configure(priority, foreground=color(paint))
        self.tree.tag_configure("phase", foreground=color(SUCCESS))
        self.tree.bind("<Button-1>", self.toggle_click, add="+")
        self.tree.bind("<Double-1>", self.double_click, add="+")
        self.tree.bind("<space>", self.toggle_selected)
        self.tree.bind("<<TreeviewSelect>>", self.update_details)
        footer = app.line(parent, 4)
        footer.columnconfigure(1, weight=1)
        self.badge = ctk.CTkLabel(footer, text="", font=app.fonts["small"], fg_color=FIELD,
                                  corner_radius=8, width=68, height=23)
        self.badge.grid(row=0, column=0, sticky="w", padx=(0, 7))
        self.details = label(app, footer, "", kind="small", tone=MUTED, anchor="w", justify="left")
        self.details.grid(row=0, column=1, sticky="ew")
        self.details.bind("<Configure>", lambda event: self.details.configure(wraplength=max(160, event.width)))
        self.refresh()

    def apply_day(self):
        try:
            self.selected_day = iso(self.day_field.get().strip(), "Task date", required=True)
        except ValueError as error:
            self.app.alert(error)
            return
        self.refresh()

    def use_today(self):
        self.day_field.delete(0, "end")
        self.day_field.insert(0, self.store.today().isoformat())
        self.apply_day()

    def refresh(self, _choice=None, selection=None):
        if self.updating:
            return
        self.updating = True
        try:
            self.populate(selection)
        finally:
            self.updating = False

    def populate(self, selection):
        previous_selection = self.tree.selection()
        selected = selection or (previous_selection[0] if previous_selection else None)
        if self.mode == "roadmap" and self.rows:
            remembered = set() if self.open_ids is None else self.open_ids
            self.open_ids = (remembered - self.rows.keys()) | {
                key for key in self.rows if self.tree.item(key, "open")
            }
        self.tree.delete(*self.tree.get_children())
        self.rows.clear()
        phases, tasks = self.store.tree()
        self.tasks = {task["id"]: task for task in tasks}
        self.phases = {phase["id"]: phase for phase in phases}
        choices = {f'{phase["title"]} · #{phase["id"]}': phase["id"] for phase in phases}
        selected_phase = self.phase_filter.get()
        self.phase_filter.configure(values=["All phases", *choices])
        if selected_phase not in choices:
            self.phase_filter.set("All phases")
        by_parent = defaultdict(list)
        for task in tasks:
            by_parent[(task["phase_id"], task["parent_id"])].append(task)
        completions = self.store._completion_dates()
        settings = self.store.settings()
        today = self.store.today().isoformat()
        week = (date.fromisoformat(today) + 6 * DAY).isoformat()
        query = self.search.get().casefold().strip()
        phase_filter = choices.get(self.phase_filter.get())
        status_filter, priority_filter, deadline_filter = (
            self.status_filter.get(), self.priority_filter.get(), self.deadline_filter.get()
        )
        active_filter = query or phase_filter or status_filter != "All statuses" or priority_filter != "All priorities" or deadline_filter != DEADLINES[0]

        def visit(task, phase, parent, force=False):
            identifier = task["id"]
            children = by_parent[(phase["id"], identifier)]
            key = f"t{identifier}"
            status, due = task["status"], task["due_date"]
            day_available = True
            if task["recurring"]:
                start, finish = schedule(task, phase, settings)
                dates = completions[identifier]
                day_available = start <= self.selected_day <= finish or self.selected_day in dates
                due = self.selected_day if day_available else finish
                if day_available:
                    status = "Completed" if self.selected_day in dates else "Not Started"

            deadline_matches = (
                deadline_filter == DEADLINES[0]
                or deadline_filter == "Overdue" and due and due < today and status != "Completed"
                or deadline_filter == "Due today" and due == today
                or deadline_filter == "Next 7 days" and today <= due <= week
                or deadline_filter == "No deadline" and not due
            )
            matches = (
                (not query or query in " ".join(
                    (task["title"], task["description"], task["notes"], task["tags"], task["resources"])
                ).casefold())
                and (priority_filter == "All priorities" or priority_filter == task["priority"])
                and (status_filter == "All statuses" or status_filter == status)
                and deadline_matches
            )
            if self.mode == "today":
                matches = matches and not children and day_available and (
                    task["recurring"] or self.selected_day in (task["start_date"], due)
                )
            child_rows = []
            actionable = []
            for child in children:
                descendants, checked, can_toggle = visit(child, phase, key, force)
                child_rows.extend(descendants)
                if can_toggle:
                    actionable.append(checked)
            checked = all(actionable) if children else status == "Completed"
            can_toggle = bool(actionable) if children else day_available
            node = (key, parent, task, phase, status, due, can_toggle, checked)
            if self.mode == "roadmap" and (matches or child_rows or force):
                return [node, *child_rows], checked, can_toggle
            if self.mode != "roadmap" and matches:
                return [node, *child_rows], checked, can_toggle
            return child_rows, checked, can_toggle

        for phase in phases:
            phase_id = phase["id"]
            if phase_filter is not None and phase_id != phase_filter:
                continue
            phase_key = f"p{phase_id}"
            phase_matches = query and query in phase["title"].casefold() and (
                status_filter == "All statuses" and priority_filter == "All priorities" and deadline_filter == DEADLINES[0]
            )
            nodes = []
            for task in by_parent[(phase_id, None)]:
                nodes.extend(visit(task, phase, phase_key, phase_matches)[0])
            if self.mode == "roadmap":
                if not (nodes or not active_filter or phase_matches):
                    continue
                self.tree.insert("", "end", iid=phase_key, text=phase["title"],
                                 values=("", "", "", phase["due_date"]),
                                 tags=("phase",), open=bool(active_filter or self.open_ids is None or phase_key in self.open_ids))
                self.rows[phase_key] = (None, False)
            for key, parent, task, group, status, due, available, checked in nodes:
                done = ("☑" if checked else "☐") if available else "—"
                values = (done, status, task["priority"], due)
                if self.mode == "roadmap":
                    self.tree.insert(parent, "end", iid=key, text=task["title"], values=values,
                                     tags=(task["priority"],),
                                     open=bool(active_filter or self.open_ids and key in self.open_ids))
                else:
                    self.tree.insert("", "end", iid=key, values=(task["title"], *values, group["title"]),
                                     tags=(task["priority"],))
                self.rows[key] = (checked, available)

        if selected in self.rows:
            self.tree.selection_set(selected)
            self.tree.focus(selected)
            self.tree.see(selected)
        self.update_details()

    def expand(self, opened):
        for key in self.rows:
            if self.tree.get_children(key):
                self.tree.item(key, open=opened)

    def current(self):
        selection = self.tree.selection()
        if not selection:
            return None, None
        key = selection[0]
        return key[0], int(key[1:])

    def update_details(self, _event=None):
        kind, identifier = self.current()
        if kind == "t" and identifier in self.tasks:
            task = self.tasks[identifier]
            priority = task["priority"]
            self.badge.configure(text=priority, text_color=PRIORITY_COLORS[priority])
            self.badge.grid()
            hints = [f"Task #{identifier}"]
            if task["recurring"]:
                hints.append("Repeats daily")
            if task["estimate_minutes"]:
                hints.append(f'{task["estimate_minutes"]} min planned')
            if task["description"]:
                hints.append(task["description"])
            text = " · ".join(hints)
        elif kind == "p" and identifier in self.phases:
            text = self.phases[identifier]["description"] or f"Phase #{identifier}"
        elif not self.rows:
            text = "No items match the current filters."
        else:
            text = "Select an item to edit it. Click its Done checkbox or press Space to update completion."
        if kind != "t":
            self.badge.grid_remove()
        self.details.configure(text=text)

    def toggle_click(self, event):
        check_column = "#1" if self.mode == "roadmap" else "#2"
        if self.tree.identify_region(event.x, event.y) == "cell" and self.tree.identify_column(event.x) == check_column:
            key = self.tree.identify_row(event.y)
            if key.startswith("t"):
                self.toggle(key)
                return "break"
        return None

    def double_click(self, event):
        if self.tree.identify_region(event.x, event.y) == "cell":
            check_column = "#1" if self.mode == "roadmap" else "#2"
            if self.tree.identify_column(event.x) != check_column and self.tree.identify_row(event.y):
                self.edit()

    def toggle_selected(self, _event):
        kind, identifier = self.current()
        if kind == "t":
            self.toggle(f"t{identifier}")
        return "break"

    def toggle(self, key):
        checked, available = self.rows[key]
        if available:
            self.app.action(lambda: self.store.set_completed(int(key[1:]), not checked,
                                                             self.selected_day), selection=key)

    def add_task(self):
        kind, identifier = self.current()
        phase, parent = None, None
        if kind == "p":
            phase = identifier
        elif kind == "t":
            task = self.tasks[identifier]
            phase = task["phase_id"]
            parent = identifier
            if task["recurring"] or task["parent_id"] and self.tasks[task["parent_id"]]["parent_id"]:
                parent = task["parent_id"]
        show_task_form(self.app, phase_id=phase, parent_id=parent,
                       day=self.selected_day if self.mode == "today" else "")

    def edit(self):
        kind, identifier = self.current()
        if kind == "t":
            show_task_form(self.app, self.tasks[identifier])
        elif kind == "p":
            show_phase_form(self.app, self.phases[identifier])

    def reorder(self, offset):
        kind, identifier = self.current()
        if kind:
            table_name = "phases" if kind == "p" else "tasks"
            self.app.action(lambda: self.store.reorder(table_name, identifier, offset),
                            selection=f"{kind}{identifier}")

    def duplicate(self):
        kind, identifier = self.current()
        if kind == "t":
            try:
                new = self.store.duplicate(identifier)
                self.refresh(selection=f"t{new}")
            except self.app.user_errors as error:
                self.app.alert(error)

    def delete(self):
        kind, identifier = self.current()
        if kind is None:
            return
        table_name = "phases" if kind == "p" else "tasks"
        title = (self.phases if kind == "p" else self.tasks)[identifier]["title"]
        affected = (
            {task["id"] for task in self.tasks.values() if task["phase_id"] == identifier} if kind == "p"
            else {task["id"] for task in self.store.subtree(identifier)}
        )
        child_count = len(affected) - int(kind == "t")
        prompt = f'Delete “{title}”?'
        if child_count:
            prompt += f" This also deletes its {child_count} child tasks."
        if messagebox.askyesno("Delete item", prompt, parent=self.app):
            def remove():
                if self.app.timer.task_id in affected:
                    self.app.timer.stop()
                if self.app.timer_task in affected:
                    self.app.timer_task = None
                self.store.delete(table_name, identifier)
                self.app.update_timer_bar()

            self.app.action(remove)

    def use_timer(self):
        kind, identifier = self.current()
        if kind == "t":
            self.app.assign_timer(identifier)
