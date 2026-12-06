"""Today, task lists, board, timeline, and archive."""
from datetime import date
from tkinter import messagebox

import customtkinter as ctk

from .agenda import SORTS, deadlines, instances, matches, sort_tasks, task_lists
from .dates_ui import DateField
from .progress import date_range, report
from .work import daily_target
from .store import PRIORITIES, STATUSES, iso
from .task_view import named_choices, show_occurrence_form, show_task_form
from .widgets import FIELD, MUTED, SUCCESS, WARNING, Form, button, card, color, label, option, readable_color, scrolling, search_entry, table

COLUMNS = (
    ("title", "Task", 200), ("check", "Done", 50), ("category", "Category", 112),
    ("due", "Deadline", 104), ("countdown", "Countdown", 150), ("priority", "Priority", 70),
    ("status", "Status", 105), ("scheduled", "Scheduled", 102), ("context", "Project / Roadmap", 150),
)

PROGRESS_SCOPES = {
    "Overall completion": None, "Total tasks": None, "Completed": ("Completed",),
    "Pending": ("Not Started", "On Hold"), "In progress": ("In Progress",),
}


def dashboard_rows(store, scope):
    if scope in PROGRESS_SCOPES:
        statuses = PROGRESS_SCOPES[scope]
        return [row for row in report(store, active=True)["units"]
                if statuses is None or row["status"] in statuses]
    if scope == "recent":
        return report(store, active=True)["recent"]
    return task_lists(store)[scope]


def task_key(row):
    return f't{row["id"]}' + (f':{row["occurrence"]}' if row.get("occurrence") else "")


def edit_task(app, row):
    if row.get("occurrence"):
        show_occurrence_form(app, row)
    else:
        show_task_form(app, app.store.row("tasks", row["id"]))


def delete_task(app, row):
    if row.get("occurrence"):
        if messagebox.askyesno("Skip occurrence", "Remove just this occurrence from the calendar?", parent=app):
            app.action(lambda: app.store.save_occurrence(row["id"], row["occurrence"], row | {"cancelled": True}))
        return
    children = len(app.store.subtree(row["id"])) - 1
    prompt = f'Delete “{row["title"]}”?' + (f" This deletes {children} child tasks." if children else "")
    if messagebox.askyesno("Delete task", prompt, parent=app):
        def remove():
            ids = {task["id"] for task in app.store.subtree(row["id"])}
            if app.timer.task_id in ids:
                app.timer.stop()
            if app.timer_task in ids:
                app.timer_task = None
            app.store.delete("tasks", row["id"])
            app.update_timer_bar()

        app.action(lambda: app.destructive(remove))


def toggle_task(app, row):
    app.complete_task(row["id"], row["status"] != "Completed", row.get("occurrence"), selection=task_key(row))


def reschedule(app, row, deadline=False, selected_date=None):
    field = "due_date" if deadline else "scheduled_date"

    def submit(values):
        new_due = values.get("due_date", "")
        if new_due and not row.get("occurrence"):
            task = app.store.row("tasks", row["id"])
            parent = app.store.row("tasks", task["parent_id"]) if task["parent_id"] else {}
            parent_due = parent.get("due_date", "")
            children = app.store.subtree(task["id"])[1:]
            if (parent_due and parent_due < new_due
                    or any(child["due_date"] > new_due for child in children)):
                if not messagebox.askyesno(
                    "Deadline order", "A child has a later deadline than its parent. Save these dates?",
                    parent=form,
                ):
                    raise ValueError("Review the deadline dates before saving.")
        if row.get("occurrence"):
            app.store.save_occurrence(row["id"], row["occurrence"], row | values)
        else:
            from .undo import read_branch

            task = app.store.row("tasks", row["id"])
            before = read_branch(app.store, task["id"])
            app.store.save_task(task["phase_id"], task["parent_id"], task | values, task["id"])
            app.remember_task_change(before, task["id"], "Task rescheduled.")
        app.refresh(task_key(row))

    form = Form(app, "Change deadline" if deadline else "Schedule work", submit)
    form.add(field, "Deadline" if deadline else "Work date", selected_date or row[field] or app.store.today().isoformat(),
             date_picker=True)
    if deadline:
        form.add("due_time", "Deadline time (HH:MM)", row["due_time"])


