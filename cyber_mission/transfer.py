"""Portable exports and local SQLite backups."""

import csv
import json
from hashlib import sha256
import os
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from .progress import percent, report
from .schema import VERSION
from .store import PHASE_FIELDS, PLANNING_FIELDS, TASK_FIELDS, PROJECT_FIELDS, JOURNAL_FIELDS, Store, fields, iso
from .migrations import migrate_v1, snapshot
from .migration_v3 import TABLES as V3_TABLES, migrate_v2, seed_v3
from .migration_v4 import TABLES as V4_TABLES, migrate_v3
from .planning import clock, deadline_rules, normalize_rule, preferred_zone

FORMAT = "cyber-mission-roadmap"
V2_TABLES = (
    "settings", "categories", "roadmaps", "projects", "phases", "tasks", "journal",
    "recurring_completions", "occurrence_edits", "completion_history", "study_sessions",
    "planned_study", "day_order", "reminders", "notifications", "imports", "schema_migrations",
)
V3_WORKSPACE_TABLES = V2_TABLES[:-1] + V3_TABLES + V2_TABLES[-1:]
TABLES = V3_WORKSPACE_TABLES[:-1] + V4_TABLES + V3_WORKSPACE_TABLES[-1:]
MAX_IMPORT_BYTES = 25 * 1024 * 1024


def backup(store, destination):
    destination = Path(destination)
    if destination.resolve() == store.path.resolve():
        raise ValueError("Choose a backup location outside the active database file.")
    return snapshot(store.conn, destination)


def automatic_backup(store):
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S_%f")
    folder = Path(store.settings()["backup_location"]).expanduser()
    return backup(store, folder / f"toodle-{stamp}.sqlite3")


def scheduled_backup(store):
    settings = store.settings()
    if settings["automatic_backups"] != "1":
        return None
    folder = Path(settings["backup_location"]).expanduser()
    target = folder / f"toodle-auto-{store.today().isoformat()}.sqlite3"
    if target.is_file():
        return None
    output = backup(store, target)
    keep = int(settings["backup_retention"])
    prefixes = ("toodle-auto-", "sajora-auto-", "asura-auto-")
    older = sorted((p for prefix in prefixes for p in folder.glob(prefix + "????-??-??.sqlite3")
                    if not p.is_symlink()), key=lambda p: p.stem[-10:], reverse=True)
    for item in older[keep:]:
        item.unlink()
    return output


def backup_summary(store, source):
    path = Path(source).resolve()
    if path == store.path.resolve():
        raise ValueError("Choose a backup other than the active database.")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as conn:
        conn.execute("PRAGMA trusted_schema=OFF")
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version not in (1, 2, 3, VERSION) or conn.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise ValueError("Choose a valid Toodle or compatible legacy backup.")
        numbers = [f'{conn.execute(f"SELECT count(*) FROM {name}").fetchone()[0]} {label}'
                   for name,label in (("tasks","tasks"),("projects","projects"),
                                      ("journal","journal entries"),("study_sessions","time records"))]
    return f"Schema version {version}\n" + " · ".join(numbers)


