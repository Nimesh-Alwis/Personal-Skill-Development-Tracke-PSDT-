"""SQLite storage and the rules that keep the task tree consistent."""

import json
import os
import sqlite3
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

from .schema import SCHEMA, VERSION

STATUSES = ("Not Started", "In Progress", "Completed", "On Hold")
PRIORITIES = ("Critical", "High", "Medium", "Low")
PHASE_FIELDS = dict(title="", description="", start_date="", due_date="")
TASK_FIELDS = dict(
    **PHASE_FIELDS, status="Not Started", priority="Medium", estimate_minutes=0,
    actual_minutes=0, actual_on="", completed_on="", notes="", resources="", tags="", recurring=0,
)
PROJECT_FIELDS = dict(
    **PHASE_FIELDS, technologies="", github="", progress=0, checklist="[]",
    notes="", files="", status="Not Started",
)
JOURNAL_FIELDS = dict(
    day="", title="", understood="", exercises="", problems="", solutions="",
    commands="", resources="", minutes=0, tomorrow="",
)
PROJECTS = (
    "Custom Chromium Browser", "CTF Platform", "Password Manager", "Mini SOC Home Lab",
    "Digital Forensics Toolkit", "Cyber Warfare Research",
    "Sri Lanka Conflict-Related Cyber Activity Research", "Personal Portfolio Website",
)
DAY = timedelta(days=1)


def app_folder():
    override = os.environ.get("CYBER_MISSION_DATA_DIR")
    if override:
        return Path(override)
    return Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local" / "share")) / "Cyber Mission"


def iso(value, label="Date", required=False):
    if value == "" and not required:
        return ""
    try:
        parsed = date.fromisoformat(value)
        if parsed.isoformat() == value and 1900 <= parsed.year <= 9998:
            return value
    except (ValueError, TypeError):
        pass
    raise ValueError(f"{label} must be a date in YYYY-MM-DD format (1900–9998).")


def duration(value, label, low=0, high=10_000_000):
    try:
        if isinstance(value, bool) or not isinstance(value, (str, int)):
            raise ValueError
        number = int(value)
        if low <= number <= high:
            return number
    except (TypeError, ValueError):
        pass
    raise ValueError(f"{label} must be a whole number from {low} to {high}.")


def fields(values, defaults):
    result = {}
    for key, default in defaults.items():
        value = values.get(key, default)
        label = key.replace("_", " ").capitalize()
        if key in ("start_date", "due_date", "completed_on", "actual_on", "day"):
            value = iso(value, label, required=key == "day")
        elif key == "recurring":
            if value not in (0, 1, False, True) or type(value) not in (int, bool):
                raise ValueError("Daily repeat must be true or false.")
            value = int(value)
        elif isinstance(default, int):
            value = duration(value, label, high=100 if key == "progress" else 10_000_000)
        elif not isinstance(value, str):
            raise ValueError(f"{label} must be text.")
        result[key] = value.strip() if isinstance(value, str) else value
    if not result["title"]:
        raise ValueError("Enter a title.")
    if result.get("start_date") and result.get("due_date"):
        if result["start_date"] > result["due_date"]:
            raise ValueError("Due date must be on or after the start date.")
    if "status" in result and result["status"] not in STATUSES:
        raise ValueError("Select a valid status.")
    if "priority" in result and result["priority"] not in PRIORITIES:
        raise ValueError("Select a valid priority.")
    if "checklist" in result:
        validate_checklist(result["checklist"])
    return result


def validate_checklist(encoded):
    items = json.loads(encoded)
    if not isinstance(items, list) or any(
        not isinstance(item, dict) or not isinstance(item.get("text"), str)
        or not item["text"].strip() or type(item.get("done")) is not bool for item in items
    ):
        raise ValueError("Invalid project checklist.")
    return items


def schedule(task, phase, settings):
    start = task["start_date"] or phase["start_date"] or settings["roadmap_start"]
    end = task["due_date"] or phase["due_date"] or settings["roadmap_deadline"]
    return start, end


