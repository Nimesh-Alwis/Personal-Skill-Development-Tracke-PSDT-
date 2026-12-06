"""Main window, page navigation, and persistent study timer controls."""

import sqlite3
from pathlib import Path
from queue import Empty, SimpleQueue
from tkinter import filedialog, messagebox

import customtkinter as ctk

from .overview import Analytics
from .branding import PRODUCT_NAME, TITLE, set_window_icon
from .agenda import task_lists
from .calendar_view import CalendarView
from .dashboard_view import Dashboard
from .planner_view import PlannerView
from .task_view import show_task_form
from .work_views import FocusView, HabitsView, ReviewView, TimeView
from .project_wizard import open_wizard
from . import reminders
from .records import Records
from .settings_view import Settings
from .store import Store
from .timer import StudyTimer
from .widgets import (
    ACCENT, BG, BORDER, CARD, MUTED, SELECTED, SIDEBAR, TEXT, apply_palette,
    button, configure_table_style, entry, label, option, scrolling, Form, table,
)

PAGES = (
    ("Dashboard", "▦"), ("Calendar", "▣"), ("Today", "◷"), ("Upcoming", "→"),
    ("All Tasks", "☷"), ("Overdue", "!"), ("Roadmaps", "≡"), ("Projects", "◇"),
    ("Focus Mode", "◉"), ("Time Tracker", "◴"), ("Habits", "◌"), ("Daily Review", "▪"),
    ("Learning Journal", "▤"), ("Progress Analytics", "▥"), ("Completed Tasks", "✓"),
    ("Archive", "□"), ("Settings", "⚙"),
)
ALIASES = {"Roadmap": "Roadmaps", "Today’s Tasks": "Today"}
FOCUS = {"Open timer": 0, "25 min focus": 25, "50 min focus": 50, "90 min focus": 90}


