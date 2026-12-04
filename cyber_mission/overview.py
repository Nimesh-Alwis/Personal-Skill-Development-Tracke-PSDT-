"""Dashboard and Matplotlib analytics."""

from collections import Counter
from datetime import date

import customtkinter as ctk
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.dates import AutoDateLocator, ConciseDateFormatter
from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator

from .progress import percent, report, weekly
from .store import DAY
from .widgets import ACCENT, BORDER, CARD, ERROR, MUTED, SUCCESS, TEXT, WARNING, button, card, color, entry, label


def metric(app, parent, caption, value, tone=TEXT, detail=""):
    frame = card(parent)
    label(app, frame, caption, kind="small", tone=MUTED).pack(anchor="w", padx=14, pady=(10, 1))
    label(app, frame, str(value), kind="metric", tone=tone).pack(anchor="w", padx=14, pady=(0, 3))
    if detail:
        label(app, frame, detail, kind="small", tone=MUTED).pack(anchor="w", padx=14, pady=(0, 7))
    return frame


def section(app, parent, title):
    frame = card(parent)
    label(app, frame, title, kind="heading").pack(anchor="w", padx=15, pady=(12, 5))
    return frame


def phase_bars(app, parent, stats):
    frame = section(app, parent, "Progress by phase")
    for phase in stats["phases"]:
        counts = stats["by_phase"][phase["id"]]
        completed, total = counts["Completed"], counts["total"]
        row = ctk.CTkFrame(frame, fg_color="transparent")
        row.pack(fill="x", padx=15, pady=(4, 0))
        text = label(app, row, phase["title"], kind="small", anchor="w", justify="left")
        text.pack(side="left", fill="x", expand=True)
        text.bind("<Configure>", lambda event, widget=text: widget.configure(wraplength=max(70, event.width)))
        label(app, row, f"{completed}/{total}", kind="small", tone=MUTED).pack(side="right", padx=(5, 0))
        bar = ctk.CTkProgressBar(
            frame, height=7, fg_color=BORDER, progress_color=ACCENT, corner_radius=5,
        )
        bar.pack(fill="x", padx=15, pady=(0, 7))
        bar.set(percent(completed, total) / 100)
    if not stats["phases"]:
        label(app, frame, "No phases yet", tone=MUTED).pack(anchor="w", padx=15, pady=10)
    return frame


def chart(app, parent, title, draw, *, height=2.35):
    frame = section(app, parent, title)
    fig = Figure(figsize=(4.2, height), dpi=95, facecolor=color(CARD), layout="constrained")
    axis = fig.add_subplot(111)
    axis.set_facecolor(color(CARD))
    axis.tick_params(colors=color(MUTED), labelsize=8, length=0)
    for spine in axis.spines.values():
        spine.set_visible(False)
    draw(axis)
    canvas = FigureCanvasTkAgg(fig, master=frame)
    canvas.get_tk_widget().configure(height=int(height * 95), highlightthickness=0)
    canvas.get_tk_widget().pack(fill="both", expand=True, padx=9, pady=(0, 9))
    canvas.draw()
    return frame


def empty(axis, text):
    axis.set_axis_off()
    axis.text(0.5, 0.5, text, color=color(MUTED), ha="center", va="center", transform=axis.transAxes)


def weekly_draw(axis, counts, today=None):
    weeks = weekly(counts)
    if today:
        week = today - today.weekday() * DAY
        for offset in range(5):
            weeks.setdefault((week - 7 * offset * DAY).isoformat(), 0)
    if not any(weeks.values()):
        empty(axis, "No tasks completed in this period")
        return
    if len(weeks) > 12:
        timeline(axis, weeks, "Tasks", bar=True)
        return
    days = sorted(weeks)
    axis.bar(range(len(days)), [weeks[day] for day in days], color=color(ACCENT), width=0.58)
    axis.set_xticks(range(len(days)), [day[5:] for day in days], rotation=25 if len(days) > 7 else 0)
    axis.yaxis.set_major_locator(MaxNLocator(integer=True))
    axis.grid(axis="y", color=color(BORDER), linewidth=0.6)
    axis.set_axisbelow(True)


def timeline(axis, counts, units, *, bar=False):
    if not any(counts.values()):
        empty(axis, "No activity in this period")
        return
    days = sorted(counts)
    dates = [date.fromisoformat(day) for day in days]
    values = [counts[day] for day in days]
    if bar:
        axis.bar(dates, values, color=color(ACCENT), width=0.75 if units != "Tasks" else 0.85)
    else:
        axis.plot(dates, values, color=color(ACCENT), marker="o", markersize=3)
    axis.set_ylim(bottom=0)
    axis.set_ylabel(units, color=color(MUTED), fontsize=8)
    if units == "Tasks":
        axis.yaxis.set_major_locator(MaxNLocator(integer=True))
    if len(dates) == 1:
        axis.set_xlim(dates[0] - 2 * DAY, dates[0] + 2 * DAY)
    dates_axis(axis)


