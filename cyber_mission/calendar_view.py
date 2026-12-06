"""Interactive month, week and agenda views."""
import calendar
from datetime import date

import customtkinter as ctk

from .agenda import calendar_items, deadlines
from .visibility import planned_blocks
from .dates_ui import shift_month
from .planner_view import TaskTable, delete_task, edit_task, reschedule, toggle_task
from .store import DAY, duration
from .planning import clock
from .task_view import show_task_form
from .widgets import ACCENT, FIELD, MUTED, Form, button, card, entry, label, option, readable_color


def create_for_date(app, day):
    return show_task_form(app, day=day)


def month_grid(app, parent, day, buckets, sessions, select, *, compact=False, weekly=False):
    paint = deadlines(app.store)
    targets = {}
    weeks = calendar.Calendar().monthdatescalendar(day.year, day.month)
    if weekly:
        monday = day - day.weekday() * DAY
        weeks = [[monday + index * DAY for index in range(7)]]
    for col, name in enumerate(("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")):
        parent.columnconfigure(col, weight=1, uniform="dates")
        label(app, parent, name, kind="small", tone=MUTED).grid(row=0, column=col)
    for row, week in enumerate(weeks, 1):
        for col, item in enumerate(week):
            value = item.isoformat()
            tasks = buckets.get(value, [])
            task = next((r for r in tasks if r["due_date"] == value and r["status"] != "Completed"),
                        next(iter(tasks), None))
            if compact:
                text = f"{item.day}" + (" •" if tasks else "")
            else:
                text = str(item.day)
                due = sum(r["due_date"] == value for r in tasks)
                work = sum(r["scheduled_date"] == value for r in tasks)
                if due:
                    text += f"  D{due}"
                if work:
                    text += f"  W{work}"
                if tasks and not (due or work):
                    text += f"  ·{len(tasks)}"
                if sessions.get(value):
                    text += f"  ＋{len(sessions[value])}"
            widget = button(app, parent, text, lambda chosen=item: select(chosen),
                            primary=item == day, width=28 if compact else 42)
            if item != day:
                if task:
                    widget.configure(text_color=readable_color(paint(task).color))
                elif item.month != day.month and not weekly:
                    widget.configure(text_color=MUTED)
            widget.grid(row=row, column=col, padx=1, pady=1, sticky="ew")
            targets[widget] = item
    return targets


