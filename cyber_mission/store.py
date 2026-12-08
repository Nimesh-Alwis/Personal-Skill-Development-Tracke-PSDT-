"""SQLite storage and the rules that keep the task tree consistent."""

import json
import os
import sqlite3
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

from .schema import SCHEMA, VERSION
from .migrations import migrate_v1, seed_metadata
from .migration_v3 import migrate_v2, seed_v3
from .migration_v4 import migrate_v3
from .planning import clock, normalize_rule, occurrence_dates, preferred_zone, deadline_rules

STATUSES = ("Not Started", "In Progress", "Completed", "On Hold")
PRIORITIES = ("Critical", "High", "Medium", "Low")
PHASE_FIELDS = dict(title="", description="", start_date="", due_date="")
TASK_FIELDS = dict(
    **PHASE_FIELDS, status="Not Started", priority="Medium", estimate_minutes=0,
    actual_minutes=0, actual_on="", completed_on="", notes="", resources="", tags="", recurring=0,
)
PLANNING_FIELDS = dict(scheduled_date="", due_time="", recurrence_rule="", repeat_until="", repeat_from="",
                       daily_priority=0)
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
    phase = phase or {}
    start = (task["start_date"] or task.get("scheduled_date") or phase.get("start_date")
             or task.get("repeat_from") or task["due_date"] or task.get("created_at", "")[:10]
             or settings["roadmap_start"])
    return start, task.get("repeat_until") or phase.get("due_date") or ""


def validate_schedule(task, phase, settings):
    start, end = schedule(task, phase, settings)
    if end and end < start:
        raise ValueError("A repeat series must end on or after its first day.")
    if end and (date.fromisoformat(end) - date.fromisoformat(start)).days >= 3660:
        raise ValueError("A repeat series with an end date can span up to 3,660 days.")