def validate_snapshot(store, copy):
    version = copy.execute("PRAGMA user_version").fetchone()[0]
    objects = {(row[0], row[1]) for row in copy.execute(
        "SELECT type,name FROM sqlite_schema WHERE type IN ('table','view','trigger') AND name NOT LIKE 'sqlite_%'"
    )}
    if version != VERSION or objects != ({("table", name) for name in TABLES} | {("view", "hidden_tasks"), ("view", "effective_projects")}):
        raise ValueError("This file is not a compatible Toodle database.")
    for table in TABLES:
        expected = store.rows(f"PRAGMA table_info({table})")
        actual = copy.execute(f"PRAGMA table_info({table})").fetchall()
        if [tuple(row) for row in actual] != [tuple(row.values()) for row in expected]:
            raise ValueError(f"The backup has an incompatible {table} table.")
        expected_keys = store.rows(f"PRAGMA foreign_key_list({table})")
        actual_keys = copy.execute(f"PRAGMA foreign_key_list({table})").fetchall()
        if {tuple(row) for row in actual_keys} != {tuple(row.values()) for row in expected_keys}:
            raise ValueError(f"The backup has incompatible {table} relationships.")
    if copy.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or copy.execute(
        "PRAGMA foreign_key_check"
    ).fetchone():
        raise ValueError("This backup is damaged.")
    copy.row_factory = sqlite3.Row
    from .roadmap_views import canvas_state, validate_edges

    validate_edges([tuple(row) for row in copy.execute("SELECT source_id,target_id FROM task_dependencies")])
    for row in copy.execute("SELECT state FROM roadmap_canvases"):
        canvas_state(json.loads(row[0]))
    settings = dict(copy.execute("SELECT key,value FROM settings"))
    if not {"timezone", "deadline_rules", "dashboard_sections", "roadmap_start", "roadmap_deadline", "daily_target", "theme", "backup_location", "font_size"}.issubset(settings) or settings.get("initialized") != "1":
        raise ValueError("This backup lacks required settings.")
    preferred_zone(settings["timezone"])
    deadline_rules(settings["deadline_rules"])
    sections = json.loads(settings["dashboard_sections"] or "[]")
    allowed = {"Today", "Overdue", "Critical", "Upcoming", "Active", "phases", "projects",
               "recent", "Recurring", "study", "calendar"}
    if not isinstance(sections, list) or any(key not in allowed for key in sections):
        raise ValueError("Invalid dashboard settings.")
    for key in ("roadmap_start", "roadmap_deadline"):
        iso(settings[key], required=True)
    tasks = {row["id"]: dict(row) for row in copy.execute("SELECT * FROM tasks")}
    for task in tasks.values():
        fields(task, TASK_FIELDS)
        normalize_rule(task["recurrence_rule"])
        for key in ("scheduled_date", "repeat_until", "repeat_from"):
            iso(task[key])
        clock(task["due_time"])
        current = task
        for _ in range(3):
            if current["parent_id"] is None:
                break
            current = tasks[current["parent_id"]]
            if (current["phase_id"] != task["phase_id"] or current["recurring"]
                    or current["project_id"] != task["project_id"] or current["roadmap_id"] != task["roadmap_id"]):
                raise ValueError("The backup contains an invalid task tree.")
        else:
            raise ValueError("The backup contains an invalid task tree.")
    for name, defaults in (("phases", PHASE_FIELDS), ("roadmaps", PHASE_FIELDS),
                           ("projects", PROJECT_FIELDS), ("journal", JOURNAL_FIELDS)):
        for row in copy.execute(f"SELECT * FROM {name}"):
            fields(dict(row), defaults)


def restore(store, source):
    source = Path(source).resolve()
    if source == store.path.resolve():
        raise ValueError("Choose a backup file other than the active database.")
    try:
        with closing(sqlite3.connect(f"{source.as_uri()}?mode=ro", uri=True)) as copy:
            copy.execute("PRAGMA trusted_schema=OFF")
            copy.execute("BEGIN")
            version = copy.execute("PRAGMA user_version").fetchone()[0]
            if version in (1, 2, 3):
                with closing(sqlite3.connect(":memory:")) as converted:
                    copy.backup(converted)
                    if version == 1:
                        migrate_v1(converted)
                    migrate_v2(converted)
                    migrate_v3(converted)
                    return replace_from(store, converted)
            return replace_from(store, copy)
    except (sqlite3.Error, TypeError, KeyError) as error:
        raise ValueError(f"Unable to restore this database: {error}") from error


def replace_from(store, copy):
    validate_snapshot(store, copy)
    safety_copy = automatic_backup(store)
    copy.backup(store.conn)
    with store.conn:
        store.conn.execute("DELETE FROM timer_checkpoint")
    store.reload_timezone()
    return safety_copy


def clear_data(store):
    for table in reversed(TABLES[:-1]):
        store.conn.execute(f"DELETE FROM {table}")


