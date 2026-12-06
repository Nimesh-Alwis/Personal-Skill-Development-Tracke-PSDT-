"""Configurable dashboard driven by the same task data as the planner."""
import calendar
import json

import customtkinter as ctk

from .agenda import calendar_items, deadlines, task_lists
from .calendar_view import month_grid
from .overview import chart, metric, phase_bars, weekly_draw
from .planner_view import edit_task, toggle_task
from .progress import percent, report
from .visibility import active_projects
from .widgets import ACCENT, ERROR, MUTED, SUCCESS, TEXT, WARNING, Form, button, card, label, readable_color
from .work_views import override_dialog
from .work import daily_target, fmt_minutes
from .task_view import named_choices, selected_choice

SECTIONS = (
    ("Today’s tasks", "Today", "Today"),
    ("Overdue tasks", "Overdue", "Overdue"),
    ("Critical deadlines", "Critical", "Upcoming"),
    ("Upcoming deadlines", "Upcoming", "Upcoming"),
    ("All active tasks", "Active", "All Tasks"),
    ("Current roadmap progress", "phases", "Roadmaps"),
    ("Project progress", "projects", "Projects"),
    ("Recently completed tasks", "recent", "Completed Tasks"),
    ("Daily recurring tasks", "Recurring", "Today"),
    ("Study time statistics", "study", "Progress Analytics"),
    ("Mini calendar", "calendar", "Calendar"),
)