class TaskTable:
    def __init__(self, app, parent, *, hierarchy=False, multi=False):
        self.app = app
        self.hierarchy = hierarchy
        columns = (("#0", "Task / Group", 220), *COLUMNS[1:]) if hierarchy else COLUMNS
        self.frame, self.tree = table(parent, columns, tree=hierarchy, height=8)
        self.rows = {}
        if multi:
            self.tree.configure(selectmode="extended")
        self.tree.column("check", anchor="center")
        self.tree.bind("<Button-1>", self.clicked, add="+")
        self.tree.bind("<Double-1>", lambda _event: self.run(lambda row: edit_task(app, row)))
        self.tree.bind("<space>", self.check_selected)

    def current(self):
        selected = self.tree.selection()
        return self.rows.get(selected[0]) if selected else None

    def run(self, command):
        row = self.current()
        if row:
            command(row)

    def check_selected(self, _event=None):
        self.run(lambda row: toggle_task(self.app, row))
        return "break"

    def clicked(self, event):
        if self.tree.identify_column(event.x) == ("#1" if self.hierarchy else "#2"):
            row = self.rows.get(self.tree.identify_row(event.y))
            if row:
                toggle_task(self.app, row)
                return "break"
        return None

    def populate(self, rows, selection=None, *, keep_completed_in_place=False):
        selected = self.tree.selection()
        selection = selection or (selected[0] if selected else None)
        scroll = self.tree.yview()[0]
        self.rows = {}
        self.tree.delete(*self.tree.get_children())
        paint = deadlines(self.app.store)
        if self.hierarchy:
            groups = {}
            for row in rows:
                group_key = row["project"] or row["roadmap"] or row["category"] or "Independent tasks"
                if group_key not in groups:
                    key = f"g{len(groups)}"
                    self.tree.insert("", "end", iid=key, text=group_key, open=True)
                    groups[group_key] = key
            by_parent = {}
            for row in rows:
                by_parent.setdefault(row["parent_id"], []).append(row)
            present = {row["id"] for row in rows}

            def add_branch(row, parent):
                key = self.insert(row, paint, parent)
                for child in by_parent.get(row["id"], []):
                    add_branch(child, key)

            phase_nodes = {}
            for row in rows:
                if row["parent_id"] not in present:
                    group_key = row["project"] or row["roadmap"] or row["category"] or "Independent tasks"
                    parent = groups[group_key]
                    if row["phase_id"]:
                        key = (parent,row["phase_id"])
                        if key not in phase_nodes:
                            item = f'phase-{len(phase_nodes)}'
                            phase_nodes[key] = self.tree.insert(parent,"end",iid=item,text=row["phase"],open=True)
                        parent = phase_nodes[key]
                    add_branch(row, parent)
        else:
            for row in rows:
                self.insert(row, paint)
        if selection in self.rows:
            if keep_completed_in_place and self.rows[selection]["status"] == "Completed":
                self.tree.yview_moveto(scroll)
            else:
                self.tree.selection_set(selection)
                self.tree.focus(selection)
                self.tree.see(selection)

    def insert(self, row, paint, parent=""):
        deadline = paint(row)
        tag = f"d-{deadline.state}"
        self.tree.tag_configure(tag, foreground=color(SUCCESS) if row["status"] == "Completed"
                                else readable_color(deadline.color))
        key = task_key(row)
        self.rows[key] = row
        due = row["due_date"] + (f' {row["due_time"]}' if row["due_time"] else "")
        values = (
            "☑" if row["status"] == "Completed" else "☐",
            " ".join(s for s in (row["category_icon"], row["category"]) if s), due,
            deadline.text, row["priority"], row["status"], row["scheduled_date"], row["project"] or row["roadmap"] or "",
        )
        if self.hierarchy:
            self.tree.insert(parent, "end", iid=key, text=row["title"], values=values, tags=(tag,), open=True)
        else:
            self.tree.insert(parent, "end", iid=key, values=(row["title"], *values), tags=(tag,))
        return key