def reset(store):
    safety_copy = automatic_backup(store)
    with store.conn:
        store.conn.execute("BEGIN IMMEDIATE")
        clear_data(store)
        store._seed()
    store.reload_timezone()
    return safety_copy


def export_workspace(store, destination):
    store.conn.execute("BEGIN")
    try:
        payload = {table: ([] if table == "timer_checkpoint" else store.rows(f"SELECT * FROM {table}")) for table in TABLES}
    finally:
        store.conn.rollback()
    data = {"format": "cyber-mission-workspace", "version": VERSION, "tables": payload}
    Path(destination).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def import_workspace(store, source):
    source = Path(source)
    if source.stat().st_size > MAX_IMPORT_BYTES:
        raise ValueError("Workspace JSON must be 25 MB or smaller.")
    raw = source.read_bytes()
    digest = sha256(raw).hexdigest()
    if store.conn.execute("SELECT 1 FROM imports WHERE digest=?", (digest,)).fetchone():
        raise ValueError("This file has already been imported.")
    try:
        data = json.loads(raw)
        if data["format"] != "cyber-mission-workspace" or data["version"] not in (2, 3, VERSION):
            raise ValueError("Choose a Toodle or compatible legacy workspace export.")
        payload = data["tables"]
        legacy = data["version"] == 2
        input_tables = {2: V2_TABLES, 3: V3_WORKSPACE_TABLES, VERSION: TABLES}[data["version"]]
        if not isinstance(payload, dict) or set(payload) != set(input_tables):
            raise ValueError("The workspace export is missing data tables.")
        with TemporaryDirectory() as folder:
            staging = Store(Path(folder) / "import.sqlite3", today=store.today)
            try:
                with staging.conn:
                    staging.conn.execute("BEGIN IMMEDIATE")
                    staging.conn.execute("PRAGMA defer_foreign_keys=ON")
                    clear_data(staging)
                    staging.conn.execute("DELETE FROM schema_migrations")
                    for table in input_tables:
                        columns = {row["name"] for row in staging.rows(f"PRAGMA table_info({table})")}
                        if table == "tasks" and data["version"] < 4:
                            columns.remove("roadmap_blocked")
                        if not isinstance(payload[table], list):
                            raise ValueError(f"Invalid records for {table}.")
                        for row in payload[table]:
                            if not isinstance(row, dict) or not set(row) <= columns or (not legacy and set(row) != columns):
                                raise ValueError(f"Invalid record for {table}.")
                            if table != "timer_checkpoint":
                                staging._insert(table, row)
                    if legacy:
                        seed_v3(staging.conn)
                        staging.conn.execute("INSERT INTO schema_migrations VALUES(3,?)", (staging.stamp(),))
                    if data["version"] < VERSION:
                        staging.conn.execute("INSERT INTO schema_migrations VALUES(4,?)", (staging.stamp(),))
                    staging.conn.execute("INSERT OR IGNORE INTO imports VALUES (?)", (digest,))
                    staging._validate_all_schedules()
                return replace_from(store, staging.conn)
            finally:
                staging.close()
    except (UnicodeError, TypeError, KeyError, RecursionError, sqlite3.Error) as error:
        raise ValueError("This workspace file contains invalid data.") from error


