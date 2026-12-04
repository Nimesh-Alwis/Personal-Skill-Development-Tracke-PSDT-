"""Main window, page navigation, and persistent study timer controls."""

import sqlite3
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk

from .overview import Analytics, Dashboard
from .records import Records
from .settings_view import Settings
from .store import Store
from .task_view import TaskView
from .timer import StudyTimer
from .widgets import (
    ACCENT, BG, BORDER, CARD, MUTED, SELECTED, TEXT,
    button, configure_table_style, label, option, scrolling,
)

PAGES = (
    ("Dashboard", "▦"), ("Roadmap", "≡"), ("Today’s Tasks", "◷"), ("All Tasks", "☷"),
    ("Learning Journal", "▤"), ("Projects", "▣"), ("Progress Analytics", "▥"), ("Settings", "⚙"),
)
FOCUS = {"Open timer": 0, "25 min focus": 25, "50 min focus": 50}


class App(ctk.CTk):
    user_errors = (ValueError, OSError, sqlite3.Error)

    def __init__(self, store=None):
        self.store = store if store is not None else Store()
        ctk.set_appearance_mode(self.store.settings()["theme"])
        super().__init__(fg_color=BG)
        self.title("Cyber Mission")
        screen_width, screen_height = self.winfo_screenwidth(), self.winfo_screenheight()
        width = min(1190, max(900, screen_width - 70))
        height = min(790, max(610, screen_height - 100))
        self.geometry(f"{width}x{height}+{max(0, (screen_width - width) // 2)}+30")
        self.minsize(900, 610)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)
        self.fonts = {
            "title": ctk.CTkFont(family="Segoe UI", size=29, weight="bold"),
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
        self.timer_error = False

        self.sidebar = ctk.CTkFrame(self, fg_color=CARD, corner_radius=0, border_width=0, width=192)
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        self.sidebar.grid_propagate(False)
        self.sidebar.columnconfigure(0, weight=1)
        self.sidebar.rowconfigure(10, weight=1)
        self.sidebar_toggle = button(self, self.sidebar, "☰", self.toggle_sidebar, width=34)
        self.sidebar_toggle.grid(row=0, column=0, sticky="w", padx=11, pady=(13, 8))
        self.brand = label(self, self.sidebar, "Cyber Mission", kind="heading", tone=ACCENT)
        self.brand.grid(row=1, column=0, sticky="w", padx=15, pady=(0, 14))
        self.nav = {}
        for index, (name, symbol) in enumerate(PAGES, 2):
            widget = button(self, self.sidebar, f"{symbol}   {name}", lambda page=name: self.show(page),
                            width=36, anchor="w")
            widget.grid(row=index, column=0, sticky="ew", padx=7, pady=3)
            self.nav[name] = widget
        self.user = label(self, self.sidebar, "", kind="small", tone=MUTED, justify="left", wraplength=160)
        self.user.grid(row=11, column=0, sticky="w", padx=13, pady=13)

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
        self.page_slot = ctk.CTkFrame(main, fg_color="transparent")
        self.page_slot.grid(row=1, column=0, sticky="nsew", padx=20, pady=(3, 8))
        self.page_slot.columnconfigure(0, weight=1)
        self.page_slot.rowconfigure(0, weight=1)
        self.status_line = label(self, main, "", kind="small", tone=ACCENT)
        self.status_line.grid(row=2, column=0, sticky="w", padx=20)
        self.status_line.grid_remove()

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
        self.show("Dashboard")
        self.tick_job = self.after(1000, self.tick)

    def apply_font_size(self):
        size = int(self.store.settings()["font_size"])
        for kind, offset in (("body", 0), ("small", -2), ("title", 15), ("heading", 3),
                             ("metric", 12), ("clock", 6)):
            self.fonts[kind].configure(size=size + offset)
        configure_table_style(self)

    def reload_appearance(self):
        ctk.set_appearance_mode(self.store.settings()["theme"])
        self.apply_font_size()
        self.show(self.active_page)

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

    def update_nav(self):
        for name, symbol in PAGES:
            self.nav[name].configure(
                text=symbol if self.collapsed else f"{symbol}   {name}",
                anchor="center" if self.collapsed else "w",
                fg_color=SELECTED if name == self.active_page else "transparent",
                text_color=ACCENT if name == self.active_page else TEXT,
            )
        self.user.configure(text=self.store.settings()["display_name"])

    def toggle_sidebar(self):
        self.collapsed = not self.collapsed
        self.sidebar.configure(width=55 if self.collapsed else 192)
        if self.collapsed:
            self.brand.grid_remove()
            self.user.grid_remove()
        else:
            self.brand.grid()
            self.user.grid()
        self.update_nav()

    def show(self, page):
        self.active_page = page
        self.update_nav()
        self.page_title.configure(text=page)
        self.date_label.configure(text=self.store.today().strftime("%a, %d %b %Y"))
        for child in self.page_slot.winfo_children():
            child.destroy()
        wrapper = ctk.CTkFrame(self.page_slot, fg_color="transparent")
        wrapper.grid(row=0, column=0, sticky="nsew")
        if page == "Dashboard":
            self.view = Dashboard(self, wrapper)
        elif page in ("Roadmap", "Today’s Tasks", "All Tasks"):
            mode = {"Roadmap": "roadmap", "Today’s Tasks": "today", "All Tasks": "all"}[page]
            self.view = TaskView(self, wrapper, mode)
        elif page in ("Learning Journal", "Projects"):
            self.view = Records(self, wrapper, journal=page == "Learning Journal")
        elif page == "Progress Analytics":
            self.view = Analytics(self, wrapper)
        else:
            self.view = Settings(self, wrapper)

    def refresh(self, selection=None):
        if hasattr(self.view, "refresh"):
            self.view.refresh(selection=selection)

    def alert(self, error):
        messagebox.showerror("Cyber Mission", str(error), parent=self)

    def notice(self, text):
        self.status_line.configure(text=text)
        self.status_line.grid()
        if hasattr(self, "notice_job"):
            self.after_cancel(self.notice_job)
        self.notice_job = self.after(4500, self.status_line.grid_remove)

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
        name = "General study"
        if self.timer_task is not None:
            try:
                name = self.store.row("tasks", self.timer_task)["title"]
            except ValueError:
                self.timer_task = None
        self.timer_task_text.configure(text=name if len(name) <= 22 else name[:20] + "…")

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
            finished = self.timer.tick()
            if self.timer.state == "running" and self.refresh_count % 15 == 0:
                self.timer.checkpoint()
            now = self.store.today()
            if now != self.day:
                self.day = now
                self.date_label.configure(text=now.strftime("%a, %d %b %Y"))
                if isinstance(self.view, TaskView):
                    self.view.use_today()
                elif isinstance(self.view, Dashboard):
                    self.refresh()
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

    def close(self):
        try:
            self.timer.stop()
        except self.user_errors as error:
            self.alert(error)
            return
        self.after_cancel(self.tick_job)
        self.store.close()
        self.destroy()


def run():
    App().mainloop()