class PlannerView:
    def __init__(self, app, parent, mode, query="", *, dashboard_scope=None, groups=None):
        self.app = app
        self.parent = parent
        self.mode = mode
        self.store = app.store
        self.day = self.store.today().isoformat()
        self.groups = dict(groups or {})
        self.dashboard_scope = dashboard_scope
        self.include_muted = False
        self.table = None
        self.selected = None
        self.now_key = None
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(4, weight=1)
        top = app.line(parent, 0)
        self.search = search_entry(app, top, self.refresh, "Search tasks, tags, and notes…")
        self.search.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self.search.insert(0, query)
        self.sort = option(app, top, SORTS, width=94, command=self.refresh)
        self.sort.pack(side="left", padx=(0, 6))
        self.style = option(app, top, ("List", "Tree", "Kanban", "Timeline")
                            if mode == "All Tasks" and not dashboard_scope else ("List",),
                            width=93, command=self.refresh)
        self.style.pack(side="left", padx=(0, 6))
        button(app, top, "Filters", self.filters, width=65).pack(side="left")
        plan = app.line(parent, 2)
        if dashboard_scope:
            button(app, plan, "Back to dashboard", lambda: app.show("Dashboard"), width=130).pack(side="left")
        if mode in ("Today", "Today’s Tasks"):
            self.day_field = DateField(app, plan, self.day)
            self.day_field.pack(side="left", padx=(0, 5))
            button(app, plan, "Go", self.apply_day, width=35).pack(side="left", padx=(0, 4))
            button(app, plan, "Move up", lambda: self.move(-1), width=62).pack(side="left", padx=(0, 4))
            button(app, plan, "Move down", lambda: self.move(1), width=74).pack(side="left", padx=(0, 4))
            button(app, plan, "Backlog", lambda: app.show("All Tasks"), width=58).pack(side="left", padx=(0, 4))
        if mode in ("Archive", "Completed Tasks"):
            button(app, plan, "History & study sessions", self.history, width=140).pack(side="left")
        if mode == "All Tasks":
            button(app, plan, "Bulk actions", self.bulk, width=94).pack(side="left", padx=4)
            button(app, plan, "Move up", lambda: self.move(-1), width=62).pack(side="left", padx=(0, 4))
            button(app, plan, "Move down", lambda: self.move(1), width=74).pack(side="left", padx=(0, 4))
        self.summary = label(app, parent, "", kind="small", tone=MUTED, wraplength=650, justify="left")
        self.summary.grid(row=3, column=0, sticky="w", pady=(0, 5))
        self.slot = ctk.CTkFrame(parent, fg_color="transparent")
        self.slot.grid(row=4, column=0, sticky="nsew")
        self.slot.columnconfigure(0, weight=1)
        self.slot.rowconfigure(0, weight=1)
        self.action_panel = scrolling(parent)
        self.action_panel.configure(width=205, fg_color=FIELD)
        self.action_panel.grid(row=4, column=1, sticky="ns", padx=(10, 0))
        self.action_title = label(app, self.action_panel, "", kind="heading", wraplength=188, justify="left")
        self.action_title.grid(row=0, column=0, columnspan=2, sticky="w", padx=5, pady=(8, 4))
        self.action_status = label(app, self.action_panel, "", kind="small", wraplength=188, justify="left")
        self.action_status.grid(row=1, column=0, columnspan=2, sticky="w", padx=5, pady=(0, 6))
        self.action_panel.columnconfigure((0, 1), weight=1)
        self.task_actions = {}
        for index, (name, callback) in enumerate((
            ("Edit", lambda row: edit_task(app, row)),
            ("Done", lambda row: toggle_task(app, row)),
            ("Schedule", lambda row: reschedule(app, row)),
            ("Deadline", lambda row: reschedule(app, row, True)),
            ("Duplicate", self.duplicate),
            ("Archive" if mode != "Archive" else "Restore", self.archive),
            ("Delete", lambda row: delete_task(app, row)),
            ("Timer", lambda row: app.assign_timer(row["id"])),
            ("Edit series", self.edit_series),
        )):
            action = button(app, self.action_panel, name, lambda cb=callback: self.run(cb), width=91)
            action.grid(row=2 + index // 2, column=index % 2, padx=2, pady=2, sticky="ew")
            self.task_actions[name] = action
        self.refresh()

    def apply_day(self):
        try:
            self.day = iso(self.day_field.get(), "Planning date", required=True)
            self.refresh()
        except ValueError as error:
            self.app.alert(error)

    def use_today(self):
        self.day = self.store.today().isoformat()
        if hasattr(self, "day_field"):
            self.day_field.set(self.day)
        self.refresh()

    def filters(self):
        choices = {key: named_choices(self.store, name, "Any " + key) for key, name in
                   (("category", "categories"), ("project", "projects"), ("roadmap", "roadmaps"),
                    ("phase", "phases"))}

        def submit(values):
            date_range(values["first"], values["last"])
            self.groups = {**values, **{key: mapping[values[key]] for key, mapping in choices.items()}}
            self.refresh()

        form = Form(self.app, "Task filters", submit, "Apply")
        for key, mapping in choices.items():
            value = next((name for name, identifier in mapping.items() if identifier == self.groups.get(key)),
                         next(iter(mapping)))
            form.add(key, key.capitalize(), value, choices=mapping)
        for key, options in (("status", STATUSES), ("priority", PRIORITIES),
                             ("condition", ("Due today", "Tomorrow", "This week", "Next week", "Next 7 days", "Overdue",
                                            "No deadline", "Recurring", "Standalone", "Project-related", "High priority"))):
            form.add(key, key.capitalize(), self.groups.get(key, ""), choices=("", *options))
        form.add("first", "Deadline from", self.groups.get("first", ""), date_picker=True)
        form.add("last", "Deadline to", self.groups.get("last", ""), date_picker=True)

    def source(self):
        if self.dashboard_scope:
            return dashboard_rows(self.store, self.dashboard_scope)
        if self.mode in ("Today", "Today’s Tasks"):
            lists = task_lists(self.store, self.day)
            planned = lists["Today"]
            seen = {task_key(row) for row in planned}
            extras = [row for row in lists["Overdue"] + lists["High priority"] if task_key(row) not in seen]
            rows = {task_key(row): row for row in planned + extras}
            workload = sum(r["estimate_minutes"] for r in planned if r["status"] != "Completed")
            available = daily_target(self.store, self.day)
            needs = f" · Over daily target by {workload - available} min" if workload > available else ""
            self.summary.configure(text=(
                f'{len(planned)} scheduled or due · {sum(r["status"] == "Completed" for r in planned)} done'
                f' · {len(lists["Overdue"])} overdue · {len(lists["High priority"])} priority backlog'
                f' · {workload}/{available} min{needs}'
            ), text_color=WARNING if needs else MUTED)
            return rows.values()
        if self.mode == "Urgent Tasks":
            lists = task_lists(self.store)
            return [*lists["Overdue"], *lists["Critical"]]
        if self.mode in ("Upcoming", "Overdue"):
            return task_lists(self.store)[self.mode]
        if self.mode == "Completed Tasks":
            return [r for r in instances(self.store, history=True) if r["status"] == "Completed"]
        if self.mode == "Archive":
            return [r for r in instances(self.store, history=True, templates=True)
                    if r["archived"] and not r["occurrence"]]
        return list(instances(self.store, templates=True, include_muted=self.include_muted))

    def refresh(self, _choice=None, selection=None):
        previous = self.table.current() if self.table else self.selected
        chosen = selection or (task_key(previous) if previous else None)
        rows = sort_tasks((r for r in self.source() if matches(
            r, query=self.search.get().strip(), now=self.store.now(), **self.groups
        )), self.sort.get())
        today_view = self.mode in ("Today", "Today’s Tasks")
        if self.sort.get() == "Manual" and today_view:
            ranks = {f't{r["task_id"]}' + (f':{r["occurrence_date"]}' if r["occurrence_date"] else ""):
                     r["position"] for r in self.store.rows("SELECT * FROM day_order WHERE day=?", (self.day,))}
            rows.sort(key=lambda row: ranks.get(task_key(row), len(ranks)))
        if today_view:
            rows.sort(key=lambda row: row["status"] == "Completed")
        style = self.style.get()
        if not today_view:
            scope = "Recently completed" if self.dashboard_scope == "recent" else self.dashboard_scope
            summary = f"{len(rows)} tasks" if rows else "No tasks match this view."
            self.summary.configure(text=f"{scope} · {summary}" if scope else summary)
        if style in ("List", "Tree") and self.table and self.table.hierarchy == (style == "Tree"):
            self.table.populate(rows, chosen, keep_completed_in_place=today_view and selection is not None)
            self.update_action_panel()
            return
        for child in self.slot.winfo_children():
            child.destroy()
        self.table = None
        if style in ("List", "Tree"):
            self.table = TaskTable(self.app, self.slot, hierarchy=style == "Tree", multi=True)
            self.table.frame.grid(row=0, column=0, sticky="nsew")
            self.table.tree.bind("<<TreeviewSelect>>", self.update_action_panel, add="+")
            self.table.populate(rows, chosen, keep_completed_in_place=today_view and selection is not None)
        else:
            self.selected = next((row for row in rows if task_key(row) == chosen), None)
            self.render_cards(rows, style)
        self.update_action_panel()

    def update_action_panel(self, _event=None):
        row = self.table.current() if self.table else self.selected
        if not row:
            self.action_panel.grid_remove()
            return
        self.action_panel.grid()
        self.action_title.configure(text=row["title"])
        completed = row["status"] == "Completed"
        self.action_status.configure(text="✓ Done" if completed else row["status"],
                                     text_color=SUCCESS if completed else MUTED)
        self.task_actions["Done"].configure(text="Reopen" if completed else "Mark done")
        self.task_actions["Edit series"].configure(state="normal" if row["recurring"] else "disabled")

    def render_cards(self, rows, style):
        app = self.app
        scroll = app.scroll_page(self.slot)
        paint = deadlines(self.store)
        if style == "Kanban":
            columns = ("Not Started", "In Progress", "On Hold", "Completed")
            sections = [(status, [row for row in rows if row["status"] == status]) for status in columns]
        else:
            grouped = {}
            for row in sort_tasks(rows):
                grouped.setdefault(row["due_date"] or "No deadline", []).append(row)
            sections = list(grouped.items())
        for index, (title, entries) in enumerate(sections):
            column = index if style == "Kanban" else 0
            scroll.columnconfigure(column, weight=1, uniform="board")
            frame = card(scroll)
            frame.grid(row=0 if style == "Kanban" else index, column=column, sticky="nsew", padx=3, pady=3)
            label(app, frame, title, kind="heading").pack(anchor="w", padx=8, pady=6)
            for row in entries:
                deadline = paint(row)
                displayed = row["title"] if len(row["title"]) < 28 or style != "Kanban" else row["title"][:26] + "…"
                button(app, frame, displayed, lambda task=row: self.select_card(task), width=40).pack(fill="x", padx=5)
                label(app, frame, deadline.text, kind="small", tone=readable_color(deadline.color)).pack(anchor="w", padx=8)
                if style == "Kanban":
                    menu = option(app, frame, STATUSES, row["status"],
                                  command=lambda status, task=row: self.change_status(task, status), width=115)
                    menu.pack(anchor="w", padx=6, pady=(1, 6))

    def select_card(self, row):
        self.selected = row
        self.update_action_panel()

    def change_status(self, row, status):
        if row["recurring"] or len(self.store.subtree(row["id"])) > 1:
            if status in ("Completed", "In Progress"):
                self.app.action(lambda: self.store.set_completed(row["id"], status == "Completed"))
            else:
                self.app.notice("Set status on the individual subtasks.")
                self.refresh()
            return
        self.app.action(lambda: self.store.save_task(
            row["phase_id"], row["parent_id"], row | {"status": status}, row["id"]
        ))

    def run(self, callback):
        row = self.table.current() if self.table else self.selected
        if row:
            callback(row)

    def archive(self, row):
        from .undo import read_branch
        def change():
            before = read_branch(self.store, row["id"])
            self.store.archive_task(row["id"], self.mode != "Archive")
            self.app.remember_task_change(before, row["id"], "Task visibility updated.")
        self.app.action(change)

    def move(self, direction):
        def move_row(row):
            if self.mode == "All Tasks":
                self.store.reorder("tasks", row["id"], direction)
                self.sort.set("Manual")
                self.refresh(selection=task_key(row))
                return
            rows = list(self.table.rows.values())
            index = rows.index(row)
            target = index + direction
            if not 0 <= target < len(rows):
                return
            if (row["status"] == "Completed") != (rows[target]["status"] == "Completed"):
                return
            rows[index], rows[target] = rows[target], rows[index]
            with self.store.conn:
                self.store.conn.execute("DELETE FROM day_order WHERE day=?", (self.day,))
                self.store.conn.executemany("INSERT INTO day_order VALUES (?,?,?,?)", (
                    (self.day, item["id"], item["occurrence"], index) for index, item in enumerate(rows)
                ))
            self.sort.set("Manual")
            self.refresh(selection=task_key(row))

        self.app.action(lambda: self.run(move_row), refresh=False)

    def duplicate(self, row):
        self.app.action(lambda: self.store.duplicate(row["id"]), success="Task copied.")

    def bulk(self):
        if self.table is None:
            return
        rows = [self.table.rows[key] for key in self.table.tree.selection() if key in self.table.rows]
        if not rows:
            self.app.notice("Select tasks with Ctrl or Shift and try again.")
            return
        projects = named_choices(self.store, "projects", "Independent tasks")
        choices = ("Complete","Reopen","Archive","Reschedule work","Move to project")
        from .undo import read_branch, apply_change

        def submit(values):
            operation = values["operation"]
            selected = {row["id"] for row in rows}
            changes = []
            errors = []
            for row in rows:
                if row["parent_id"] in selected and not row["occurrence"]:
                    continue
                try:
                    task = self.store.row("tasks", row["id"])
                    identifier = task["id"]
                    before = read_branch(self.store,identifier)
                    if operation in ("Complete","Reopen"):
                        self.store.set_completed(identifier,operation=="Complete",row["occurrence"] or None)
                    elif operation == "Archive":
                        self.store.archive_task(identifier)
                    elif operation == "Reschedule work" and row["occurrence"]:
                        self.store.save_occurrence(identifier,row["occurrence"],row | {"scheduled_date":values["day"]})
                    elif operation == "Reschedule work":
                        self.store.save_task(task["phase_id"],task["parent_id"],
                                             task | {"scheduled_date":iso(values["day"],required=True)},identifier)
                    else:
                        self.store.save_task(None,None,task | {"project_id":projects[values["project"]],
                                                               "roadmap_id":None},identifier)
                    changes.append((before, read_branch(self.store,identifier)))
                except self.app.user_errors as error:
                    errors.append(f'{row["title"]}: {error}')
            if changes:
                def restore(reverse):
                    for original, updated in reversed(changes) if reverse else changes:
                        apply_change(self.store,updated if reverse else original,original if reverse else updated)
                    self.app.refresh()
                self.app.remember(lambda:restore(True),lambda:restore(False),f"{len(changes)} tasks updated.")
            self.app.refresh()
            if errors:
                raise ValueError("\n".join(errors[:4]))

        form = Form(self.app, f"Bulk update · {len(rows)} selected", submit)
        form.add("operation","Action",choices=choices)
        form.add("day","Work date for rescheduling",date_picker=True)
        form.add("project","Destination for moving",choices=projects)

    def edit_series(self, row):
        show_task_form(self.app, self.store.row("tasks", row["id"]))

    def history(self):
        form = Form(self.app, "Completion and study history", lambda _values: None, "Close")
        task = self.table.current() if self.table else None
        suffix, args = (" WHERE task_id=?", (task["id"],)) if task else ("", ())
        history = self.store.rows("SELECT * FROM completion_history" + suffix + " ORDER BY id DESC", args)
        sessions = self.store.rows("SELECT * FROM study_sessions" + suffix + " ORDER BY day DESC,id DESC", args)
        for row in history:
            label(self.app, form.body, f'{row["recorded_at"][:16]} · {row["event"]} · {row["title"]}',
                  wraplength=520, justify="left").pack(anchor="w", pady=2)
        label(self.app, form.body, "Study sessions", kind="heading").pack(anchor="w", pady=(12, 2))
        for row in sessions:
            label(self.app, form.body, f'{row["day"]} · {row["seconds"] / 60:.1f} min · {row["category"]}').pack(anchor="w")
        if not history and not sessions:
            label(self.app, form.body, "No history for this selection.", tone=MUTED).pack(anchor="w")