def export_roadmap(store, destination):
    phases, tasks = store.tree()
    completions = store._completion_dates()
    phase_records = {}
    task_records = {}
    for phase in phases:
        phase_records[phase["id"]] = {key: phase[key] for key in PHASE_FIELDS} | {"children": []}
    for task in tasks:
        record = {key: task[key] for key in (*TASK_FIELDS, *PLANNING_FIELDS)} | {"children": []}
        if task["id"] in completions:
            record["completions"] = completions[task["id"]]
        task_records[task["id"]] = record
    for task in tasks:
        if task["phase_id"] not in phase_records:
            continue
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
    raw = source.read_bytes()
    digest = sha256(raw).hexdigest()
    try:
        data = json.loads(raw)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as error:
        raise ValueError("Choose a valid roadmap JSON file.") from error
    if not isinstance(data, dict) or data.get("format") != FORMAT or data.get("version") != 1:
        raise ValueError("Choose a compatible roadmap JSON export (version 1).")
    phases = data.get("phases")
    if not isinstance(phases, list) or not phases:
        raise ValueError("The file must contain at least one phase.")

    def insert_children(items, phase_id, parent_id, depth, roadmap):
        if not isinstance(items, list) or (items and depth > 3):
            raise ValueError("Each phase can contain up to three task levels.")
        for index, item in enumerate(items):
            if not isinstance(item, dict):
                raise ValueError("Each task must be an object.")
            task = fields(item, TASK_FIELDS)
            for key in ("scheduled_date", "repeat_until", "repeat_from"):
                task[key] = iso(item.get(key, ""))
            task["due_time"] = clock(item.get("due_time", ""))
            task["recurrence_rule"] = normalize_rule(item.get("recurrence_rule", ""))
            if task["recurring"] and not task["repeat_until"] and "repeat_until" not in item:
                task["repeat_until"] = task["due_date"]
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
                task, phase_id=phase_id, parent_id=parent_id, roadmap_id=roadmap, position=index,
            ))
            for occurrence, completed in dates.items():
                store.conn.execute("INSERT INTO recurring_completions VALUES (?,?,?)", (
                    identifier, iso(occurrence, required=True), iso(completed, required=True),
                ))
            insert_children(children, phase_id, identifier, depth + 1, roadmap)

    with store.conn:
        store.conn.execute("BEGIN IMMEDIATE")
        if store.conn.execute("SELECT 1 FROM imports WHERE digest=?", (digest,)).fetchone():
            raise ValueError("This roadmap file has already been imported.")
        roadmap = store._insert("roadmaps", dict(title=f"Imported roadmap · {source.stem}",
                                               position=store._next_position("roadmaps")))
        position = store._next_position("phases")
        for index, phase in enumerate(phases, position):
            if not isinstance(phase, dict):
                raise ValueError("Each phase must be an object.")
            identifier = store._insert("phases", dict(fields(phase, PHASE_FIELDS), position=index, roadmap_id=roadmap))
            insert_children(phase.get("children", []), identifier, None, 1, roadmap)
        store.conn.execute("INSERT INTO imports VALUES (?)", (digest,))
        store._validate_all_schedules()
        store._recalculate()
    return len(phases)


def export_tasks(store, destination):
    phases, tasks = store.tree()
    names = {phase["id"]: phase["title"] for phase in phases}
    dates = store._completion_dates()
    timer_seconds = report(store)["timer_seconds_by_task"]
    columns = ["id", "phase", "phase_id", "parent_id", *TASK_FIELDS, *PLANNING_FIELDS,
               "position", "category_id", "project_id", "roadmap_id", "created_at", "updated_at", "archived",
               "roadmap_blocked", "timer_seconds", "daily_completions"]
    with Path(destination).open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()
        for task in tasks:
            row = dict(task, phase=names.get(task["phase_id"], ""),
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
    lines = ["# Toodle learning journal", ""]
    for entry in entries:
        lines.extend([f'## {entry["day"]} · {entry["title"]}', ""])
        for key, label in (
            ("understood", "What I understood"), ("exercises", "Practical exercises"),
            ("problems", "Problems"), ("solutions", "Solutions"), ("commands", "Commands"),
            ("resources", "Resources"), ("minutes", "Time spent (minutes)"),
            ("tomorrow", "Tomorrow’s goals"), ("notes", "Notes"),
        ):
            lines.extend([f"### {label}", "", str(entry.get(key, "")), ""])
    Path(destination).write_text("\n".join(lines), encoding="utf-8")


def export_progress(store, destination):
    stats = report(store)
    totals = stats["totals"]
    done, total = totals["Completed"], totals["total"]
    seconds = sum(stats["seconds_by_day"].values())
    lines = [
        "# Toodle progress report", "", f"Date: {store.today().isoformat()}", "",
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