def dates_axis(axis):
    locator = AutoDateLocator(minticks=3, maxticks=6)
    axis.xaxis.set_major_locator(locator)
    axis.xaxis.set_major_formatter(ConciseDateFormatter(locator))
    axis.xaxis.get_offset_text().set(color=color(MUTED), fontsize=7)
    axis.grid(axis="y", color=color(BORDER), linewidth=0.6)
    axis.set_axisbelow(True)


def donut(axis, totals):
    done, total = totals["Completed"], totals["total"]
    if not total:
        empty(axis, "No tasks in this period")
        return
    axis.pie([done, total - done], colors=[color(SUCCESS), color(BORDER)],
             startangle=90, counterclock=False, wedgeprops={"width": 0.24, "linewidth": 0})
    axis.text(0, 0.09, f"{percent(done, total):.0f}%", ha="center", va="center",
              color=color(TEXT), fontsize=22, fontweight="bold")
    axis.text(0, -0.19, f"{done} of {total} complete", ha="center", va="center",
              color=color(MUTED), fontsize=9)


def categories(axis, seconds):
    if not seconds:
        empty(axis, "No study time in this period")
        return
    values = sorted(seconds.items(), key=lambda pair: pair[1], reverse=True)
    if len(values) > 6:
        values = [*values[:5], ("Other categories", sum(seconds for _, seconds in values[5:]))]
    values.reverse()
    axis.barh(range(len(values)), [value / 3600 for _, value in values], color=color(ACCENT))
    labels = [name if len(name) <= 24 else name[:22] + "…" for name, _ in values]
    axis.set_yticks(range(len(values)), labels)
    axis.set_xlabel("Hours", fontsize=8, color=color(MUTED))
    axis.grid(axis="x", color=color(BORDER), linewidth=0.6)
    axis.set_axisbelow(True)


def planned_vs_done(axis, planned, completed):
    days = sorted(planned.keys() | completed.keys())
    if not days:
        empty(axis, "No planned or completed tasks in this period")
        return
    dates = [date.fromisoformat(day) for day in days]
    for name, data, paint in (("Planned", planned, ACCENT), ("Completed", completed, SUCCESS)):
        total, values = 0, []
        for day in days:
            total += data[day]
            values.append(total)
        axis.step(dates, values, where="post", label=name, color=color(paint), marker="o" if len(days) == 1 else None)
    axis.set_ylim(bottom=0)
    if len(dates) == 1:
        axis.set_xlim(dates[0] - 2 * DAY, dates[0] + 2 * DAY)
    axis.yaxis.set_major_locator(MaxNLocator(integer=True))
    dates_axis(axis)
    axis.legend(loc="upper left", frameon=False, fontsize=8, labelcolor=color(TEXT))


def short_list(app, parent, title, items, note, empty_text, destination):
    frame = section(app, parent, title)
    for row in items[:5]:
        display = label(app, frame, row["title"], kind="small", justify="left", anchor="w")
        display.pack(fill="x", padx=15, pady=(4, 0))
        display.bind("<Configure>", lambda event, widget=display: widget.configure(wraplength=max(100, event.width)))
        label(app, frame, note(row), kind="small", tone=MUTED).pack(anchor="w", padx=15)
    if not items:
        label(app, frame, empty_text, kind="small", tone=MUTED).pack(anchor="w", padx=15, pady=7)
    button(app, frame, "View tasks", lambda: app.show(destination)).pack(anchor="w", padx=15, pady=(9, 11))
    return frame