class Store:
    def __init__(self, path=None, today=None, now=None, *, seed_demo=True):
        self.path = Path(path) if path is not None else app_folder() / "cyber_mission.sqlite3"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._today = today
        self._now = now
        self._zone = preferred_zone("Asia/Colombo")
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        try:
            version = self.conn.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                self.conn.executescript(SCHEMA)
                with self.conn:
                    self.conn.execute("BEGIN IMMEDIATE")
                    if self.conn.execute("SELECT 1 FROM settings WHERE key='initialized'").fetchone() is None:
                        self._seed(demo=seed_demo)
                        self.conn.execute("PRAGMA user_version=1")
                migrate_v1(self.conn, seed_roadmap=seed_demo)
            elif version == 1:
                migrate_v1(self.conn, self.path)
            elif version not in (2, 3, VERSION):
                raise ValueError("This workspace uses a database version that Toodle cannot open.")
            migrate_v2(self.conn, self.path if version == 2 else None)
            migrate_v3(self.conn, self.path if version else None)
            self.reload_timezone()
        except Exception:
            self.conn.close()
            raise

    def reload_timezone(self):
        self._zone = preferred_zone(self.settings().get("timezone", "Asia/Colombo"))

    def now(self):
        if self._now:
            return self._now()
        now = datetime.now(self._zone)
        return datetime.combine(self._today(), now.timetz()) if self._today else now

    def today(self):
        return self._today() if self._today else self.now().date()

    def stamp(self):
        return self.now().isoformat(timespec="seconds")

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

    def _seed(self, *, demo=True):
        start = self.today()
        end = start + 34 * DAY
        self._set_settings(dict(
            display_name="", roadmap_start=start.isoformat(), roadmap_deadline=end.isoformat(),
            daily_target=300, theme="Dark", font_size=14, default_priority="Medium",
            notifications=1, backup_location=str(self.path.parent / "backups"),
        ))
        if not demo:
            self._set_settings({"initialized": 1})
            return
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
        if "roadmap_id" in {row[1] for row in self.conn.execute("PRAGMA table_info(tasks)")}:
            seed_metadata(self.conn)
            self.conn.execute(
                """UPDATE tasks SET recurrence_rule=CASE WHEN recurring=1 THEN 'Daily' ELSE '' END,
                   roadmap_id=(SELECT roadmap_id FROM phases WHERE phases.id=tasks.phase_id),
                   category_id=(SELECT id FROM categories WHERE title=CASE WHEN
                       (SELECT title FROM phases WHERE phases.id=tasks.phase_id)='Spoken English'
                       THEN 'English' ELSE 'Cyber Security' END)"""
            )
        if self.conn.execute("PRAGMA user_version").fetchone()[0] >= 3:
            seed_v3(self.conn)

    def tree(self):
        return (
            self.rows("SELECT * FROM phases ORDER BY position, id"),
            self.rows("SELECT * FROM tasks ORDER BY position, id"),
        )

    def _next_position(self, table, phase_id=None, parent_id=None):
        if table in ("phases", "projects", "roadmaps", "categories"):
            row = self.conn.execute(f"SELECT COALESCE(MAX(position), -1) + 1 FROM {table}")
        else:
            row = self.conn.execute(
                "SELECT COALESCE(MAX(position), -1) + 1 FROM tasks WHERE phase_id IS ? AND parent_id IS ?",
                (phase_id, parent_id),
            )
        return row.fetchone()[0]

    def save_phase(self, values, identifier=None):
        record = fields(values, PHASE_FIELDS)
        for key, default in (("estimate_minutes",0), ("notes","")):
            if key in values:
                record[key] = duration(values[key], "Estimate") if key == "estimate_minutes" else values[key]
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            if identifier is None:
                roadmap = values.get("roadmap_id")
                if roadmap is None and not values.get("project_id"):
                    row = self.conn.execute("SELECT id FROM roadmaps ORDER BY position,id LIMIT 1").fetchone()
                    roadmap = row[0] if row else None
                return self._insert("phases", dict(record, roadmap_id=roadmap, project_id=values.get("project_id"), position=self._next_position("phases")))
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
        from .reminders import parse_reminders, save_reminders

        if values.get("status") == "Blocked":
            values = values | {"status": "On Hold", "roadmap_blocked": 1}
        reminders = parse_reminders(values["reminder_text"]) if "reminder_text" in values else None
        record = fields(values, TASK_FIELDS)
        plan = {key: values.get(key, default) for key, default in PLANNING_FIELDS.items()}
        for key in ("scheduled_date", "repeat_until", "repeat_from"):
            plan[key] = iso(plan[key], key.replace("_", " ").capitalize())
        plan["due_time"] = clock(plan["due_time"])
        if plan["due_time"] and not (record["due_date"] or record["recurring"]):
            raise ValueError("Choose a deadline date before entering its time.")
        plan["recurrence_rule"] = normalize_rule((plan["recurrence_rule"] or "Daily") if record["recurring"] else "")
        plan["daily_priority"] = int(bool(plan["daily_priority"]))
        record.update(plan)
        record["actual_on"] = (record["actual_on"] or self.today().isoformat()) if record["actual_minutes"] else ""
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            phase = self.row("phases", phase_id) if phase_id is not None else None
            depth = self._ancestor_depth(phase_id, parent_id, identifier)
            existing = self.row("tasks", identifier) if identifier is not None else None
            record["roadmap_blocked"] = int(record["status"] == "On Hold" and bool(values.get("roadmap_blocked", 0)))
            if existing and record["status"] != existing["status"] and record["status"] in ("Completed", "In Progress"):
                from .roadmap_views import require_dependencies

                require_dependencies(self, [identifier], start_only=record["status"] == "In Progress")
            branch = self.subtree(identifier) if existing else []
            parent = self.row("tasks", parent_id) if parent_id is not None else None
            membership = {key: values.get(key, existing[key] if existing else None)
                          for key in ("category_id", "project_id", "roadmap_id")}
            if phase:
                membership["roadmap_id"] = phase["roadmap_id"]
                if phase["project_id"] is not None:
                    membership["project_id"] = phase["project_id"]
            if parent:
                membership.update(project_id=parent["project_id"], roadmap_id=parent["roadmap_id"])
                if membership["category_id"] is None:
                    membership["category_id"] = parent["category_id"]
                if parent["archived"] and not (existing and existing["archived"]):
                    raise ValueError("Restore the parent task before adding active work beneath it.")
            record.update(membership, updated_at=self.stamp())
            if not existing:
                record["created_at"] = record["updated_at"]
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
                if any(record[key] != existing[key] for key in ("phase_id", "project_id", "roadmap_id")):
                    self.conn.executemany(
                        "UPDATE tasks SET phase_id=?,project_id=?,roadmap_id=? WHERE id=?",
                        ((phase_id, record["project_id"], record["roadmap_id"], child["id"]) for child in branch[1:]),
                    )
                if parent_id != existing["parent_id"]:
                    self._reopen_empty_parent(existing["parent_id"])
            for title in values.get("new_subtasks", []):
                if record["recurring"] or depth == 3:
                    raise ValueError("This task cannot contain subtasks at its current level.")
                self._insert("tasks", dict(
                    title=fields({"title": title}, TASK_FIELDS)["title"], phase_id=phase_id,
                    parent_id=identifier, position=self._next_position("tasks", phase_id, identifier),
                    created_at=self.stamp(), updated_at=self.stamp(), **membership,
                ))
            if reminders is not None:
                save_reminders(self, identifier, reminders)
            self._validate_all_schedules()
            self._recalculate()
            saved = self.row("tasks", identifier)
            if len(branch) < 2 and not values.get("new_subtasks") and not record["recurring"]:
                before = existing and existing["status"] == "Completed"
                after = saved["status"] == "Completed"
                if bool(before) != after:
                    self._record_history(saved, "Completed" if after else "Reopened")
        return identifier

    def _validate_all_schedules(self):
        phases, tasks = self.tree()
        by_id = {phase["id"]: phase for phase in phases}
        settings = self.settings()
        for task in tasks:
            if task["recurring"]:
                validate_schedule(task, by_id.get(task["phase_id"]), settings)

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
        overrides = self.occurrence_edits()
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
                first, last = schedule(task, phase_by_id.get(task["phase_id"]), settings)
                days = set(occurrence_dates(task, first, last)) if last else set()
                days -= {day for day, change in overrides[task["id"]].items() if change["cancelled"]}
                done = [when for day, when in date_records[task["id"]].items() if not last or day in days]
                status = ("Completed" if days and len(done) == len(days)
                          else "In Progress" if done else "Not Started")
                completed = max(done) if status == "Completed" else ""
            if (task["status"], task["completed_on"]) != (status, completed):
                self._update("tasks", task["id"], dict(status=status, completed_on=completed))
            return status, completed

        for task in children[None]:
            visit(task)

    def _record_history(self, task, event, occurrence=""):
        change = self.occurrence_edits(task["id"])[task["id"]].get(occurrence, {})
        self._insert("completion_history", dict(
            task_id=task["id"], title=change.get("title") or task["title"], event=event,
            occurrence_date=occurrence, recorded_at=self.stamp(),
            due_date=change.get("due_date") or occurrence or task["due_date"],
            due_time=change.get("due_time") or task["due_time"],
        ))

    def occurrence_edits(self, task_id=None):
        edits = defaultdict(dict)
        query = "SELECT * FROM occurrence_edits"
        rows = self.rows(query) if task_id is None else self.rows(query + " WHERE task_id=?", (task_id,))
        for row in rows:
            edits[row["task_id"]][row["occurrence_date"]] = row
        return edits

    def save_occurrence(self, identifier, day, values):
        day = iso(day, "Repeat date", required=True)
        title = values.get("title", "").strip()
        scheduled = iso(values.get("scheduled_date", ""), "Scheduled work date")
        due = iso(values.get("due_date", ""), "Deadline")
        hour = clock(values.get("due_time", ""))
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            task = self.row("tasks", identifier)
            phase = self.row("phases", task["phase_id"]) if task["phase_id"] else None
            if not task["recurring"] or not list(occurrence_dates(
                task, *schedule(task, phase, self.settings()), day, day
            )):
                raise ValueError("Choose an occurrence within the task's repeat schedule.")
            self.conn.execute(
                """INSERT INTO occurrence_edits VALUES (?,?,?,?,?,?,?) ON CONFLICT(task_id,occurrence_date)
                   DO UPDATE SET title=excluded.title,scheduled_date=excluded.scheduled_date,
                   due_date=excluded.due_date,due_time=excluded.due_time,cancelled=excluded.cancelled""",
                (identifier, day, title, scheduled, due, hour, int(bool(values.get("cancelled")))),
            )
            self._recalculate()

    def archive_task(self, identifier, archive=True):
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            task = self.row("tasks", identifier)
            if not archive and task["parent_id"] and self.row("tasks", task["parent_id"])["archived"]:
                raise ValueError("Restore the parent task first.")
            self.conn.executemany("UPDATE tasks SET archived=?,updated_at=? WHERE id=?",
                                  ((int(archive), self.stamp(), item["id"]) for item in self.subtree(identifier)))

    def set_completed(self, identifier, completed, day=None):
        today = self.today().isoformat()
        occurrence = iso(day or today, required=True)
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            branch = self.subtree(identifier)
            if not branch:
                raise ValueError("This task no longer exists.")
            parent_ids = {row["parent_id"] for row in branch[1:]}
            if completed:
                from .roadmap_views import require_dependencies

                require_dependencies(self, [task["id"] for task in branch if task["status"] != "Completed"])
            settings = self.settings()
            for task in branch:
                if task["id"] in parent_ids:
                    if not completed:
                        self._update("tasks", task["id"], dict(status="In Progress", completed_on=""))
                    continue
                if task["recurring"]:
                    phase = self.row("phases", task["phase_id"]) if task["phase_id"] else None
                    if self.occurrence_edits(task["id"])[task["id"]].get(occurrence, {}).get("cancelled"):
                        continue
                    exists = self.conn.execute(
                        "SELECT 1 FROM recurring_completions WHERE task_id=? AND occurrence_date=?",
                        (task["id"], occurrence),
                    ).fetchone()
                    if not exists and not list(occurrence_dates(
                        task, *schedule(task, phase, settings), occurrence, occurrence
                    )):
                        continue
                    if bool(exists) == completed:
                        continue
                    if completed:
                        self.conn.execute("INSERT INTO recurring_completions VALUES (?,?,?)",
                                          (task["id"], occurrence, today))
                    else:
                        self.conn.execute("DELETE FROM recurring_completions WHERE task_id=? AND occurrence_date=?",
                                          (task["id"], occurrence))
                    self._record_history(task, "Completed" if completed else "Reopened", occurrence)
                elif completed != (task["status"] == "Completed"):
                    self._update("tasks", task["id"], dict(
                        status="Completed" if completed else "In Progress",
                        completed_on=today if completed else "", updated_at=self.stamp(), roadmap_blocked=0,
                    ))
                    self._record_history(task, "Completed" if completed else "Reopened")
            self._recalculate()

    def delete(self, table, identifier, *, archive_project_tasks=False):
        if table not in ("phases", "tasks", "projects", "journal", "roadmaps", "categories"):
            raise ValueError("Unsupported item.")
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            item = self.row(table, identifier)
            if table == "projects" and archive_project_tasks:
                self.conn.execute(
                    """UPDATE tasks SET archived=1, updated_at=?
                       WHERE id IN (SELECT task_id FROM effective_projects WHERE project_id=?)
                         AND id NOT IN (SELECT task_id FROM effective_projects WHERE project_id<>?)""",
                    (self.stamp(), identifier, identifier),
                )
            self.conn.execute(f"DELETE FROM {table} WHERE id=?", (identifier,))
            if table == "roadmaps" and self.settings()["original_roadmap_id"] == str(identifier):
                self._set_settings({"original_roadmap_id": ""})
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
        if table not in ("phases", "tasks", "projects", "roadmaps", "categories") or offset not in (-1, 1):
            raise ValueError("Unsupported move.")
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            item = self.row(table, identifier)
            if table == "phases":
                siblings = self.rows("SELECT id FROM phases WHERE roadmap_id IS ? ORDER BY position,id",
                                     (item["roadmap_id"],))
            elif table != "tasks":
                siblings = self.rows(f"SELECT id FROM {table} ORDER BY position, id")
            else:
                siblings = self.rows(
                    "SELECT id FROM tasks WHERE phase_id IS ? AND parent_id IS ? ORDER BY position, id",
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
                record = {key: task[key] for key in (*TASK_FIELDS, *PLANNING_FIELDS, "project_id", "category_id", "roadmap_id")}
                record.update(created_at=self.stamp(), updated_at=self.stamp())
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
        import re
        from .project_io import PROJECT_EXTRA
        original = self.row("projects", identifier) if identifier else {}
        record = fields(original | values, PROJECT_FIELDS | PROJECT_EXTRA)
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", record["color"]):
            raise ValueError("Enter a project color in #RRGGBB format.")
        record["category_id"] = values.get("category_id", original.get("category_id"))
        record["updated_at"] = self.stamp()
        if identifier is None:
            record["created_at"] = record["updated_at"]
        return self._save_record("projects", record, identifier)

    def save_journal(self, values, identifier=None):
        record = fields(values, JOURNAL_FIELDS)
        for key in ("notes", "task_id", "project_id"):
            if key in values:
                record[key] = values[key]
        return self._save_record("journal", record, identifier)

    def _save_record(self, table, record, identifier):
        with self.conn:
            if identifier is None:
                if table == "projects":
                    record["position"] = self._next_position("projects")
                return self._insert(table, record)
            self.row(table, identifier)
            self._update(table, identifier, record)
        return identifier

    def add_sessions(self, task_id, segments, *, project_id=None, category="", kind="Work", ranges=None):
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            if task_id is not None:
                task = self.conn.execute(
                    """SELECT COALESCE(c.title,p.title,'General work') AS category,
                       COALESCE(t.project_id,(SELECT min(project_id) FROM effective_projects WHERE task_id=t.id)) AS project_id
                       FROM tasks t LEFT JOIN phases p ON p.id=t.phase_id
                       LEFT JOIN categories c ON c.id=t.category_id WHERE t.id=?""", (task_id,),
                ).fetchone()
                if task:
                    category = category or task["category"]
                    project_id = project_id or task["project_id"]
                else:
                    task_id = None
            if project_id is not None and not self.conn.execute(
                "SELECT 1 FROM projects WHERE id=?", (project_id,)
            ).fetchone():
                project_id = None
            if not category and project_id is not None:
                linked = self.conn.execute(
                    "SELECT c.title FROM projects p JOIN categories c ON c.id=p.category_id WHERE p.id=?",
                    (project_id,),
                ).fetchone()
                if linked:
                    category = linked["title"]
            self.conn.executemany(
                """INSERT INTO study_sessions(task_id,day,seconds,category,project_id,kind,started_at,ended_at)
                   VALUES (?,?,?,?,?,?,?,?)""",
                ((task_id, day, seconds, category or "General work", project_id, kind,
                  *(ranges or {}).get(day, ("", ""))) for day, seconds in segments.items() if seconds > 0),
            )

    def save_settings(self, values, shift=False):
        start = iso(values["roadmap_start"], "Roadmap start", required=True)
        end = iso(values["roadmap_deadline"], "Roadmap deadline", required=True)
        if end < start:
            raise ValueError("Roadmap deadline must be on or after the start date.")
        target = duration(values["daily_target"], "Daily target (minutes)", 0, 1440)
        size = duration(values["font_size"], "Font size", 11, 22)
        if values["theme"] not in ("Dark", "Light") or values["default_priority"] not in PRIORITIES:
            raise ValueError("Select a valid theme and priority.")
        extras = {key: values[key] for key in (
            "timezone", "desktop_reminders", "tray", "start_with_windows",
            "background_reminders", "deadline_rules", "dashboard_sections",
        ) if key in values}
        if "timezone" in extras:
            preferred_zone(extras["timezone"])
        if "deadline_rules" in extras:
            deadline_rules(extras["deadline_rules"])
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            old = self.settings()
            base_roadmap = old.get("original_roadmap_id")
            if shift and base_roadmap:
                delta = date.fromisoformat(start) - date.fromisoformat(old["roadmap_start"])
                for table in ("phases", "tasks"):
                    for row in self.rows(f"SELECT * FROM {table} WHERE roadmap_id=?", (base_roadmap,)):
                        dates = {}
                        keys = ("start_date", "due_date") if table == "phases" else (
                            "start_date", "due_date", "scheduled_date", "repeat_from", "repeat_until"
                        )
                        for key in keys:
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
            if (base_roadmap and (start, end) != (old["roadmap_start"], old["roadmap_deadline"])
                    and self.conn.execute("SELECT 1 FROM roadmaps WHERE id=?", (base_roadmap,)).fetchone()):
                self._update("roadmaps", base_roadmap, dict(start_date=start, due_date=end))
            self._set_settings(dict(
                display_name=values["display_name"].strip(), roadmap_start=start,
                roadmap_deadline=end, daily_target=target, theme=values["theme"], font_size=size,
                default_priority=values["default_priority"], notifications=int(bool(values["notifications"])),
                backup_location=values["backup_location"].strip() or old["backup_location"],
            ))
            self._set_settings(extras)
            self._validate_all_schedules()
            self._recalculate()
        self.reload_timezone()
