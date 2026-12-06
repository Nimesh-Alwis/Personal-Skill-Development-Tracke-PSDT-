"""Roadmap tree and task lists share editing, filters, and completion controls."""

from collections import defaultdict
from datetime import date
from tkinter import messagebox

import customtkinter as ctk

from .store import DAY, PRIORITIES, STATUSES, TASK_FIELDS, PLANNING_FIELDS, iso, schedule
from .planning import RULES, occurrence_dates
from .agenda import deadlines
from .visibility import hidden_ids, hidden_phase_ids
from .widgets import FIELD, PRIORITY_COLORS, SUCCESS, MUTED, Form, button, color, entry, label, option, readable_color, search_entry, table

DEADLINES = ("Any deadline", "Overdue", "Due today", "Next 7 days", "No deadline")
DATE_FIELDS = (("start_date", "Start date (YYYY-MM-DD)"), ("due_date", "Due date (YYYY-MM-DD)"))


def show_phase_form(app, phase=None, roadmap_id=None, project_id=None):
    phase = phase or {}

    def submit(values):
        identifier = app.store.save_phase(dict(values, roadmap_id=roadmap_id, project_id=project_id), phase.get("id"))
        app.refresh(f"p{identifier}")

    form = Form(app, "Edit phase" if phase else "New phase", submit)
    form.add("title", "Phase title", phase.get("title", ""))
    form.add("description", "Description", phase.get("description", ""), multiline=True)
    form.add("notes", "Notes", phase.get("notes", ""), multiline=True)
    form.add("estimate_minutes", "Estimated minutes", phase.get("estimate_minutes", 0))
    for key, caption in DATE_FIELDS:
        form.add(key, caption, phase.get(key, ""), date_picker=True)


def named_choices(store, table_name, empty, current=None):
    clause = " WHERE archived=0 OR id=?" if table_name == "categories" else ""
    rows = store.rows(f"SELECT id,title FROM {table_name}{clause} ORDER BY title",
                      (current,) if clause else ())
    return {empty: None, **{f'{row["title"]} · #{row["id"]}': row["id"] for row in rows}}


def selected_choice(choices, identifier):
    return next((name for name, value in choices.items() if value == identifier), next(iter(choices)))