class CalendarView:
    def __init__(self, app, parent, selected=None):
        self.app = app
        self.parent = parent
        self.day = selected or app.store.today()
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(3, weight=1)
        bar = app.line(parent, 0)
        button(app, bar, "‹", lambda: self.move(-1), width=36).pack(side="left", padx=(0, 3))
        button(app, bar, "›", lambda: self.move(1), width=36).pack(side="left", padx=(0, 6))
        button(app, bar, "Today", lambda: self.select(app.store.today()), width=57).pack(side="left", padx=(0, 6))
        self.month = option(app, bar, tuple(calendar.month_name)[1:], width=108, command=self.jump)
        self.month.pack(side="left", padx=(0, 4))
        self.year = entry(app, bar, self.day.year, width=68)
        self.year.pack(side="left", padx=(0, 4))
        self.year.bind("<Return>", lambda _event: self.jump())
        button(app, bar, "Go", self.jump, width=40).pack(side="left", padx=(0, 6))
        self.mode = option(app, bar, ("Month", "Week", "Agenda", "Daily agenda"), command=self.refresh, width=84)
        self.mode.pack(side="left", padx=(0,4))
        self.drag_type = option(app, bar, ("Drag work date","Drag deadline"), width=105)
        self.drag_type.pack(side="left", padx=(0,4))
        self.completed = ctk.CTkCheckBox(bar,text="Completed",height=24,width=73,
                                       font=app.fonts["small"],command=self.refresh)
        self.completed.select()
        self.completed.pack(side="left")
        self.targets={}
        self.dragged=None
        self.grid = card(parent)
        self.grid.grid(row=1, column=0, sticky="ew", pady=(0, 6))
        actions = app.line(parent, 2)
        self.heading = label(app, actions, "", kind="small", tone=ACCENT)
        self.heading.pack(side="left", padx=(0, 6))
        for title, action, width in (
            ("Add task", self.add_task, 64), ("Study", self.study_form, 50),
            ("Details", lambda: self.tasks.run(lambda row: edit_task(app, row)), 57),
            ("Deadline", lambda: self.tasks.run(lambda row: reschedule(app, row, True)), 63),
            ("Done", lambda: self.tasks.run(lambda row: toggle_task(app, row)), 50),
            ("Timer", lambda: self.tasks.run(lambda row: app.assign_timer(row["id"])), 48),
            ("Delete", lambda: self.tasks.run(lambda row: delete_task(app, row)), 52),
        ):
            button(app, actions, title, action, primary=title == "Add task", width=width).pack(side="left", padx=(0, 4))
        self.tasks = TaskTable(app, parent)
        self.tasks.frame.grid(row=3, column=0, sticky="nsew")
        self.tasks.tree.bind("<ButtonPress-1>", self.begin_drag, add="+")
        self.tasks.tree.bind("<ButtonRelease-1>", self.finish_drag, add="+")
        self.study = app.line(parent, 4)
        self.refresh()

    def begin_drag(self,event):
        if self.tasks.tree.identify_column(event.x) != "#2":
            self.dragged = self.tasks.rows.get(self.tasks.tree.identify_row(event.y))

    def finish_drag(self,event):
        row,self.dragged = self.dragged,None
        if row is None:
            return
        for widget,day in self.targets.items():
            x,y=widget.winfo_rootx(),widget.winfo_rooty()
            if x<=event.x_root<x+widget.winfo_width() and y<=event.y_root<y+widget.winfo_height():
                reschedule(self.app,row,self.drag_type.get()=="Drag deadline",selected_date=day.isoformat())
                return

    def add_task(self):
        return create_for_date(self.app, self.day.isoformat())

    def select(self, selected):
        self.day = selected
        self.refresh()

    def move(self, offset):
        if self.mode.get() == "Week":
            self.select(self.day + offset * 7 * DAY)
        else:
            self.select(shift_month(self.day, offset))

    def jump(self, _month=None):
        try:
            month = list(calendar.month_name).index(self.month.get())
            year = duration(self.year.get(), "Year", 1900, 9998)
            self.select(date(year, month, min(self.day.day, calendar.monthrange(year, month)[1])))
        except ValueError as error:
            self.app.alert(error)

    def refresh(self, _choice=None, selection=None):
        self.month.set(calendar.month_name[self.day.month])
        self.year.delete(0, "end")
        self.year.insert(0, str(self.day.year))
        mode = self.mode.get()
        weeks = calendar.Calendar().monthdatescalendar(self.day.year, self.day.month)
        first, last = weeks[0][0], weeks[-1][-1]
        if mode == "Week":
            first = self.day - self.day.weekday() * DAY
            last = first + 6 * DAY
        buckets = calendar_items(self.app.store, first.isoformat(), last.isoformat())
        if not self.completed.get():
            buckets = {day:[row for row in rows if row["status"]!="Completed"] for day,rows in buckets.items()}
        self.targets = {}
        sessions = {}
        for row in planned_blocks(self.app.store, first.isoformat(), last.isoformat()):
            sessions.setdefault(row["day"], []).append(row)
        for child in self.grid.winfo_children():
            child.destroy()
        for child in self.study.winfo_children():
            child.destroy()
        if mode in ("Agenda", "Daily agenda"):
            self.grid.grid_remove()
            visible = {f'{task["id"]}:{task["occurrence"]}': task
                       for day in sorted(buckets) for task in buckets[day]}
            rows = list(visible.values())
            self.heading.configure(text=self.day.strftime("%b %Y"))
            study = [row for group in sessions.values() for row in group]
            if mode == "Daily agenda":
                rows = buckets.get(self.day.isoformat(), [])
                study = sessions.get(self.day.isoformat(), [])
                self.heading.configure(text=self.day.strftime("%a, %d %b"))
        else:
            self.grid.grid()
            self.targets = month_grid(self.app, self.grid, self.day, buckets, sessions, self.select, weekly=mode == "Week")
            rows = buckets.get(self.day.isoformat(), [])
            self.heading.configure(text=self.day.strftime("%a, %d %b"))
            study = sessions.get(self.day.isoformat(), [])
        self.tasks.populate(rows, selection)
        if study:
            options = {f'{r["day"]} · {r["clock"] or "Any time"} · {r["title"]} · {r["minutes"]} min · #{r["id"]}': r
                       for r in study}
            picker = option(self.app, self.study, options, width=230)
            picker.pack(side="left", padx=(0, 4))
            button(self.app, self.study, "Edit study session",
                   lambda: self.study_form(options[picker.get()]), width=120).pack(side="left")

    def study_form(self, existing=None):
        store = self.app.store
        existing = existing or {}
        selected = self.tasks.current()
        task_id = existing.get("task_id", selected["id"] if selected else None)

        def submit(values):
            from .store import iso

            title = values["title"].strip()
            if not title:
                raise ValueError("Enter a study session title.")
            data = dict(title=title, task_id=task_id, day=iso(values["day"], required=True),
                        clock=clock(values["clock"]), minutes=duration(values["minutes"], "Minutes", 1, 1440))
            with store.conn:
                if existing:
                    store._update("planned_study", existing["id"], data)
                else:
                    store._insert("planned_study", data)
            self.refresh()

        form = Form(self.app, "Schedule study", submit)
        form.add("title", "Session title", existing.get("title", selected["title"] if selected else ""))
        form.add("day", "Date", existing.get("day", self.day.isoformat()), date_picker=True)
        form.add("clock", "Time (HH:MM)", existing.get("clock", ""))
        form.add("minutes", "Minutes", existing.get("minutes", 25))
        if existing:
            def remove():
                from tkinter import messagebox

                if messagebox.askyesno("Remove session", "Delete this planned study session?", parent=form):
                    with store.conn:
                        store.conn.execute("DELETE FROM planned_study WHERE id=?", (existing["id"],))
                    form.destroy()
                    self.refresh()

            button(self.app, form.body, "Delete planned session", remove).pack(anchor="w", pady=6)