class Dashboard:
    def __init__(self, app, parent):
        self.app = app
        self.scroll = app.scroll_page(parent)
        self.project = self.category = None
        self.refresh()

    def layout(self):
        raw = self.app.store.settings()["dashboard_sections"]
        return json.loads(raw) if raw else [key for _, key, _ in SECTIONS]

    def configure_sections(self):
        app = self.app
        current = self.layout()
        choices = {key: title for title, key, _ in SECTIONS}

        def submit(values):
            positions = {}
            for key in choices:
                raw = values[key].strip()
                if raw:
                    from .store import duration

                    position = duration(raw, "Section order", 1, len(SECTIONS))
                    if position in positions:
                        raise ValueError("Give each visible section a different position.")
                    positions[position] = key
            with app.store.conn:
                app.store._set_settings({"dashboard_sections": json.dumps([
                    positions[key] for key in sorted(positions)
                ])})
            self.refresh()

        form = Form(app, "Customize dashboard", submit)
        for key, title in choices.items():
            value = str(current.index(key) + 1) if key in current else ""
            form.add(key, f"{title} · position (blank to hide)", value)

    def refresh(self, **_ignored):
        app = self.app
        store = app.store
        def matches(row):
            return ((self.project is None or row["effective_project_id"]==self.project)
                    and (self.category is None or row["category_id"]==self.category))
        lists = {key:[row for row in values if matches(row)] for key,values in task_lists(store).items()}
        data = report(store, active=True, retain_recorded_time=True, project=self.project, category=self.category)
        p = self.scroll
        for child in p.winfo_children():
            child.destroy()
        for column in range(4):
            p.columnconfigure(column, weight=1, uniform="dashboard")
        totals = data["totals"]
        projects = [p for p in active_projects(store) if (self.project is None or p["id"] == self.project)]
        muted = store.conn.execute("SELECT count(*) FROM projects WHERE is_muted=1").fetchone()[0]
        today = store.today()
        target = daily_target(store,today) / 60
        today_hours = data["seconds_by_day"][today.isoformat()] / 3600
        total_hours = sum(data["seconds_by_day"].values()) / 3600
        values = (
            ("Overall completion", f'{percent(totals["Completed"], totals["total"]):.1f}%', ACCENT),
            ("Total tasks", totals["total"], TEXT), ("Completed", totals["Completed"], SUCCESS),
            ("Pending", totals["Not Started"] + totals["On Hold"], TEXT),
            ("In progress", totals["In Progress"], WARNING),
            ("Due today", len(lists["Due today"]), ERROR), ("Upcoming", len(lists["Upcoming"]), ACCENT),
            ("Critical deadlines", len(lists["Critical"]), WARNING),
            ("Overdue", len(lists["Overdue"]), ERROR),
            ("Total study hours", f"{total_hours:.2f}", TEXT),
            ("Active projects", sum(row["status"] not in ("Completed", "On Hold") for row in projects), ACCENT),
            ("Muted projects", muted, MUTED),
            ("Work today", f"{today_hours:.2f}/{target:g} h", TEXT),
            ("Time remaining", fmt_minutes(max(0,(target-today_hours)*60)), TEXT),
        )
        for index, (caption, value, tone) in enumerate(values):
            metric(app, p, caption, value, tone, command=lambda name=caption: self.open_metric(name)).grid(
                row=index // 4, column=index % 4, sticky="nsew", padx=4, pady=4,
            )
        tools = ctk.CTkFrame(p, fg_color="transparent")
        tools.grid(row=4, column=0, columnspan=4, sticky="ew", pady=5)
        button(app, tools, "Customize dashboard", self.configure_sections, width=136).pack(side="right")
        button(app, tools, "Change today’s target", lambda:override_dialog(app), width=130).pack(side="left")
        button(app, tools, "Focus", lambda:app.show("Focus Mode"), width=50).pack(side="left",padx=4)
        button(app, tools, "Filter", self.filters, width=48).pack(side="left",padx=4)
        paint = deadlines(store)
        ordering = self.layout()
        for index, key in enumerate(ordering):
            title, _, destination = next(section for section in SECTIONS if section[1] == key)
            outer = card(p)
            outer.grid(row=5 + index // 2, column=index % 2 * 2, columnspan=2,
                       sticky="nsew", padx=4, pady=4)
            head = ctk.CTkFrame(outer, fg_color="transparent")
            head.pack(fill="x", padx=7, pady=5)
            collapsed = key in app.dashboard_collapsed
            button(app, head, ("▸ " if collapsed else "▾ ") + title,
                   lambda name=key: self.toggle(name), width=36).pack(side="left")
            button(app, head, "Open", lambda name=key, page=destination: self.open_section(name, page),
                   width=45).pack(side="right")
            if collapsed:
                continue
            if key == "phases":
                label(app, outer, data["current_phase"], kind="small", tone=MUTED, wraplength=260).pack(padx=5)
                phases = [phase for phase in data["phases"] if data["by_phase"][phase["id"]]["total"]]
                phase_bars(app, outer, data | {"phases": phases}).pack(fill="x", padx=5, pady=4)
            elif key == "projects":
                for project in projects[:5]:
                    text = paint(project | {"due_time": ""})
                    label(app, outer, f'{project["title"]} · {project["progress"]}% · {text.text}',
                          kind="small", tone=readable_color(text.color), wraplength=275).pack(anchor="w", padx=8)
                if not projects:
                    label(app, outer, "No projects yet", tone=MUTED).pack(pady=8)
            elif key == "study":
                chart(app, outer, "Weekly completions", lambda ax: weekly_draw(
                    ax, data["completed_by_day"], today), height=1.5).pack(fill="x", padx=5, pady=4)
            elif key == "calendar":
                weeks = calendar.Calendar().monthdatescalendar(today.year, today.month)
                buckets = calendar_items(store, weeks[0][0].isoformat(), weeks[-1][-1].isoformat())
                panel = ctk.CTkFrame(outer, fg_color="transparent")
                panel.pack(fill="x", padx=5, pady=4)
                month_grid(app, panel, today, buckets, {}, lambda day: app.show("Calendar", selected=day), compact=True)
            else:
                rows = data["recent"] if key == "recent" else lists[key]
                if not rows:
                    label(app, outer, "No tasks in this section", tone=MUTED).pack(anchor="w", padx=10, pady=8)
                for task in rows[:4]:
                    self.task_card(outer, task, paint(task))

    def open_task_list(self, scope):
        self.app.show("All Tasks", dashboard_scope=scope,
                      groups={"project": self.project, "category": self.category})

    def open_metric(self, caption):
        if caption == "Active projects":
            self.app.show("Projects", project_scope="Active work", selected=self.project)
        elif caption == "Muted projects":
            self.app.show("Projects", project_scope="Muted")
        elif caption in ("Total study hours", "Work today", "Time remaining"):
            self.app.show("Time Tracker")
        else:
            self.open_task_list("Critical" if caption == "Critical deadlines" else caption)

    def open_section(self, key, page):
        if key in ("Today", "Overdue", "Critical", "Upcoming", "Active", "recent", "Recurring"):
            self.open_task_list(key)
        else:
            self.app.show(page)

    def filters(self):
        projects=named_choices(self.app.store,"projects","All active projects")
        categories_by_name=named_choices(self.app.store,"categories","All categories")
        active={project["id"] for project in active_projects(self.app.store)}
        projects={name:key for name,key in projects.items() if key is None or key in active}
        def submit(values):
            self.project=projects[values["project"]]
            self.category=categories_by_name[values["category"]]
            self.refresh()
        form=Form(self.app,"Dashboard filters",submit,"Apply")
        form.add("project","Project",selected_choice(projects,self.project),choices=projects)
        form.add("category","Category",selected_choice(categories_by_name,self.category),choices=categories_by_name)

    def toggle(self, key):
        collapsed = self.app.dashboard_collapsed
        if key in collapsed:
            collapsed.remove(key)
        else:
            collapsed.add(key)
        self.refresh()

    def task_card(self, parent, row, remaining):
        app = self.app
        frame = ctk.CTkFrame(parent, fg_color="transparent")
        frame.pack(fill="x", padx=8, pady=(2, 5))
        head = ctk.CTkFrame(frame, fg_color="transparent")
        head.pack(fill="x")
        control = "☑" if row["status"] == "Completed" else "☐"
        button(app, head, control, lambda: toggle_task(app, row), width=28).pack(side="left")
        title = label(app, head, row["title"], kind="small", anchor="w", justify="left", cursor="hand2",
                      wraplength=235)
        title.pack(side="left", fill="x", expand=True, padx=4)
        title.bind("<Button-1>", lambda _event: edit_task(app, row))
        identity = " ".join(x for x in (row["category_icon"], row["category"]) if x) or "Uncategorized"
        label(app, frame, identity, kind="small",
              tone=readable_color(row["category_color"]) if row["category_color"] else MUTED).pack(anchor="w")
        context = row["project"] or row["roadmap"] or "Independent task"
        label(app, frame, f'{context} · {row["priority"]} · {row["status"]}', kind="small", tone=MUTED,
              wraplength=290, justify="left").pack(anchor="w")
        date = row["due_date"] + (f' {row["due_time"]}' if row["due_time"] else "")
        deadline = ctk.CTkFrame(frame, fg_color="transparent")
        deadline.pack(fill="x")
        ctk.CTkFrame(deadline, width=5, height=13, fg_color=remaining.color).pack(side="left", padx=(0, 4))
        label(app, deadline, f"{date} · {remaining.text}" if date else remaining.text,
              kind="small", tone=readable_color(remaining.color)).pack(side="left")