def show_task_form(app, task=None, phase_id=None, parent_id=None, day="", *, quick=False,
                   project_id=None, roadmap_id=None, category_id=None):
    task = task or {}
    phases, tasks = app.store.tree()
    phase_id = task.get("phase_id", phase_id)
    parent_id = task.get("parent_id", parent_id)
    by_id = {item["id"]: item for item in tasks}
    phase_by_id = {phase["id"]: phase for phase in phases}
    parent = by_id.get(parent_id, {})
    roadmap_id = task.get("roadmap_id", roadmap_id or phase_by_id.get(phase_id, {}).get("roadmap_id"))
    project_id = task.get("project_id", project_id or parent.get("project_id"))
    default_category = app.store.settings().get("default_category")
    preferred = int(default_category) if default_category and default_category.isdecimal() else None
    category_id = task.get("category_id", category_id or parent.get("category_id") or preferred)
    categories = named_choices(app.store, "categories", "No category", category_id)
    roadmaps = named_choices(app.store, "roadmaps", "No roadmap")
    projects = named_choices(app.store, "projects", "No project")
    phase_choices, parents = {}, {}
    branch = app.store.subtree(task["id"]) if task else []
    locked = {item["id"] for item in branch}
    has_children = len(branch) > 1

    def submit(values):
        values["category_id"] = categories[values.pop("category")]
        values["roadmap_id"] = roadmaps[values.pop("roadmap")] if not quick else None
        values["project_id"] = projects[values.pop("project")]
        new_phase = phase_choices[values.pop("phase")] if not quick else None
        new_parent = parents[values.pop("parent")] if not quick else None
        if not has_children and "repeat" in values:
            chosen = values.pop("repeat")
            parameter = values.pop("repeat_parameter", "").strip()
            values["recurring"] = chosen != "None"
            values["recurrence_rule"] = (
                "Days:" + parameter.replace(" ", "") if chosen == "Selected weekdays"
                else "Every:" + parameter if chosen == "Every N days"
                else chosen if values["recurring"] else ""
            )
        if not quick:
            values["new_subtasks"] = [title.strip() for title in values.pop("subtasks").splitlines() if title.strip()]
        deadline = values.get("due_date", "")
        if deadline:
            later_than_parent = new_parent and by_id[new_parent]["due_date"] and deadline > by_id[new_parent]["due_date"]
            earlier_than_children = any(item["due_date"] > deadline for item in branch[1:])
            if (later_than_parent or earlier_than_children) and not messagebox.askyesno(
                "Deadline order", "A child has a later deadline than its parent. Save these dates?", parent=form
            ):
                raise ValueError("Review the deadline dates before saving.")
        from .undo import read_branch

        before = read_branch(app.store, task["id"]) if task else None
        identifier = app.store.save_task(new_phase, new_parent, dict(task, **values), task.get("id"))
        if before is not None:
            app.remember_task_change(before, identifier, "Task updated.")
        app.refresh(f"t{identifier}")

    def update_parents(_choice=None, preset=None):
        parents.clear()
        parents["No parent"] = None
        selected_phase = phase_choices[phase_menu.get()]
        selected_project = projects[project_menu.get()]
        selected_roadmap = roadmaps[roadmap_menu.get()]
        for item in tasks:
            if (item["phase_id"] != selected_phase or item["recurring"] or item["archived"]
                    or item["id"] in locked):
                continue
            if not selected_phase and (item["project_id"], item["roadmap_id"]) != (selected_project, selected_roadmap):
                continue
            ancestor = by_id.get(item["parent_id"])
            if ancestor and ancestor["parent_id"] is not None:
                continue
            path = f'{ancestor["title"]} / ' if ancestor else ""
            parents[f'{path}{item["title"]} · #{item["id"]}'] = item["id"]
        parent_menu.configure(values=list(parents))
        parent_menu.set(selected_choice(parents, preset))

    def update_phases(_choice=None, preset=None):
        phase_choices.clear()
        phase_choices["No phase"] = None
        chosen = roadmaps[roadmap_menu.get()]
        for phase in phases:
            if phase["roadmap_id"] == chosen and (
                chosen is not None or phase["project_id"] == projects[project_menu.get()]
            ):
                phase_choices[f'{phase["title"]} · #{phase["id"]}'] = phase["id"]
        phase_menu.configure(values=list(phase_choices))
        phase_menu.set(selected_choice(phase_choices, preset))
        update_parents(preset=parent_id if preset == phase_id else None)

    form = Form(app, "Task details" if task else "Quick add task" if quick else "New task", submit)
    form.add("title", "Task title", task.get("title", ""))
    if task:
        paint = deadlines(app.store)(task)
        indicator = label(app, form.body, paint.text, tone=readable_color(paint.color), kind="heading")
        indicator.pack(anchor="w", pady=4)
        job = None

        def update_countdown():
            nonlocal job
            paint = deadlines(app.store)(task)
            indicator.configure(text=paint.text, text_color=readable_color(paint.color))
            job = form.after(15000, update_countdown)

        def cancel_countdown(event):
            if event.widget == form and job is not None:
                form.after_cancel(job)

        update_countdown()
        form.bind("<Destroy>", cancel_countdown, add="+")
    if quick:
        visible = set(form.body.winfo_children())
        toggle = button(app, form.body, "More options", lambda: None, width=100)
        toggle.pack(anchor="w", pady=8)
        visible.add(toggle)
        form.add("due_date", "Deadline", day, date_picker=True)
        form.add("project", "Project", selected_choice(projects, project_id), choices=projects)
        form.add("category", "Category", selected_choice(categories, category_id), choices=categories)
        form.add("estimate_minutes", "Estimated minutes", 0)
        form.add("priority", "Priority", app.store.settings()["default_priority"], choices=PRIORITIES)
        form.add("repeat", "Repeat", "None", choices=RULES)
        form.add("repeat_parameter", "Selected weekdays (0–6) or day interval")
        optional = [(widget, widget.pack_info()) for widget in form.body.winfo_children() if widget not in visible]
        for widget, _ in optional:
            widget.pack_forget()
        shown = False

        def reveal():
            nonlocal shown
            shown = not shown
            toggle.configure(text="Hide options" if shown else "More options")
            for widget, layout in optional:
                if shown:
                    widget.pack(**{k: v for k,v in layout.items() if k != "in"})
                else:
                    widget.pack_forget()

        toggle.configure(command=reveal)
        if day:
            reveal()
        form.inputs["title"].bind("<Return>", lambda _event: form.save())
        return form
    form.add("due_date", "Deadline", task.get("due_date", day), date_picker=True)
    form.add("priority", "Priority", task.get("priority", app.store.settings()["default_priority"]), choices=PRIORITIES)
    form.add("category", "Category", selected_choice(categories, category_id), choices=categories)
    form.add("description", "Description", task.get("description", ""), multiline=True)
    project_menu = form.add("project", "Project", selected_choice(projects, project_id),
                            choices=projects, command=update_phases)
    roadmap_menu = form.add("roadmap", "Roadmap", selected_choice(roadmaps, roadmap_id),
                            choices=roadmaps, command=update_phases)
    phase_menu = form.add("phase", "Phase", "No phase", choices=("No phase",), command=update_parents)
    parent_menu = form.add("parent", "Parent task", "No parent", choices=("No parent",))
    update_phases(preset=phase_id)
    update_parents(preset=parent_id)
    if not has_children:
        form.add("status", "Status", task.get("status", "Not Started"), choices=STATUSES)
        rule = task.get("recurrence_rule") or ("Daily" if task.get("recurring") else "None")
        shown = "Selected weekdays" if rule.startswith("Days:") else "Every N days" if rule.startswith("Every:") else rule
        form.add("repeat", "Repeat", shown, choices=RULES)
        form.add("repeat_parameter", "Weekdays (0=Mon … 6=Sun) or interval in days",
                 rule.split(":", 1)[1] if ":" in rule else "")
        form.add("repeat_until", "Repeat until (optional)", task.get("repeat_until", ""), date_picker=True)
        form.add("completed_on", "Completion date (optional)", task.get("completed_on", ""), date_picker=True)
    form.add("start_date", "Start date", task.get("start_date", ""), date_picker=True)
    form.add("scheduled_date", "Scheduled work date", task.get("scheduled_date", ""), date_picker=True)
    form.add("due_time", "Deadline time (HH:MM, optional)", task.get("due_time", ""))
    form.add("daily_priority", "Flag for daily planning", task.get("daily_priority", 0), check=True)
    for key, caption in (
        ("estimate_minutes", "Estimated time (minutes)"), ("actual_minutes", "Manually logged study (minutes)"),
        ("actual_on", "Manually logged study date"), ("tags", "Tags (comma separated)"),
    ):
        form.add(key, caption, task.get(key, TASK_FIELDS[key]), date_picker=key == "actual_on")
    if task:
        seconds = app.store.conn.execute(
            "SELECT COALESCE(SUM(seconds), 0) FROM study_sessions WHERE task_id=?", (task["id"],)
        ).fetchone()[0]
        label(app, form.body, f"Study timer total: {seconds // 60} min", tone=MUTED).pack(anchor="w")
    form.add("notes", "Notes", task.get("notes", ""), multiline=True)
    form.add("resources", "Resource links", task.get("resources", ""), multiline=True)
    form.add("subtasks", "Add subtasks (one title per line)", "", multiline=True)
    from .reminders import reminder_text

    form.add("reminder_text", "Reminders (one per line, e.g. 7 @ 09:00 or 2026-12-19 09:00)",
             reminder_text(app.store, task.get("id")), multiline=True)
    return form


