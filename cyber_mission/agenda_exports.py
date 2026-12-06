"""Exports of active time blocks and deadlines."""
import csv
from datetime import timedelta
from pathlib import Path

from .agenda import calendar_items
from .visibility import planned_blocks


def export_agenda(store, path, days=60):
    first = store.today()
    last = first + timedelta(days=days - 1)
    rows = calendar_items(store, first.isoformat(), last.isoformat())
    blocks = planned_blocks(store, first.isoformat(), last.isoformat())
    with Path(path).open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(("Date", "Type", "Title", "Project", "Time", "Status"))
        for day, tasks in sorted(rows.items()):
            for task in tasks:
                title = safe_cell(task["title"])
                project = safe_cell(task["project"] or "")
                if task["due_date"] == day:
                    writer.writerow((day, "Deadline", title, project, task["due_time"], task["status"]))
                if task["scheduled_date"] == day:
                    writer.writerow((day, "Scheduled", title, project, "", task["status"]))
        for block in blocks:
            writer.writerow((block["day"], "Work block", safe_cell(block["title"]), "", block["clock"], ""))


def safe_cell(value):
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value
