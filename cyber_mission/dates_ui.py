"""Reusable date control with an editable ISO field and keyboard-friendly calendar."""
import calendar
from datetime import date

import customtkinter as ctk

from .branding import set_window_icon

from .widgets import BG, ACCENT, button, entry, label


def shift_month(day, offset):
    year, month = divmod(day.year * 12 + day.month - 1 + offset, 12)
    if not 1900 <= year <= 9998:
        return day
    return date(year, month + 1, min(day.day, calendar.monthrange(year, month + 1)[1]))


class DateField(ctk.CTkFrame):
    def __init__(self, app, parent, value=""):
        super().__init__(parent, fg_color="transparent")
        self.app = app
        self.input = entry(app, self, value, placeholder="YYYY-MM-DD")
        self.input.pack(side="left", fill="x", expand=True, padx=(0, 5))
        button(app, self, "Pick date", self.pick, width=68).pack(side="right")

    def get(self):
        return self.input.get().strip()

    def set(self, value):
        self.input.delete(0, "end")
        self.input.insert(0, value)

    def pick(self):
        try:
            cursor = date.fromisoformat(self.get())
        except ValueError:
            cursor = self.app.store.today()
        popup = ctk.CTkToplevel(self)
        set_window_icon(popup)
        popup.title("Select date")
        owner = self.winfo_toplevel()
        popup.transient(owner)
        popup.configure(fg_color=BG)
        popup.resizable(False, False)
        previous = self.grab_current()
        nav = ctk.CTkFrame(popup, fg_color="transparent")
        nav.pack(fill="x", padx=10, pady=8)
        grid = ctk.CTkFrame(popup, fg_color="transparent")
        grid.pack(padx=10, pady=(0, 10))

        def close():
            popup.destroy()
            if previous is not None and previous.winfo_exists():
                previous.grab_set()

        def choose(day):
            self.set(day.isoformat())
            close()

        def draw():
            title.configure(text=cursor.strftime("%B %Y"))
            for child in grid.winfo_children():
                child.destroy()
            for col, caption in enumerate(("Mo", "Tu", "We", "Th", "Fr", "Sa", "Su")):
                label(self.app, grid, caption, kind="small").grid(row=0, column=col)
            for row, week in enumerate(calendar.Calendar().monthdatescalendar(cursor.year, cursor.month), 1):
                for col, day in enumerate(week):
                    widget = button(self.app, grid, str(day.day), lambda chosen=day: choose(chosen),
                                    width=34, primary=day == cursor)
                    widget.grid(row=row, column=col, padx=1, pady=1)

        def move(offset):
            nonlocal cursor
            cursor = shift_month(cursor, offset)
            draw()

        button(self.app, nav, "‹", lambda: move(-1), width=35).pack(side="left")
        button(self.app, nav, "›", lambda: move(1), width=35).pack(side="right")
        title = label(self.app, nav, "", tone=ACCENT)
        title.pack(expand=True)
        popup.protocol("WM_DELETE_WINDOW", close)
        popup.bind("<Escape>", lambda _event: close())
        popup.bind("<Left>", lambda _event: move(-1))
        popup.bind("<Right>", lambda _event: move(1))
        draw()
        popup.wait_visibility()
        popup.grab_set()
        popup.focus_set()