def show_occurrence_form(app, row):
    def submit(values):
        app.store.save_occurrence(row["id"], row["occurrence"], values)
        app.refresh()

    form = Form(app, f'Occurrence · {row["occurrence"]}', submit)
    form.add("title", "Task title", row["title"])
    form.add("scheduled_date", "Scheduled work date", row["scheduled_date"], date_picker=True)
    form.add("due_date", "Deadline", row["due_date"], date_picker=True)
    form.add("due_time", "Deadline time (HH:MM)", row["due_time"])
    form.add("cancelled", "Skip this occurrence", check=True)
    def future():
        form.destroy()
        from .series import split_series

        task=app.store.row("tasks",row["id"])
        phase=app.store.row("phases",task["phase_id"]) if task["phase_id"] else None
        _,last=schedule(task,phase,app.store.settings())
        def submit(values):
            target=split_series(app.store,task["id"],row["occurrence"],values)
            app.refresh(f"t{target}:{row['occurrence']}")
            app.notice("Future occurrences updated.")
        edit=Form(app,"Edit this and future occurrences",submit)
        edit.add("title","Task title",task["title"])
        edit.add("recurrence_rule","Repeat rule (Daily, Weekdays, Weekly, Monthly, Days:0,2, Every:3)",
                 task["recurrence_rule"] or "Daily")
        edit.add("repeat_until","Repeat until",last,date_picker=True)
        edit.add("due_time","Deadline time (HH:MM)",task["due_time"])

    button(app,form.body,"Edit this and future occurrences",future,width=185).pack(anchor="w",pady=6)
    return form


