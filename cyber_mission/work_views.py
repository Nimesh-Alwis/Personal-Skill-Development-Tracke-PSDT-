"""Focus, time entries, work capacity, habits and daily review pages."""
import csv
from collections import Counter
from datetime import date, datetime, timedelta
from tkinter import messagebox

import customtkinter as ctk

from .agenda import deadlines, instances, task_lists
from .dates_ui import DateField
from .overview import chart, metric, categories
from .planner_view import reschedule
from .store import duration, iso
from .task_view import named_choices, selected_choice, show_task_form
from .widgets import ACCENT, MUTED, Form, button, card, label, option, table
from .work import WEEKDAYS, daily_target, fmt_minutes, save_manual, save_week, set_override, time_totals, week_target


def capacity_dialog(app):
    store = app.store
    week = {r["weekday"]: r["minutes"] for r in store.rows("SELECT * FROM weekly_capacity")}
    default = int(store.settings()["daily_target"])

    def submit(values):
        save_week(store, [values[str(index)] for index in range(7)])
        app.refresh()

    form = Form(app, "Weekly work capacity", submit)
    for index, name in enumerate(WEEKDAYS):
        minutes = week.get(index, default)
        form.add(str(index), name + " (hours:minutes or minutes)", f"{minutes // 60}:{minutes % 60:02d}")
    button(app, form.body, "Date override", lambda: (form.destroy(), override_dialog(app)), width=108).pack(anchor="w", pady=5)
    def reset():
        with store.conn:
            store.conn.execute("DELETE FROM weekly_capacity")
        form.destroy()
        app.refresh()
    def copy():
        monday = store.today() - timedelta(days=store.today().weekday())
        with store.conn:
            store.conn.executemany("INSERT OR REPLACE INTO capacity_overrides VALUES(?,?)", (
                ((monday + timedelta(days=i + 7)).isoformat(), daily_target(store, monday + timedelta(days=i)))
                for i in range(7)
            ))
        form.destroy()
        app.notice("This week's targets copied to next week.")
        app.refresh()
    button(app, form.body, "Copy this week to next week", copy, width=145).pack(anchor="w", pady=5)
    button(app, form.body, "Reset weekday targets", reset, width=135).pack(anchor="w", pady=5)


def override_dialog(app, selected=None):
    day = selected or app.store.today().isoformat()
    current = app.store.conn.execute("SELECT minutes FROM capacity_overrides WHERE day=?", (day,)).fetchone()
    def submit(values):
        set_override(app.store, values["day"], values["minutes"] or None)
        app.refresh()
    form = Form(app, "Work target for one date", submit)
    form.add("day", "Date", day, date_picker=True)
    form.add("minutes", "Hours:minutes or minutes (blank uses weekly target)", current[0] if current else "")


