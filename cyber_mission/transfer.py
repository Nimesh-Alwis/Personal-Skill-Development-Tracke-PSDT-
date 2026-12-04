"""Portable exports and local SQLite backups."""

import csv
import json
import os
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from .progress import percent, report
from .schema import VERSION
from .store import PHASE_FIELDS, TASK_FIELDS, fields, iso

FORMAT = "cyber-mission-roadmap"
TABLES = {"settings", "phases", "tasks", "projects", "journal", "study_sessions", "recurring_completions"}
MAX_IMPORT_BYTES = 25 * 1024 * 1024


def backup(store, destination):
    destination = Path(destination)
    if destination.resolve() == store.path.resolve():
        raise ValueError("Choose a backup location outside the active database file.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=destination.parent, suffix=".sqlite3", delete=False) as file:
        staging = Path(file.name)
    try:
        with closing(sqlite3.connect(staging)) as copy:
            store.conn.backup(copy)
        os.replace(staging, destination)
    finally:
        staging.unlink(missing_ok=True)
    return destination


def automatic_backup(store):
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S_%f")
    folder = Path(store.settings()["backup_location"]).expanduser()
    return backup(store, folder / f"cyber-mission_{stamp}.sqlite3")


def restore(store, source):
    source = Path(source).resolve()
    if source == store.path.resolve():
        raise ValueError("Choose a backup file other than the active database.")
    try:
        with closing(sqlite3.connect(f"{source.as_uri()}?mode=ro", uri=True)) as copy:
            copy.execute("PRAGMA trusted_schema = OFF")
            copy.execute("BEGIN")
            version = copy.execute("PRAGMA user_version").fetchone()[0]
            objects = {(row[0], row[1]) for row in copy.execute(
                "SELECT type, name FROM sqlite_schema WHERE type IN ('table', 'view', 'trigger') "
                "AND name NOT LIKE 'sqlite_%'"
            )}
            if version != VERSION or objects != {("table", name) for name in TABLES}:
                raise ValueError("This file is not a compatible Cyber Mission database.")
            for table in TABLES:
                expected = store.rows(f"PRAGMA table_info({table})")
                actual = copy.execute(f"PRAGMA table_info({table})").fetchall()
                if actual != [tuple(row.values()) for row in expected]:
                    raise ValueError(f"The backup has an incompatible {table} table.")
            if copy.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or copy.execute(
                "PRAGMA foreign_key_check"
            ).fetchone():
                raise ValueError("This backup is damaged.")
            copy.row_factory = sqlite3.Row
            settings = dict(copy.execute("SELECT key, value FROM settings"))
            if not set(store.settings()).issubset(settings) or "initialized" not in settings:
                raise ValueError("This backup lacks required settings.")
            tasks = {row["id"]: row for row in copy.execute("SELECT * FROM tasks")}
            for task in tasks.values():
                current = task
                for _ in range(3):
                    parent_id = current["parent_id"]
                    if parent_id is None:
                        break
                    current = tasks[parent_id]
                    if current["phase_id"] != task["phase_id"] or current["recurring"]:
                        raise ValueError("The backup contains an invalid task tree.")
                else:
                    raise ValueError("The backup contains an invalid task tree.")
            safety_copy = automatic_backup(store)
            copy.backup(store.conn)
            return safety_copy
    except sqlite3.Error as error:
        raise ValueError(f"Unable to restore this database: {error}") from error


def reset(store):
    safety_copy = automatic_backup(store)
    with store.conn:
        for table in ("study_sessions", "phases", "projects", "journal", "settings"):
            store.conn.execute(f"DELETE FROM {table}")
        store._seed()
    return safety_copy


def export_roadmap(store, destination):
    phases, tasks = store.tree()
    completions = store._completion_dates()
    phase_records = {}
    task_records = {}
    for phase in phases:
        phase_records[phase["id"]] = {key: phase[key] for key in PHASE_FIELDS} | {"children": []}
    for task in tasks:
        record = {key: task[key] for key in TASK_FIELDS} | {"children": []}
        if task["id"] in completions:
            record["completions"] = completions[task["id"]]
        task_records[task["id"]] = record
    for task in tasks:
        parent = (
            phase_records[task["phase_id"]] if task["parent_id"] is None
            else task_records[task["parent_id"]]
        )
        parent["children"].append(task_records[task["id"]])
    data = {"format": FORMAT, "version": 1, "phases": list(phase_records.values())}
    Path(destination).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def import_roadmap(store, source):
    source = Path(source)
    if source.stat().st_size > MAX_IMPORT_BYTES:
        raise ValueError("Roadmap files must be 25 MB or smaller.")
    try:
        data = json.loads(source.read_text(encoding="utf-8-sig"))
    except (UnicodeError, json.JSONDecodeError, RecursionError) as error:
        raise ValueError("Choose a valid Cyber Mission roadmap JSON file.") from error
    if not isinstance(data, dict) or data.get("format") != FORMAT or data.get("version") != 1:
        raise ValueError("Choose a Cyber Mission roadmap JSON export (version 1).")
    phases = data.get("phases")
    if not isinstance(phases, list) or not phases:
        raise ValueError("The file must contain at least one phase.")

    def insert_children(items, phase_id, parent_id, depth):
        if not isinstance(items, list) or (items and depth > 3):
            raise ValueError("Each phase can contain up to three task levels.")
        for index, item in enumerate(items):
            if not isinstance(item, dict):
                raise ValueError("Each task must be an object.")
            task = fields(item, TASK_FIELDS)
            children = item.get("children", [])
            if task["recurring"] and children:
                raise ValueError("Daily recurring tasks cannot have children.")
            dates = item.get("completions", {})
            if not isinstance(dates, dict):
                raise ValueError("Invalid daily completion records.")
            if task["recurring"] or task["status"] != "Completed":
                task["completed_on"] = ""
            else:
                task["completed_on"] = task["completed_on"] or store.today().isoformat()
            if task["actual_minutes"]:
                task["actual_on"] = task["actual_on"] or store.today().isoformat()
            identifier = store._insert("tasks", dict(
                task, phase_id=phase_id, parent_id=parent_id, position=index,
            ))
            for occurrence, completed in dates.items():
                store.conn.execute("INSERT INTO recurring_completions VALUES (?,?,?)", (
                    identifier, iso(occurrence, required=True), iso(completed, required=True),
                ))
            insert_children(children, phase_id, identifier, depth + 1)

    with store.conn:
        store.conn.execute("BEGIN IMMEDIATE")
        position = store._next_position("phases")
        for index, phase in enumerate(phases, position):
            if not isinstance(phase, dict):
                raise ValueError("Each phase must be an object.")
            identifier = store._insert("phases", dict(fields(phase, PHASE_FIELDS), position=index))
            insert_children(phase.get("children", []), identifier, None, 1)
        store._validate_all_schedules()
        store._recalculate()
    return len(phases)


def export_tasks(store, destination):
    phases, tasks = store.tree()
    names = {phase["id"]: phase["title"] for phase in phases}
    dates = store._completion_dates()
    timer_seconds = report(store)["timer_seconds_by_task"]
    columns = ["id", "phase", "phase_id", "parent_id", *TASK_FIELDS, "position",
               "timer_seconds", "daily_completions"]
    with Path(destination).open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()
        for task in tasks:
            row = dict(task, phase=names[task["phase_id"]],
                       timer_seconds=timer_seconds[task["id"]],
                       daily_completions=json.dumps(dates.get(task["id"], {}), sort_keys=True))
            # Prevent spreadsheet programs from treating user-entered text as a formula.
            writer.writerow({
                key: "'" + value if isinstance(value, str) and value.lstrip().startswith(
                    ("=", "+", "-", "@")
                ) else value for key, value in row.items()
            })


def export_journal(store, destination, entries=None):
    if entries is None:
        entries = store.rows("SELECT * FROM journal ORDER BY day DESC, id DESC")
    lines = ["# Learning journal", ""]
    for entry in entries:
        lines.extend([f'## {entry["day"]} · {entry["title"]}', ""])
        for key, label in (
            ("understood", "What I understood"), ("exercises", "Practical exercises"),
            ("problems", "Problems"), ("solutions", "Solutions"), ("commands", "Commands"),
            ("resources", "Resources"), ("minutes", "Time spent (minutes)"),
            ("tomorrow", "Tomorrow’s goals"),
        ):
            lines.extend([f"### {label}", "", str(entry[key]), ""])
    Path(destination).write_text("\n".join(lines), encoding="utf-8")


def export_progress(store, destination):
    stats = report(store)
    totals = stats["totals"]
    done, total = totals["Completed"], totals["total"]
    seconds = sum(stats["seconds_by_day"].values())
    lines = [
        "# Cyber Mission progress", "", f"Date: {store.today().isoformat()}", "",
        f"- Completion: {done}/{total} ({percent(done, total):.1f}%)",
        f"- Remaining: {total - done}", f'- In progress: {totals["In Progress"]}',
        f'- Overdue: {totals["overdue"]}', f"- Study time: {seconds / 3600:.2f} hours",
        f'- Days remaining: {stats["days_remaining"]}', "", "## Phases", "",
    ]
    for phase in stats["phases"]:
        counts = stats["by_phase"][phase["id"]]
        done, total = counts["Completed"], counts["total"]
        lines.append(f'- {phase["title"]}: {done}/{total} ({percent(done, total):.1f}%)')
    Path(destination).write_text("\n".join(lines) + "\n", encoding="utf-8")