class TaskView:
    def __init__(self, app, parent, mode):
        self.app = app
        self.store = app.store
        self.mode = mode
        self.roadmap_id = None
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
            button(app, actions, "Add phase", lambda: show_phase_form(app, roadmap_id=self.roadmap_id)).pack(side="left", padx=(0, 6))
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
            ("due", "Due date", 100), ("countdown", "Countdown", 145),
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
        if self.mode == "roadmap":
            phases = [phase for phase in phases if self.roadmap_id is None or phase["roadmap_id"] == self.roadmap_id]
        hidden = hidden_ids(self.store)
        tasks = [task for task in tasks if not task["archived"] and task["id"] not in hidden]
        hidden_phases = hidden_phase_ids(self.store)
        phases = [phase for phase in phases if phase["id"] not in hidden_phases]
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
        overrides = self.store.occurrence_edits()
        paint = deadlines(self.store)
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
                edit = overrides[identifier].get(self.selected_day, {})
                day_available = bool(list(occurrence_dates(
                    task, start, finish, self.selected_day, self.selected_day
                )) or self.selected_day in dates) and not edit.get("cancelled")
                due = (edit.get("due_date") or self.selected_day) if day_available else finish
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
                                 values=("", "", "", phase["due_date"], paint(phase | dict(due_time="", status="Not Started")).text),
                                 tags=("phase",), open=bool(active_filter or self.open_ids is None or phase_key in self.open_ids))
                self.rows[phase_key] = (None, False)
            for key, parent, task, group, status, due, available, checked in nodes:
                done = ("☑" if checked else "☐") if available else "—"
                countdown = paint(task | dict(due_date=due, status=status))
                tag = f"deadline-{countdown.state}"
                self.tree.tag_configure(tag, foreground=readable_color(countdown.color))
                values = (done, status, task["priority"], due, countdown.text)
                if self.mode == "roadmap":
                    self.tree.insert(parent, "end", iid=key, text=task["title"], values=values,
                                     tags=(tag,),
                                     open=bool(active_filter or self.open_ids and key in self.open_ids))
                else:
                    self.tree.insert("", "end", iid=key, values=(task["title"], *values, group["title"]),
                                     tags=(tag,))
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
            self.app.complete_task(int(key[1:]), not checked, self.selected_day, selection=key)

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
        show_task_form(self.app, phase_id=phase, parent_id=parent, roadmap_id=self.roadmap_id,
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

            self.app.action(lambda: self.app.destructive(remove))

    def use_timer(self):
        kind, identifier = self.current()
        if kind == "t":
            self.app.assign_timer(identifier)