class FocusView:
    def __init__(self, app, parent):
        self.app = app
        self.body = app.scroll_page(parent)
        self.body.columnconfigure(0, weight=1)
        self.selected = app.timer_task
        self.refresh()

    def refresh(self, **_ignored):
        app = self.app
        for child in self.body.winfo_children():
            child.destroy()
        today = task_lists(app.store)["Today"]
        eligible = [row for row in today if row["status"] != "Completed"]
        choices = {"General work": None}
        for row in eligible + task_lists(app.store)["Active"]:
            if row["id"] not in choices.values():
                choices[f'{row["title"]} · #{row["id"]}'] = row["id"]
        self.selected = app.timer.task_id or app.timer_task or self.selected
        if self.selected not in choices.values():
            self.selected = None
        area = card(self.body)
        area.grid(row=0, column=0, sticky="ew", padx=6, pady=8)
        label(app, area, "Focus session", kind="heading").pack(anchor="w", padx=16, pady=(12, 5))
        selected = option(app, area, choices, selected_choice(choices, self.selected),
                          command=lambda name: self.pick(choices[name]), width=260)
        selected.pack(anchor="w", padx=16)
        self.counter = label(app, area, "00:00", kind="clock", tone=ACCENT)
        self.counter.pack(anchor="w", padx=16, pady=8)
        self.progress = ctk.CTkProgressBar(area)
        self.progress.pack(fill="x", padx=16)
        controls = ctk.CTkFrame(area, fg_color="transparent")
        controls.pack(fill="x", padx=10, pady=10)
        presets = {"Stopwatch": 0, "25 minutes": 25, "50 minutes": 50, "90 minutes": 90, "Custom": None}
        self.preset = option(app, controls, presets, width=108)
        self.preset.pack(side="left", padx=4)
        for title, call in (
            ("Start", lambda: self.start(presets[self.preset.get()])),
            ("Pause / resume", self.pause_resume), ("Stop", app.stop_timer),
            ("Break", lambda: app.action(lambda: app.timer.start(kind="Break"), refresh=False)),
        ):
            button(app, controls, title, call, primary=title == "Start", width=60).pack(side="left", padx=4)
        if self.selected:
            task = app.store.row("tasks", self.selected)
            urgency = deadlines(app.store)(task)
            label(app, area, f'{urgency.text} · {task["estimate_minutes"]} min estimated',
                  tone=MUTED, kind="small").pack(anchor="w", padx=16)
            if task["description"]:
                label(app, area, task["description"], wraplength=530, justify="left").pack(anchor="w", padx=16, pady=6)
            details = ctk.CTkFrame(area, fg_color="transparent")
            details.pack(fill="x", padx=12, pady=8)
            button(app, details, "Task notes", lambda: show_task_form(app, task)).pack(side="left", padx=4)
            button(app, details, "Mark complete", lambda: app.complete_task(task["id"], True), width=105).pack(side="left", padx=4)
        following = next((row for row in eligible if row["id"] != self.selected), None)
        if following:
            button(app, area, "Next · " + following["title"][:42],
                   lambda: self.pick(following["id"]), width=95).pack(anchor="w", padx=16, pady=8)
        self.update_clock()

    def pick(self, identifier):
        if self.app.timer.state != "idle":
            self.app.notice("Stop the current timer to switch focus.")
            return
        self.selected = identifier
        self.app.assign_timer(identifier)
        self.refresh()

    def start(self, length):
        if length is None:
            form = Form(self.app, "Custom focus duration", lambda v: self.start(duration(v["minutes"], "Minutes", 1, 240)))
            form.add("minutes", "Focus minutes", 30)
        else:
            self.app.action(lambda: self.app.timer.start(self.selected, length), refresh=False)
            self.app.update_timer_bar()

    def pause_resume(self):
        timer = self.app.timer
        if timer.state in ("running", "paused"):
            self.app.timer_action()

    def update_clock(self):
        timer = self.app.timer
        if self.counter.winfo_exists():
            seconds = max(0, timer.limit - timer.elapsed) if timer.state != "idle" and timer.limit else timer.elapsed
            self.counter.configure(text=f"{seconds // 60:02d}:{seconds % 60:02d}   {timer.state.capitalize()}")
            self.progress.set(timer.elapsed / timer.limit if timer.limit else 0)