def validate_schedule(task, phase, settings):
    start, end = schedule(task, phase, settings)
    if end < start:
        raise ValueError("A daily task needs an end date on or after its start date.")
    if (date.fromisoformat(end) - date.fromisoformat(start)).days >= 3660:
        raise ValueError("A daily task can span up to 3,660 days.")


class Store:
    def __init__(self, path=None, today=date.today):
        self.path = Path(path) if path is not None else app_folder() / "cyber_mission.sqlite3"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.today = today
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        version = self.conn.execute("PRAGMA user_version").fetchone()[0]
        if version not in (0, VERSION):
            self.conn.close()
            raise ValueError("This database was created with an unsupported version of Cyber Mission.")
        self.conn.executescript(SCHEMA)
        with self.conn:
            # The transaction includes the first-launch flag and the entire seed.
            self.conn.execute("BEGIN IMMEDIATE")
            if self.conn.execute("SELECT 1 FROM settings WHERE key='initialized'").fetchone() is None:
                self._seed()
            self.conn.execute(f"PRAGMA user_version = {VERSION}")

    def close(self):
        self.conn.close()

    def rows(self, query, args=()):
        return [dict(row) for row in self.conn.execute(query, args)]

    def row(self, table, identifier):
        # Table and column names are internal constants. User values always use placeholders.
        result = self.rows(f"SELECT * FROM {table} WHERE id = ?", (identifier,))
        if not result:
            raise ValueError("This item no longer exists.")
        return result[0]

    def settings(self):
        return {row["key"]: row["value"] for row in self.rows("SELECT * FROM settings")}

    def _insert(self, table, values):
        columns = ", ".join(values)
        placeholders = ", ".join("?" for _ in values)
        return self.conn.execute(
            f"INSERT INTO {table} ({columns}) VALUES ({placeholders})", tuple(values.values())
        ).lastrowid

    def _update(self, table, identifier, values):
        assignments = ", ".join(f"{column} = ?" for column in values)
        self.conn.execute(
            f"UPDATE {table} SET {assignments} WHERE id = ?", (*values.values(), identifier)
        )

    def _set_settings(self, values):
        self.conn.executemany(
            "INSERT INTO settings (key,value) VALUES (?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            ((key, str(value)) for key, value in values.items()),
        )

    def _seed(self):
        start = self.today()
        end = start + 34 * DAY
        self._set_settings(dict(
            display_name="", roadmap_start=start.isoformat(), roadmap_deadline=end.isoformat(),
            daily_target=300, theme="Dark", font_size=14, default_priority="Medium",
            notifications=1, backup_location=str(self.path.parent / "backups"),
        ))
        roadmap = json.loads(Path(__file__).with_name("roadmap.json").read_text(encoding="utf-8"))
        for index, phase in enumerate(roadmap):
            daily = index == 5
            first = start + (0 if daily else 7 * index) * DAY
            last = end if daily else first + 6 * DAY
            phase_id = self._insert("phases", dict(
                title=phase["title"], start_date=first.isoformat(),
                due_date=last.isoformat(), position=index,
            ))
            total = sum(len(group["children"]) for main in phase["children"] for group in main["children"])
            current = 0
            for main_order, main in enumerate(phase["children"]):
                main_id = self._insert("tasks", dict(
                    phase_id=phase_id, title=main["title"], position=main_order,
                ))
                for group_order, group in enumerate(main["children"]):
                    group_id = self._insert("tasks", dict(
                        phase_id=phase_id, parent_id=main_id, title=group["title"], position=group_order,
                    ))
                    for leaf_order, title in enumerate(group["children"]):
                        planned = first + (current * 7 // total) * DAY
                        self._insert("tasks", dict(
                            phase_id=phase_id, parent_id=group_id, title=title, position=leaf_order,
                            start_date="" if daily else planned.isoformat(),
                            due_date="" if daily else planned.isoformat(),
                            recurring=int(daily), estimate_minutes=(10, 10, 15)[leaf_order]
                            if daily and leaf_order < 3 else 0,
                        ))
                        current += 1
        for name in PROJECTS:
            self._insert("projects", dict(title=name))
        self._set_settings({"initialized": 1})

    def tree(self):
        return (
            self.rows("SELECT * FROM phases ORDER BY position, id"),
            self.rows("SELECT * FROM tasks ORDER BY position, id"),
        )

    def _next_position(self, table, phase_id=None, parent_id=None):
        if table == "phases":
            row = self.conn.execute("SELECT COALESCE(MAX(position), -1) + 1 FROM phases")
        else:
            row = self.conn.execute(
                "SELECT COALESCE(MAX(position), -1) + 1 FROM tasks WHERE phase_id=? AND parent_id IS ?",
                (phase_id, parent_id),
            )
        return row.fetchone()[0]

    def save_phase(self, values, identifier=None):
        record = fields(values, PHASE_FIELDS)
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            if identifier is None:
                return self._insert("phases", dict(record, position=self._next_position("phases")))
            self.row("phases", identifier)
            self._update("phases", identifier, record)
            self._validate_all_schedules()
            self._recalculate()
        return identifier

    def _ancestor_depth(self, phase_id, parent_id, moving_id=None):
        depth = 1
        while parent_id is not None:
            if parent_id == moving_id:
                raise ValueError("A task cannot be its own parent or move inside its descendants.")
            parent = self.row("tasks", parent_id)
            if parent["phase_id"] != phase_id:
                raise ValueError("The parent must belong to the selected phase.")
            if parent["recurring"]:
                raise ValueError("A daily recurring task cannot contain child tasks.")
            parent_id = parent["parent_id"]
            depth += 1
            if depth > 3:
                raise ValueError("The roadmap supports a phase and up to three task levels.")
        return depth

    def subtree(self, identifier):
        return self.rows(
            """WITH RECURSIVE branch(id, level) AS (
                   SELECT ?, 0 UNION ALL
                   SELECT tasks.id, branch.level + 1 FROM tasks JOIN branch ON tasks.parent_id=branch.id
               ) SELECT tasks.*, branch.level FROM branch JOIN tasks USING (id)
                 ORDER BY branch.level, tasks.position, tasks.id""",
            (identifier,),
        )

    def save_task(self, phase_id, parent_id, values, identifier=None):
        record = fields(values, TASK_FIELDS)
        record["actual_on"] = (record["actual_on"] or self.today().isoformat()) if record["actual_minutes"] else ""
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            self.row("phases", phase_id)
            depth = self._ancestor_depth(phase_id, parent_id, identifier)
            existing = self.row("tasks", identifier) if identifier is not None else None
            branch = self.subtree(identifier) if existing else []
            if branch and depth + branch[-1]["level"] > 3:
                raise ValueError("This move would exceed the four roadmap levels.")
            if record["recurring"] and len(branch) > 1:
                raise ValueError("Daily repeat is available for tasks without children.")
            if record["recurring"]:
                record.update(status="Not Started", completed_on="")
            elif existing and existing["recurring"] and record["status"] == existing["status"]:
                record.update(status="Not Started", completed_on="")
            elif record["status"] == "Completed":
                record["completed_on"] = record["completed_on"] or self.today().isoformat()
            else:
                record["completed_on"] = ""
            record.update(phase_id=phase_id, parent_id=parent_id)
            if existing is None or (phase_id, parent_id) != (existing["phase_id"], existing["parent_id"]):
                record["position"] = self._next_position("tasks", phase_id, parent_id)
            if existing is None:
                identifier = self._insert("tasks", record)
            else:
                self._update("tasks", identifier, record)
                if phase_id != existing["phase_id"]:
                    self.conn.executemany(
                        "UPDATE tasks SET phase_id=? WHERE id=?",
                        ((phase_id, child["id"]) for child in branch[1:]),
                    )
                if parent_id != existing["parent_id"]:
                    self._reopen_empty_parent(existing["parent_id"])
            self._validate_all_schedules()
            self._recalculate()
        return identifier

    def _validate_all_schedules(self):
        phases, tasks = self.tree()
        by_id = {phase["id"]: phase for phase in phases}
        settings = self.settings()
        for task in tasks:
            if task["recurring"]:
                validate_schedule(task, by_id[task["phase_id"]], settings)

    def _completion_dates(self):
        dates = defaultdict(dict)
        for row in self.rows("SELECT * FROM recurring_completions"):
            dates[row["task_id"]][row["occurrence_date"]] = row["completed_on"]
        return dates

    def _recalculate(self):
        phases, tasks = self.tree()
        settings = self.settings()
        phase_by_id = {phase["id"]: phase for phase in phases}
        date_records = self._completion_dates()
        children = defaultdict(list)
        for task in tasks:
            children[task["parent_id"]].append(task)

        def visit(task):
            descendants = children[task["id"]]
            if not descendants and not task["recurring"]:
                return task["status"], task["completed_on"]
            if descendants:
                states = [visit(child) for child in descendants]
                if all(status == "Completed" for status, _ in states):
                    status, completed = "Completed", max(when for _, when in states)
                elif all(status == "On Hold" for status, _ in states):
                    status, completed = "On Hold", ""
                elif all(status == "Not Started" for status, _ in states):
                    status, completed = ("In Progress" if task["status"] == "Completed" else task["status"]), ""
                else:
                    status, completed = "In Progress", ""
            else:
                first, last = schedule(task, phase_by_id[task["phase_id"]], settings)
                planned = (date.fromisoformat(last) - date.fromisoformat(first)).days + 1
                done = [when for day, when in date_records[task["id"]].items() if first <= day <= last]
                status = "Completed" if len(done) == planned else ("In Progress" if done else "Not Started")
                completed = max(done) if status == "Completed" else ""
            if (task["status"], task["completed_on"]) != (status, completed):
                self._update("tasks", task["id"], dict(status=status, completed_on=completed))
            return status, completed

        for task in children[None]:
            visit(task)

    def set_completed(self, identifier, completed, day=None):
        today = self.today().isoformat()
        occurrence = iso(day or today, required=True)
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            branch = self.subtree(identifier)
            if not branch:
                raise ValueError("This task no longer exists.")
            parent_ids = {row["parent_id"] for row in branch[1:]}
            phase = self.row("phases", branch[0]["phase_id"])
            settings = self.settings()
            for task in branch:
                if task["id"] in parent_ids:
                    if not completed:
                        self._update("tasks", task["id"], dict(status="In Progress", completed_on=""))
                    continue
                if task["recurring"]:
                    first, last = schedule(task, phase, settings)
                    if not (first <= occurrence <= last or self.conn.execute(
                        "SELECT 1 FROM recurring_completions WHERE task_id=? AND occurrence_date=?",
                        (task["id"], occurrence),
                    ).fetchone()):
                        continue
                    if completed:
                        self.conn.execute(
                            "INSERT OR IGNORE INTO recurring_completions VALUES (?,?,?)",
                            (task["id"], occurrence, today),
                        )
                    else:
                        self.conn.execute(
                            "DELETE FROM recurring_completions WHERE task_id=? AND occurrence_date=?",
                            (task["id"], occurrence),
                        )
                elif completed and task["status"] != "Completed":
                    self._update("tasks", task["id"], dict(status="Completed", completed_on=today))
                elif not completed and task["status"] == "Completed":
                    self._update("tasks", task["id"], dict(status="In Progress", completed_on=""))
            self._recalculate()

    def delete(self, table, identifier):
        if table not in ("phases", "tasks", "projects", "journal"):
            raise ValueError("Unsupported item.")
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            item = self.row(table, identifier)
            self.conn.execute(f"DELETE FROM {table} WHERE id=?", (identifier,))
            if table == "tasks":
                # The former parent is now a leaf if its final child was removed.
                self._reopen_empty_parent(item["parent_id"])
                self._recalculate()

    def _reopen_empty_parent(self, parent_id):
        if parent_id is not None and not self.conn.execute(
            "SELECT 1 FROM tasks WHERE parent_id=?", (parent_id,)
        ).fetchone():
            self.conn.execute(
                "UPDATE tasks SET status='In Progress', completed_on='' WHERE id=? AND status='Completed'",
                (parent_id,),
            )

    def reorder(self, table, identifier, offset):
        if table not in ("phases", "tasks") or offset not in (-1, 1):
            raise ValueError("Unsupported move.")
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            item = self.row(table, identifier)
            if table == "phases":
                siblings = self.rows("SELECT id FROM phases ORDER BY position, id")
            else:
                siblings = self.rows(
                    "SELECT id FROM tasks WHERE phase_id=? AND parent_id IS ? ORDER BY position, id",
                    (item["phase_id"], item["parent_id"]),
                )
            ids = [row["id"] for row in siblings]
            index = ids.index(identifier)
            target = index + offset
            if 0 <= target < len(ids):
                ids[index], ids[target] = ids[target], ids[index]
                self.conn.executemany(
                    f"UPDATE {table} SET position=? WHERE id=?", enumerate(ids)
                )

    def duplicate(self, identifier):
        mapping = {}
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            branch = self.subtree(identifier)
            if not branch:
                raise ValueError("This task no longer exists.")
            for task in branch:
                record = {key: task[key] for key in TASK_FIELDS}
                record.update(status="Not Started", completed_on="", actual_minutes=0, actual_on="")
                if task["id"] == identifier:
                    record["title"] += " (copy)"
                parent_id = mapping.get(task["parent_id"], task["parent_id"])
                record.update(
                    phase_id=task["phase_id"], parent_id=parent_id,
                    position=self._next_position("tasks", task["phase_id"], parent_id),
                )
                mapping[task["id"]] = self._insert("tasks", record)
            self._recalculate()
        return mapping[identifier]

    def save_project(self, values, identifier=None):
        return self._save_record("projects", fields(values, PROJECT_FIELDS), identifier)

    def save_journal(self, values, identifier=None):
        return self._save_record("journal", fields(values, JOURNAL_FIELDS), identifier)

    def _save_record(self, table, record, identifier):
        with self.conn:
            if identifier is None:
                return self._insert(table, record)
            self.row(table, identifier)
            self._update(table, identifier, record)
        return identifier

    def add_sessions(self, task_id, segments):
        category = "General study"
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            if task_id is not None:
                phase = self.conn.execute(
                    "SELECT phases.title FROM tasks JOIN phases ON phases.id=tasks.phase_id WHERE tasks.id=?",
                    (task_id,),
                ).fetchone()
                if phase:
                    category = phase["title"]
                else:
                    task_id = None
            self.conn.executemany(
                "INSERT INTO study_sessions (task_id,day,seconds,category) VALUES (?,?,?,?)",
                ((task_id, day, seconds, category) for day, seconds in segments.items() if seconds > 0),
            )

    def save_settings(self, values, shift=False):
        start = iso(values["roadmap_start"], "Roadmap start", required=True)
        end = iso(values["roadmap_deadline"], "Roadmap deadline", required=True)
        if end < start:
            raise ValueError("Roadmap deadline must be on or after the start date.")
        target = duration(values["daily_target"], "Daily target (minutes)", 300, 360)
        size = duration(values["font_size"], "Font size", 11, 22)
        if values["theme"] not in ("Dark", "Light") or values["default_priority"] not in PRIORITIES:
            raise ValueError("Select a valid theme and priority.")
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            old = self.settings()
            if shift:
                delta = date.fromisoformat(start) - date.fromisoformat(old["roadmap_start"])
                for table in ("phases", "tasks"):
                    for row in self.rows(f"SELECT * FROM {table}"):
                        dates = {}
                        for key in ("start_date", "due_date"):
                            if row[key]:
                                try:
                                    new_date = (date.fromisoformat(row[key]) + delta).isoformat()
                                except OverflowError as error:
                                    raise ValueError("Schedule shift moves a date out of range.") from error
                                dates[key] = iso(new_date)
                        if table == "phases" and row["start_date"] == old["roadmap_start"] and row["due_date"] == old["roadmap_deadline"]:
                            dates["due_date"] = end
                        if dates:
                            self._update(table, row["id"], dates)
            self._set_settings(dict(
                display_name=values["display_name"].strip(), roadmap_start=start,
                roadmap_deadline=end, daily_target=target, theme=values["theme"], font_size=size,
                default_priority=values["default_priority"], notifications=int(bool(values["notifications"])),
                backup_location=values["backup_location"].strip() or old["backup_location"],
            ))
            self._validate_all_schedules()
            self._recalculate()