class App(ctk.CTk):
    user_errors = (ValueError, OSError, sqlite3.Error)

    def __init__(self, store=None):
        self.store = store if store is not None else Store()
        ctk.set_appearance_mode(self.store.settings()["theme"])
        apply_palette(self.store.settings().get("custom_palette"))
        super().__init__(fg_color=BG)
        set_window_icon(self)
        self.title(TITLE)
        try:
            from tkinterdnd2 import TkinterDnD

            TkinterDnD._require(self)
        except (ImportError, RuntimeError):
            pass
        screen_width, screen_height = self.winfo_screenwidth(), self.winfo_screenheight()
        width = min(1190, max(900, screen_width - 70))
        height = min(790, max(610, screen_height - 100))
        self.geometry(f"{width}x{height}+{max(0, (screen_width - width) // 2)}+30")
        self.minsize(900, 610)
        self.protocol("WM_DELETE_WINDOW", self.close_window)
        self.bind("<Unmap>", self.minimize_window, add="+")
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)
        self.fonts = {
            "title": ctk.CTkFont(family="Georgia", size=31, weight="bold"),
            "heading": ctk.CTkFont(family="Segoe UI", size=17, weight="bold"),
            "body": ctk.CTkFont(family="Segoe UI", size=14),
            "small": ctk.CTkFont(family="Segoe UI", size=12),
            "metric": ctk.CTkFont(family="Segoe UI", size=26, weight="bold"),
            "clock": ctk.CTkFont(family="Consolas", size=20, weight="bold"),
        }
        self.apply_font_size()
        self.active_page = "Dashboard"
        self.collapsed = False
        self.timer = StudyTimer(self.store)
        self.timer_task = None
        self.refresh_count = 0
        self.day = self.store.today()
        self.minute = ""
        self.dashboard_collapsed = set()
        self.nav_counts = {}
        self.tray_icon = None
        self.tray_actions = SimpleQueue()
        self.timer_error = False
        self.undo_stack, self.redo_stack = [], []
        self.sidebar_job = None

        self.sidebar = ctk.CTkFrame(self, fg_color=SIDEBAR, corner_radius=0, border_width=0, width=192)
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        self.sidebar.grid_propagate(False)
        self.sidebar.columnconfigure(0, weight=1)
        self.sidebar.rowconfigure(2, weight=1)
        self.sidebar_toggle = button(self, self.sidebar, "☰", self.toggle_sidebar, width=34)
        self.sidebar_toggle.grid(row=0, column=0, sticky="w", padx=11, pady=(13, 8))
        self.brand = label(self, self.sidebar, PRODUCT_NAME, kind="title", tone=ACCENT)
        self.brand.grid(row=1, column=0, sticky="w", padx=15, pady=(0, 14))
        nav_panel = scrolling(self.sidebar)
        nav_panel.grid(row=2, column=0, sticky="nsew", padx=(2, 1))
        nav_panel.columnconfigure(0, weight=1)
        self.nav = {}
        for index, (name, symbol) in enumerate(PAGES):
            widget = button(self, nav_panel, f"{symbol}   {name}", lambda page=name: self.show(page),
                            width=36, anchor="w")
            widget.grid(row=index, column=0, sticky="ew", padx=3, pady=1)
            self.nav[name] = widget
        self.user = label(self, self.sidebar, "", kind="small", tone=MUTED, justify="left", wraplength=160)
        self.user.grid(row=3, column=0, sticky="w", padx=13, pady=(8, 2))
        self.theme_button = button(self, self.sidebar, "Switch theme", self.switch_theme, width=35)
        self.theme_button.grid(row=4, column=0, sticky="ew", padx=8, pady=(1, 9))

        main = ctk.CTkFrame(self, fg_color="transparent", corner_radius=0)
        main.grid(row=0, column=1, sticky="nsew")
        main.columnconfigure(0, weight=1)
        main.rowconfigure(1, weight=1)

        header = ctk.CTkFrame(main, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=20, pady=(11, 4))
        header.columnconfigure(0, weight=1)
        self.page_title = label(self, header, "", kind="title")
        self.page_title.grid(row=0, column=0, sticky="w")
        self.date_label = label(self, header, "", kind="small", tone=MUTED)
        self.date_label.grid(row=0, column=1, sticky="e")
        global_bar = ctk.CTkFrame(header, fg_color="transparent")
        global_bar.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(3, 2))
        search = entry(self, global_bar, width=170, placeholder="Search workspace")
        search.pack(side="left", fill="x", expand=True, padx=(0, 5))
        search.bind("<Return>", lambda _event: self.command_palette(search.get(), search_only=True))
        button(self, global_bar, "Search", lambda: self.command_palette(search.get(), search_only=True), width=55).pack(side="left", padx=(0, 5))
        button(self, global_bar, "Add task", lambda: show_task_form(self), primary=True, width=74).pack(side="left", padx=(0, 5))
        button(self, global_bar, "Quick add", lambda: show_task_form(self, quick=True), width=74).pack(side="left", padx=(0, 5))
        button(self, global_bar, "Notifications", self.notification_center, width=90).pack(side="left")
        self.bind("<Control-n>", lambda _event: show_task_form(self, quick=True))
        self.bind("<Control-K>", lambda _event: self.command_palette())
        self.bind("<Control-k>", lambda _event: self.command_palette())
        self.bind("<Control-Shift-N>", lambda _event: open_wizard(self))
        self.bind("<Control-f>", lambda _event: getattr(self.view, "search", search).focus_set())
        for ordinal, page in enumerate(("Dashboard", "Today", "Calendar", "Projects"), 1):
            self.bind(f"<Control-Key-{ordinal}>", lambda _event, destination=page: self.show(destination))
        self.bind("<Control-z>", lambda event: self.keyboard_history(event))
        self.bind("<Control-y>", lambda event: self.keyboard_history(event, redo=True))
        self.page_slot = ctk.CTkFrame(main, fg_color="transparent")
        self.page_slot.grid(row=1, column=0, sticky="nsew", padx=20, pady=(3, 8))
        self.page_slot.columnconfigure(0, weight=1)
        self.page_slot.rowconfigure(0, weight=1)
        self.status_line = label(self, main, "", kind="small", tone=ACCENT)
        self.status_line.grid(row=2, column=0, sticky="w", padx=20)
        self.status_line.grid_remove()

        self.undo_banner = button(self, main, "Undo", self.undo, width=53)
        self.undo_banner.grid(row=2, column=0, sticky="e", padx=20)
        self.undo_banner.grid_remove()
        panel = ctk.CTkFrame(main, fg_color=CARD, border_width=1, border_color=BORDER, corner_radius=12)
        panel.grid(row=3, column=0, sticky="ew", padx=20, pady=(0, 12))
        panel.columnconfigure(2, weight=1)
        label(self, panel, "Study timer", kind="small", tone=MUTED).grid(
            row=0, column=0, sticky="w", padx=(11, 6), pady=9,
        )
        self.timer_text = label(self, panel, "00:00", kind="clock", tone=ACCENT)
        self.timer_text.grid(row=0, column=1, padx=(0, 9))
        self.timer_task_text = label(self, panel, "General study", kind="small", tone=MUTED, anchor="w")
        self.timer_task_text.grid(row=0, column=2, sticky="ew", padx=(0, 5))
        self.mode = option(self, panel, tuple(FOCUS), width=109)
        self.mode.grid(row=0, column=3, padx=(0, 5))
        self.timer_button = button(self, panel, "Start", self.timer_action, primary=True, width=66)
        self.timer_button.grid(row=0, column=4, padx=(0, 5))
        self.stop_button = button(self, panel, "Stop", self.stop_timer, width=49)
        self.stop_button.grid(row=0, column=5, padx=(0, 5))
        self.clear_button = button(self, panel, "Clear task", lambda: self.assign_timer(None), width=69)
        self.clear_button.grid(row=0, column=6, padx=(0, 9))

        self.update_timer_bar()
        self.show(self.store.settings().get("startup_page") or "Dashboard")
        if self.timer.recovery():
            self.after(250, self.recover_timer)
        self.after(1000, self.check_backup)
        self.tick_job = self.after(1000, self.tick)
        self.configure_tray()

    def apply_font_size(self):
        size = int(self.store.settings()["font_size"])
        for kind, offset in (("body", 0), ("small", -2), ("title", 15), ("heading", 3),
                             ("metric", 12), ("clock", 6)):
            self.fonts[kind].configure(size=size + offset)
        configure_table_style(self)

    def reload_appearance(self):
        settings = self.store.settings()
        apply_palette(settings.get("custom_palette"))
        ctk.set_appearance_mode(settings["theme"])
        self.configure(fg_color=BG)
        self.sidebar.configure(fg_color=SIDEBAR)
        self.brand.configure(text_color=ACCENT)
        self.apply_font_size()
        self.show(self.active_page)
        self.configure_tray()

    def line(self, parent, row):
        frame = ctk.CTkFrame(parent, fg_color="transparent")
        frame.grid(row=row, column=0, sticky="ew", pady=(0, 7))
        return frame

    def scroll_page(self, parent, row=0):
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(row, weight=1)
        frame = scrolling(parent)
        frame.grid(row=row, column=0, sticky="nsew")
        return frame

    def update_nav(self, recalculate=True):
        if recalculate:
            lists = task_lists(self.store)
            self.nav_counts = {
                "Today": sum(row["status"] != "Completed" for row in lists["Today"]),
                "Upcoming": len(lists["Upcoming"]), "Overdue": len(lists["Overdue"]),
            }
        for name, symbol in PAGES:
            count = f"  {self.nav_counts[name]}" if name in self.nav_counts else ""
            caption = {"Progress Analytics":"Analytics","Completed Tasks":"Completed"}.get(name,name)
            self.nav[name].configure(
                text=symbol if self.collapsed else f"{symbol}  {caption}{count}",
                anchor="center" if self.collapsed else "w",
                fg_color=SELECTED if name == self.active_page else "transparent",
                text_color=ACCENT if name == self.active_page else TEXT,
            )
        self.user.configure(text=self.store.settings()["display_name"])

    def toggle_sidebar(self):
        self.collapsed = not self.collapsed
        target = 55 if self.collapsed else 192
        if self.sidebar_job is not None:
            self.after_cancel(self.sidebar_job)
        if self.store.settings()["animations"] == "1":
            start = self.sidebar.winfo_width()
            def step(index):
                self.sidebar.configure(width=round(start + (target - start) * index / 5))
                self.sidebar_job = self.after(12, lambda: step(index + 1)) if index < 5 else None
            step(1)
        else:
            self.sidebar.configure(width=target)
        self.theme_button.configure(text="◐" if self.collapsed else "Switch theme")
        if self.collapsed:
            self.brand.grid_remove()
            self.user.grid_remove()
        else:
            self.brand.grid()
            self.user.grid()
        self.update_nav()

    def show(self, page, *, selected=None, query="", dashboard_scope=None, groups=None, project_scope=None):
        page = ALIASES.get(page, page)
        self.active_page = page
        self.update_nav()
        self.page_title.configure(text={"Progress Analytics":"Analytics","Completed Tasks":"Completed"}.get(page,page))
        self.date_label.configure(text=self.display_day(self.store.today()))
        for child in self.page_slot.winfo_children():
            child.destroy()
        wrapper = ctk.CTkFrame(self.page_slot, fg_color="transparent")
        wrapper.grid(row=0, column=0, sticky="nsew")
        if page == "Dashboard":
            self.view = Dashboard(self, wrapper)
        elif page == "Calendar":
            self.view = CalendarView(self, wrapper, selected)
        elif page == "Roadmaps":
            from .organization import RoadmapView

            self.view = RoadmapView(self, wrapper)
        elif page in ("Today", "Upcoming", "Overdue", "Urgent Tasks", "All Tasks", "Completed Tasks", "Archive"):
            self.view = PlannerView(self, wrapper, page, query, dashboard_scope=dashboard_scope, groups=groups)
        elif page in ("Learning Journal", "Projects"):
            self.view = Records(self, wrapper, journal=page == "Learning Journal")
            if page == "Projects" and project_scope:
                self.view.scope.set(project_scope)
                self.view.refresh(selection=selected)
        elif page in ("Focus Mode", "Time Tracker", "Habits", "Daily Review"):
            self.view = {"Focus Mode":FocusView, "Time Tracker":TimeView,
                         "Habits":HabitsView, "Daily Review":ReviewView}[page](self, wrapper)
        elif page == "Progress Analytics":
            self.view = Analytics(self, wrapper)
        else:
            self.view = Settings(self, wrapper)

    def refresh(self, selection=None):
        self.update_nav()
        if hasattr(self.view, "refresh"):
            self.view.refresh(selection=selection)

    def alert(self, error):
        messagebox.showerror(PRODUCT_NAME, str(error), parent=self)

    def notice(self, text, undo=None):
        self.status_line.configure(text=text)
        self.status_line.grid()
        self.undo_banner.grid_remove()
        if undo:
            self.undo_banner.configure(command=lambda: self.action(undo, refresh=False))
            self.undo_banner.grid()
        if hasattr(self, "notice_job"):
            self.after_cancel(self.notice_job)

        def hide():
            self.status_line.grid_remove()
            self.undo_banner.grid_remove()

        self.notice_job = self.after(6500, hide)

    def switch_theme(self):
        theme = self.store.settings()["theme"]
        with self.store.conn:
            self.store._set_settings({"theme": "Light" if theme == "Dark" else "Dark"})
        self.reload_appearance()

    def display_day(self, day):
        selected = self.store.settings().get("date_format")
        return day.strftime({"Day/month/year":"%d/%m/%Y","Long":"%A, %d %B %Y"}.get(selected,"%Y-%m-%d"))

    def destructive(self, command):
        from .transfer import automatic_backup

        self.timer.checkpoint()
        automatic_backup(self.store)
        return command()

    def check_backup(self):
        from .transfer import scheduled_backup

        try:
            scheduled_backup(self.store)
        except self.user_errors as error:
            self.notice(f"Automatic backup failed · {error}")

    def remember(self, undo, redo, message):
        self.undo_stack.append((undo, redo))
        del self.undo_stack[:-30]
        self.redo_stack.clear()
        self.notice(message, undo=self.undo)

    def keyboard_history(self, event, redo=False):
        if event.widget.winfo_class() in {"Entry", "Text", "TEntry"}:
            return None
        self.undo(redo)
        return "break"

    def undo(self, redo=False):
        source, target = (self.redo_stack,self.undo_stack) if redo else (self.undo_stack,self.redo_stack)
        if source:
            item = source[-1]
            def perform():
                item[int(redo)]()
                source.pop()
                target.append(item)
                self.notice("Action restored." if redo else "Action undone.")
            self.action(perform, refresh=False)

    def complete_task(self, identifier, completed, day=None, selection=None):
        from .undo import read_branch

        def change():
            before = read_branch(self.store, identifier)
            self.store.set_completed(identifier, completed, day)
            self.remember_task_change(before, identifier, "Task updated.")
        self.action(change, selection=selection)

    def remember_task_change(self, before, identifier, message):
        from .undo import read_branch, apply_change

        after = read_branch(self.store, identifier)
        if before == after or before[0].keys() != after[0].keys():
            return

        def apply(previous, desired):
            apply_change(self.store, previous, desired)
            self.refresh()

        self.remember(lambda: apply(after, before), lambda: apply(before, after), message)

    def start_project_timer(self, identifier):
        self.action(lambda: self.timer.start(project_id=identifier), refresh=False)
        self.update_timer_bar()

    def recover_timer(self):
        candidate = self.timer.recovery()
        if not candidate:
            return
        minutes = candidate["elapsed"] // 60
        resume = messagebox.askyesno(
            "Recover timer", f"{minutes} minutes of checkpointed time are saved. Resume this session?",
            parent=self,
        )
        self.action(lambda: self.timer.recover(resume), refresh=False)
        self.update_timer_bar()

    def command_palette(self, query="", search_only=False):
        from .search_ui import open_palette

        open_palette(self, query, search_only)

    def action(self, command, *, refresh=True, selection=None, success=""):
        try:
            command()
            if refresh:
                self.refresh(selection)
            if success:
                self.notice(success)
        except self.user_errors as error:
            self.alert(error)

    def save_file(self, title, filename, extension, command):
        path = filedialog.asksaveasfilename(
            parent=self, title=title, initialfile=filename, defaultextension=extension,
            filetypes=[(extension[1:].upper(), f"*{extension}")],
        )
        if path:
            def save():
                if Path(path).resolve() == self.store.path.resolve():
                    raise ValueError("Choose an export file other than the active database.")
                command(path)

            self.action(save, refresh=False, success="Export saved.")

    def assign_timer(self, identifier):
        if self.timer.state != "idle":
            self.notice("Stop the current session before changing its task.")
            return
        self.timer_task = identifier
        self.update_timer_bar()
        if identifier is not None:
            self.notice("Task selected for the study timer.")

    def update_timer_bar(self):
        seconds = self.timer.elapsed
        if self.timer.state != "idle" and self.timer.limit:
            seconds = max(0, self.timer.limit - seconds)
        self.timer_text.configure(text=f"{seconds // 60:02d}:{seconds % 60:02d}")
        state = self.timer.state
        action = {"idle": "Start", "running": "Pause", "paused": "Resume"}[state]
        self.timer_button.configure(text=action)
        self.mode.configure(state="normal" if state == "idle" else "disabled")
        self.stop_button.configure(state="disabled" if state == "idle" else "normal")
        self.clear_button.configure(state="normal" if self.timer_task is not None and state == "idle" else "disabled")
        name = "Break" if self.timer.kind == "Break" and state != "idle" else "General work"
        if self.timer.project_id is not None:
            project = self.store.conn.execute("SELECT title FROM projects WHERE id=?", (self.timer.project_id,)).fetchone()
            if project:
                name = project["title"]
        shown_task = self.timer.task_id if state != "idle" else self.timer_task
        if shown_task is not None:
            try:
                name = self.store.row("tasks", shown_task)["title"]
            except ValueError:
                self.timer_task = None
        self.timer_task_text.configure(text=name if len(name) <= 22 else name[:20] + "…")
        if hasattr(getattr(self, "view", None), "update_clock"):
            self.view.update_clock()

    def timer_action(self):
        def update():
            if self.timer.state == "idle":
                self.timer.start(self.timer_task, FOCUS[self.mode.get()])
            elif self.timer.state == "running":
                self.timer.pause()
            else:
                self.timer.resume()
            self.update_timer_bar()

        self.action(update, refresh=self.active_page in ("Dashboard", "Progress Analytics"))

    def stop_timer(self):
        def stop():
            self.timer.stop()
            self.update_timer_bar()

        self.action(stop, refresh=self.active_page in ("Dashboard", "Progress Analytics"))

    def tick(self):
        self.tick_job = self.after(1000, self.tick)
        self.refresh_count += 1
        try:
            self.handle_tray()
            if not self.winfo_exists():
                return
            finished = self.timer.tick()
            if self.timer.interrupted:
                self.timer.interrupted = False
                self.notice("The timer paused during a system interruption. Saved work is available in Time Tracker.")
            if self.timer.state == "running" and self.refresh_count % 15 == 0:
                self.timer.checkpoint()
            now = self.store.now()
            minute = now.strftime("%Y-%m-%dT%H:%M%z")
            midnight = now.date() != self.day
            if midnight:
                previous = self.day.isoformat()
                self.day = now.date()
                self.date_label.configure(text=self.display_day(self.day))
                if (isinstance(self.view, PlannerView) and self.active_page == "Today"
                        and self.view.day == previous):
                    self.view.use_today()
                self.check_backup()
            if minute != self.minute:
                self.minute = minute
                timed = self.store.conn.execute(
                    "SELECT 1 FROM tasks WHERE due_time<>'' AND archived=0 AND status<>'Completed' LIMIT 1"
                ).fetchone() or self.store.conn.execute(
                    "SELECT 1 FROM occurrence_edits WHERE due_time<>'' AND cancelled=0 LIMIT 1"
                ).fetchone()
                if ((midnight or timed) and self.state() != "withdrawn"
                        and self.active_page not in ("Settings", "Learning Journal", "Progress Analytics")):
                    self.refresh()
                if self.state() != "withdrawn" or self.store.settings()["background_reminders"] == "1":
                    self.deliver_reminders()
            self.update_timer_bar()
            if finished or self.timer.state == "running" and self.refresh_count % 60 == 0:
                if self.active_page in ("Dashboard", "Progress Analytics"):
                    self.action(self.refresh, refresh=False)
            if finished:
                if self.store.settings()["notifications"] == "1":
                    minutes = 5 if self.timer.limit == 1500 else 10
                    messagebox.showinfo("Focus session finished", f"Take a {minutes}-minute break.", parent=self)
                else:
                    self.notice("Focus session saved.")
            self.timer_error = False
        except self.user_errors as error:
            if not self.timer_error:
                self.timer_error = True
                self.alert(error)

    def notification_center(self):
        def entries():
            return [row for row in reminders.center_entries(self.store) if row["state"] != "Dismissed"]

        form = Form(self, "Notifications", lambda _values: None, "Close")
        wrapper, tree = table(form.body, (("task", "Task", 245), ("when", "Reminder", 140), ("state", "Status", 80)), height=8)
        wrapper.pack(fill="both", expand=True, pady=5)
        records = {}

        def redraw():
            records.clear()
            tree.delete(*tree.get_children())
            for row in entries():
                key = str(row["id"])
                records[key] = row
                tree.insert("", "end", iid=key, values=(row["title"], row["fire_at"].replace("T", " "), row["state"]))
            empty.configure(text="" if records else "No active reminders.")

        def act(action):
            selection = tree.selection()
            if not selection:
                return
            row = records[selection[0]]
            if action == "Open":
                form.destroy()
                show_task_form(self, self.store.row("tasks", row["task_id"]))
                return
            if action == "Complete":
                self.store.set_completed(row["task_id"], True, row["occurrence_date"] or None)
                self.refresh()
            reminders.change_notification(self.store, row["id"], 10 if action == "Snooze" else 0)
            redraw()

        empty = label(self, form.body, "", tone=MUTED)
        empty.pack(anchor="w")
        buttons = ctk.CTkFrame(form.body, fg_color="transparent")
        buttons.pack(fill="x")
        for caption in ("Open", "Snooze", "Dismiss", "Complete"):
            button(self, buttons, caption, lambda value=caption: self.action(lambda: act(value), refresh=False)).pack(
                side="left", padx=3,
            )
        redraw()

    def deliver_reminders(self):
        notifications = reminders.process(self.store)
        if not notifications:
            return
        text = notifications[0]["title"] if len(notifications) == 1 else f"{len(notifications)} task reminders"
        if self.tray_icon:
            self.tray_icon.notify(text, PRODUCT_NAME)
        else:
            self.notice(f"Reminder · {text}")
            self.bell()
            popup = ctk.CTkToplevel(self)
            set_window_icon(popup)
            popup.title(f"{PRODUCT_NAME} reminder")
            popup.attributes("-topmost", True)
            label(self, popup, text, wraplength=350).pack(padx=14, pady=8)
            button(self, popup, "Open notifications",
                   lambda: (popup.destroy(), self.notification_center())).pack(padx=14, pady=(0, 8))
            popup.after(10000, popup.destroy)

    def configure_tray(self):
        enabled = self.store.settings()["tray"] == "1"
        if enabled and self.tray_icon is None:
            try:
                from .tray import create_icon

                self.tray_icon = create_icon(self.tray_actions.put)
            except (ImportError, ValueError, OSError) as error:
                self.notice(f"Tray unavailable · {error}")
        elif not enabled and self.tray_icon:
            self.tray_icon.stop()
            self.tray_icon = None

    def handle_tray(self):
        try:
            command = self.tray_actions.get_nowait()
        except Empty:
            return
        if command == "exit":
            self.after_idle(self.close)
            return
        self.deiconify()
        self.lift()
        if command == "dashboard":
            self.show("Dashboard")
        elif command == "urgent":
            self.show("Urgent Tasks")
        elif command == "quick":
            show_task_form(self, quick=True)
        elif command == "focus":
            self.show("Focus Mode")
        elif command == "notifications":
            settings = self.store.settings()
            enabled = settings["desktop_reminders"] == "1"
            with self.store.conn:
                self.store._set_settings({"desktop_reminders": str(int(not enabled))})
            self.notice("Reminders paused." if enabled else "Reminders enabled.")
        else:
            self.timer_button.focus_set()

    def close_window(self):
        if self.tray_icon and self.store.settings()["tray"] == "1":
            if self.store.settings()["track_in_tray"] != "1":
                self.timer.pause()
            self.withdraw()
        else:
            self.close()

    def minimize_window(self, event):
        if (event.widget is self and getattr(self, "tray_icon", None) and self.state() == "iconic"
                and self.store.settings()["minimize_to_tray"] == "1"):
            if self.store.settings()["track_in_tray"] != "1":
                self.timer.pause()
            self.withdraw()

    def close(self):
        try:
            self.timer.stop()
        except self.user_errors as error:
            self.alert(error)
            return
        if self.tray_icon:
            self.tray_icon.stop()
        for callback in self.tk.call("after", "info"):
            self.tk.call("after", "cancel", callback)
        self.store.close()
        self.destroy()


def run():
    from .workspace import open_workspace

    App(open_workspace()).mainloop()