class TimeView:
    def __init__(self, app, parent):
        self.app = app
        self.store = app.store
        self.parent = parent
        self.body = app.scroll_page(parent)
        self.body.columnconfigure(0, weight=1)
        self.refresh()

    def refresh(self, **_ignored):
        for child in self.body.winfo_children():
            child.destroy()
        app, store = self.app, self.store
        today = store.today()
        monday = today - timedelta(days=today.weekday())
        entries, seconds, breaks = time_totals(store, today.isoformat(), today.isoformat())
        target = daily_target(store, today)
        weekly = time_totals(store, monday.isoformat(), today.isoformat())[1]
        month_rows, monthly, _ = time_totals(store, today.replace(day=1).isoformat(), today.isoformat())
        hero = ctk.CTkFrame(self.body, fg_color="transparent")
        hero.grid(row=0, column=0, sticky="ew")
        for i, value in enumerate((
            ("Work today", fmt_minutes(seconds / 60)), ("Daily target", fmt_minutes(target)),
            ("Time remaining", fmt_minutes(max(0, target - seconds / 60))), ("Breaks", fmt_minutes(breaks / 60)),
            ("This week", f"{fmt_minutes(weekly / 60)} / {fmt_minutes(week_target(store, today))}"),
            ("This month", fmt_minutes(monthly / 60)), ("Sessions today", len(entries)),
            ("Target used", f"{100 * seconds / 60 / target:.0f}%" if target else "Rest day"),
        )):
            hero.columnconfigure(i % 4, weight=1, uniform="time")
            metric(app, hero, *value).grid(row=i // 4, column=i % 4, sticky="nsew", padx=4, pady=4)
        bar = ctk.CTkFrame(self.body, fg_color="transparent")
        bar.grid(row=1, column=0, sticky="ew", pady=6)
        for name, command in (("Add time", lambda: self.edit({})), ("Edit", self.edit_selected),
                              ("Delete", self.delete), ("Work capacity", lambda: capacity_dialog(app)),
                              ("Focus Mode", lambda: app.show("Focus Mode")), ("Export CSV", self.export)):
            button(app, bar, name, command, width=64).pack(side="left", padx=3)
        wrapper, self.tree = table(self.body, (("day","Date",100),("kind","Type",70),("length","Minutes",76),
            ("project","Project",125),("task","Task",145),("category","Category",110)), height=8)
        wrapper.grid(row=2, column=0, sticky="ew")
        self.rows = {row["id"]: row for row in store.rows(
            """SELECT s.*,t.title AS task,p.title AS project FROM study_sessions s
               LEFT JOIN tasks t ON t.id=s.task_id LEFT JOIN projects p ON p.id=s.project_id
               ORDER BY s.day DESC,s.id DESC LIMIT 500"""
        )}
        for row in self.rows.values():
            self.tree.insert("", "end", iid=str(row["id"]), values=(row["day"], row["kind"],
                f'{row["seconds"] / 60:.1f}', row["project"] or "", row["task"] or "", row["category"]))
        self.tree.bind("<Double-1>", lambda _e: self.edit_selected())
        by_project, by_category = Counter(), Counter()
        for row in month_rows:
            if row["kind"] == "Work":
                by_project[row["project"] or "General work"] += row["seconds"]
                by_category[row["category"]] += row["seconds"]
        for index, (caption, aggregate) in enumerate((("Time by project",by_project), ("Time by category",by_category)), 3):
            chart(app, self.body, caption, lambda axis, data=aggregate: categories(axis, data)).grid(
                row=index, column=0, sticky="ew", pady=4,
            )

    def current(self):
        key = self.tree.selection()
        return self.rows.get(int(key[0])) if key else None

    def edit_selected(self):
        if row := self.current():
            self.edit(row)

    def edit(self, row):
        app, store = self.app, self.store
        projects = named_choices(store, "projects", "No project")
        tasks = named_choices(store, "tasks", "No task")
        categories_by_name = {r["title"]: r["title"] for r in store.rows("SELECT title FROM categories")}

        def submit(values):
            app.timer.checkpoint()
            values["task_id"] = tasks[values.pop("task")]
            values["project_id"] = projects[values.pop("project")]
            if values["task_id"] and not values["project_id"]:
                from .visibility import project_ids

                values["project_id"] = min(project_ids(store, values["task_id"]), default=None)
            save_manual(store, values, row.get("id"))
            self.refresh()

        form = Form(app, "Edit time entry" if row else "Add time entry", submit)
        form.add("day", "Work date", row.get("day", store.today().isoformat()), date_picker=True)
        saved = row.get("started_at")
        form.add("clock", "Start time (HH:MM)", datetime.fromisoformat(saved).astimezone(store._zone).strftime("%H:%M")
                 if saved else store.now().strftime("%H:%M"))
        form.add("minutes", "Duration in minutes", max(1, round(row.get("seconds", 1500) / 60)))
        form.add("kind", "Work or break", row.get("kind", "Work"), choices=("Work", "Break"))
        form.add("task", "Task", selected_choice(tasks, row.get("task_id")), choices=tasks)
        form.add("project", "Project", selected_choice(projects, row.get("project_id")), choices=projects)
        form.add("category", "Category", row.get("category", ""))
        form.add("note", "Notes", row.get("note", ""), multiline=True)

    def delete(self):
        if (row := self.current()) and messagebox.askyesno("Delete time entry", "Delete this recorded interval?", parent=self.app):
            with self.store.conn:
                self.store.conn.execute("DELETE FROM study_sessions WHERE id=?", (row["id"],))
            self.refresh()

    def export(self):
        def write(path):
            records = self.store.rows("SELECT * FROM study_sessions ORDER BY day,id")
            with open(path, "w", encoding="utf-8-sig", newline="") as output:
                writer = csv.DictWriter(output, fieldnames=[r["name"] for r in self.store.rows("PRAGMA table_info(study_sessions)")])
                writer.writeheader()
                writer.writerows(records)
        self.app.save_file("Export time entries", "toodle-time.csv", ".csv", write)


class HabitsView:
    def __init__(self, app, parent):
        self.app = app
        self.body = app.scroll_page(parent)
        self.refresh()

    def refresh(self, **_ignored):
        from .planner_view import toggle_task
        for child in self.body.winfo_children():
            child.destroy()
        today = self.app.store.today()
        first = today - timedelta(days=6)
        dates = [(first + timedelta(days=i)).isoformat() for i in range(7)]
        groups = {}
        for row in instances(self.app.store, dates[0], dates[-1]):
            if row["occurrence"] in dates:
                groups.setdefault(row["id"], {})[row["occurrence"]] = row
        for col, day in enumerate(dates, 1):
            label(self.app, self.body, date.fromisoformat(day).strftime("%a %d"), kind="small").grid(row=0,column=col,padx=2)
        if not groups:
            label(self.app, self.body, "No recurring work scheduled for these dates.", tone=MUTED).grid(row=1,column=0)
        for index, group in enumerate(groups.values(), 1):
            title = next(iter(group.values()))["title"]
            label(self.app, self.body, title, kind="small", wraplength=220).grid(row=index,column=0,sticky="w",padx=4)
            for col, day in enumerate(dates, 1):
                task = group.get(day)
                if task:
                    button(self.app, self.body, "☑" if task["status"]=="Completed" else "☐",
                           lambda row=task: toggle_task(self.app,row), width=36).grid(row=index,column=col,padx=2,pady=2)


class ReviewView:
    def __init__(self, app, parent):
        self.app = app
        self.body = app.scroll_page(parent)
        self.refresh()

    def refresh(self, **_ignored):
        for child in self.body.winfo_children():
            child.destroy()
        app = self.app
        day = app.store.today().isoformat()
        tomorrow = (app.store.today() + timedelta(days=1)).isoformat()
        data = task_lists(app.store)
        rows = data["Today"]
        done = sum(row["status"] == "Completed" for row in rows)
        _, seconds, breaks = time_totals(app.store, day, day)
        label(app, self.body, f"{len(rows)} planned · {done} completed · {len(rows) - done} open", kind="heading").pack(anchor="w")
        label(app, self.body, f"{fmt_minutes(seconds/60)} work · {fmt_minutes(breaks/60)} breaks", tone=MUTED).pack(anchor="w")
        for row in app.store.rows("SELECT title,understood FROM journal WHERE day=?", (day,)):
            label(app, self.body, row["title"] + " · " + row["understood"], wraplength=550, justify="left").pack(anchor="w")
        for row in data["Upcoming"][:4]:
            label(app, self.body, row["due_date"] + " · " + row["title"], wraplength=550, justify="left").pack(anchor="w")

        def reflect():
            current = app.store.conn.execute("SELECT reflection FROM daily_reviews WHERE day=?", (day,)).fetchone()
            def submit(values):
                with app.store.conn:
                    app.store.conn.execute("INSERT OR REPLACE INTO daily_reviews VALUES(?,?)", (day, values["text"]))
                app.notice("Reflection saved.")
            form = Form(app, "Daily reflection", submit)
            form.add("text", "Reflection", current[0] if current else "", multiline=True)

        button(app, self.body, "Write reflection", reflect, width=115).pack(anchor="w", pady=5)
        button(app, self.body, "Tomorrow's work target", lambda: override_dialog(app, tomorrow), width=145).pack(anchor="w", pady=5)
        button(app, self.body, "Plan tomorrow", lambda: app.show("Calendar", selected=date.fromisoformat(tomorrow)),
               width=120).pack(anchor="w", pady=5)
        for row in rows:
            if row["status"] != "Completed":
                button(app, self.body, "Reschedule · " + row["title"][:49],
                       lambda selected=row: reschedule(app, selected), width=155).pack(anchor="w", pady=3)