class Dashboard:
    def __init__(self, app, parent):
        self.app = app
        self.scroll = app.scroll_page(parent)
        self.refresh()

    def refresh(self, **_ignored):
        app = self.app
        p = self.scroll
        for child in p.winfo_children():
            child.destroy()
        for column in range(4):
            p.columnconfigure(column, weight=1, uniform="dashboard")
        data = report(app.store)
        counts = data["totals"]
        today = app.store.today()
        hours = data["seconds_by_day"][today.isoformat()] / 3600
        target = int(app.store.settings()["daily_target"]) / 60
        metrics = (
            ("Overall completion", f'{percent(counts["Completed"], counts["total"]):.1f}%', ACCENT, ""),
            ("Total tasks", counts["total"], TEXT, ""),
            ("Completed", counts["Completed"], SUCCESS, ""),
            ("Days remaining", data["days_remaining"], TEXT, ""),
            ("Pending", counts["Not Started"] + counts["On Hold"], TEXT, ""),
            ("In progress", counts["In Progress"], WARNING, ""),
            ("Overdue", counts["overdue"], ERROR, ""),
            ("Today’s study", f"{hours:.2f} h", ACCENT, f"{target:g} h daily target"),
        )
        for index, (caption, value, tone, detail) in enumerate(metrics):
            metric(app, p, caption, value, tone, detail).grid(
                row=index // 4, column=index % 4, sticky="nsew", padx=5, pady=5,
            )
        current = section(app, p, "Current phase")
        current.grid(row=2, column=0, columnspan=4, sticky="ew", padx=5, pady=5)
        label(app, current, data["current_phase"], tone=ACCENT).pack(anchor="w", padx=15)
        total_hours = sum(data["seconds_by_day"].values()) / 3600
        label(app, current, f"{total_hours:.2f} total study hours", kind="small", tone=MUTED).pack(
            anchor="w", padx=15, pady=(2, 10),
        )
        phase_bars(app, p, data).grid(row=3, column=0, columnspan=2, sticky="nsew", padx=5, pady=5)
        chart(app, p, "Weekly completions", lambda axis: weekly_draw(axis, data["completed_by_day"], today)).grid(
            row=3, column=2, columnspan=2, sticky="nsew", padx=5, pady=5,
        )
        short_list(app, p, "Today’s tasks", data["today_tasks"], lambda unit: unit["status"],
                   "No tasks scheduled today", "Today’s Tasks").grid(
                       row=4, column=0, columnspan=2, sticky="nsew", padx=5, pady=5,
                   )
        short_list(app, p, "Upcoming deadlines", data["upcoming"], lambda unit: unit["due"],
                   "No upcoming deadlines", "All Tasks").grid(
                       row=4, column=2, columnspan=2, sticky="nsew", padx=5, pady=5,
                   )
        short_list(app, p, "Recently completed", data["recent"], lambda unit: unit["completed_on"],
                   "No completions yet", "All Tasks").grid(
                       row=5, column=0, columnspan=4, sticky="ew", padx=5, pady=5,
                   )


class Analytics:
    def __init__(self, app, parent):
        self.app = app
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(1, weight=1)
        filters = app.line(parent, 0)
        label(app, filters, "From", tone=MUTED).pack(side="left", padx=(0, 5))
        self.first = entry(app, filters, width=112, placeholder="YYYY-MM-DD")
        self.first.pack(side="left", padx=(0, 8))
        label(app, filters, "To", tone=MUTED).pack(side="left", padx=(0, 5))
        self.last = entry(app, filters, width=112, placeholder="YYYY-MM-DD")
        self.last.pack(side="left", padx=(0, 8))
        button(app, filters, "Apply", lambda: app.action(self.refresh, refresh=False), primary=True).pack(side="left")
        button(app, filters, "Clear", self.clear).pack(side="left", padx=6)
        self.scroll = app.scroll_page(parent, row=1)
        self.refresh()

    def clear(self):
        self.first.delete(0, "end")
        self.last.delete(0, "end")
        self.refresh()

    def refresh(self, **_ignored):
        app, p = self.app, self.scroll
        stats = report(app.store, self.first.get().strip(), self.last.get().strip())
        for child in p.winfo_children():
            child.destroy()
        for index in range(2):
            p.columnconfigure(index, weight=1, uniform="analytics")
        totals = stats["totals"]
        remaining = totals["total"] - totals["Completed"]
        metric(app, p, "Remaining tasks", remaining, WARNING,
               f'{totals["overdue"]} overdue · {totals["In Progress"]} in progress').grid(
                   row=0, column=0, columnspan=2, sticky="ew", padx=5, pady=5,
               )
        chart(app, p, "Overall completion", lambda axis: donut(axis, totals)).grid(
            row=1, column=0, sticky="nsew", padx=5, pady=5,
        )
        phase_bars(app, p, stats).grid(row=1, column=1, sticky="nsew", padx=5, pady=5)
        charts = (
            ("Tasks completed by day", lambda axis: timeline(axis, stats["completed_by_day"], "Tasks", bar=True)),
            ("Weekly completed tasks", lambda axis: weekly_draw(axis, stats["completed_by_day"])),
            ("Study hours by category", lambda axis: categories(axis, stats["seconds_by_category"])),
            ("Daily study time", lambda axis: timeline(
                axis, Counter({day: seconds / 3600 for day, seconds in stats["seconds_by_day"].items()}), "Hours")),
            ("Completed vs. planned", lambda axis: planned_vs_done(
                axis, stats["planned_by_day"], stats["completed_by_day"])),
        )
        for index, (title, draw) in enumerate(charts):
            chart(app, p, title, draw).grid(
                row=2 + index // 2, column=index % 2, columnspan=2 if index == 4 else 1,
                sticky="nsew", padx=5, pady=5,
            )
