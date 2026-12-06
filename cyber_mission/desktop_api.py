"""Data and actions exposed to the local Toodle desktop frontend."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
import json
from pathlib import Path
import sqlite3
from uuid import uuid4

from . import reminders, transfer
from .agenda import calendar_items, deadlines, instances, sort_tasks, task_lists
from .branding import TITLE
from .planning import clock, deadline_rules
from .progress import report
from .project_io import import_project, markdown_project, project_document, read_project, undo_import, validated
from .store import Store, duration, iso
from .timer import StudyTimer
from .tray import startup
from .undo import apply_change, read_branch
from .visibility import planned_blocks, project_ids, set_muted
from .work import daily_target, save_manual, save_week, set_override, time_totals, week_target
from .workspace import open_workspace


class DesktopAPI:
    def __init__(self, path=None):
        self._worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="toodle-database")
        self._worker.submit(self._open, path).result()
        self._window = None

    def _open(self, path):
        self._store = Store(path) if path is not None else open_workspace()
        self._timer = StudyTimer(self._store)
        self._undo = []
        self._redo = []
        self._tick_count = 0
        self._pending_restore = None

    def _close(self):
        def close():
            self._timer.stop()
            self._store.close()

        self._worker.submit(close).result()
        self._worker.shutdown()

    def call(self, operation, payload=None):
        # pywebview invokes this method from its own threads. The worker owns
        # the SQLite connection and serializes reads, changes, and checkpoints.
        handlers = {
            "workspace": self._workspace, "calendar": self._calendar, "tasks": self._tasks,
            "timer": self._control_timer, "save_task": self._save_task, "task": self._task_action,
            "project": self._project_action, "save_project": self._save_project,
            "save_journal": self._save_journal, "delete_journal": self._delete_journal,
            "settings": self._settings, "work_targets": self._work_targets,
            "time_entry": self._time_entry, "notifications": self._notifications,
            "parse_project": self._parse_project, "import_project": self._import_project,
            "undo_import": self._undo_import, "reminder_action": self._reminder_action,
            "plan_block": self._plan_block, "category": self._category, "roadmap": self._roadmap,
            "undo": self._history, "restore": self._restore, "review": self._review,
        }
        try:
            if operation == "file":
                result = self._file(**(payload or {}))
            else:
                handler = handlers.get(operation)
                if handler is None:
                    raise ValueError("This action is unavailable.")
                result = self._worker.submit(handler, **(payload or {})).result()
            if operation == "workspace" and self._window is not None:
                title = result["settings"]["display_name"].strip() or TITLE
                if self._window.title != title:
                    self._window.title = title
            return {"data": result}
        except (ValueError, OSError, TypeError, KeyError, sqlite3.Error) as error:
            return {"error": str(error)}

    @property
    def _db(self):
        return self._store

    def _db_settings(self):
        return self._db.settings()

    def _paint(self, rows):
        paint = deadlines(self._db)
        return [row | {"deadline": vars(paint(row))} for row in rows]

    def _timer_state(self):
        timer = self._timer
        recovery = timer.recovery()
        selected = self._db.rows("SELECT title FROM tasks WHERE id=?", (timer.task_id,))
        return {"state": timer.state, "elapsed": timer.elapsed, "limit": timer.limit, "kind": timer.kind,
                "task": selected[0]["title"] if selected else "", "task_id": timer.task_id,
                "recoverable": recovery["elapsed"] if recovery else None}

    def _pulse(self):
        timer = self._timer
        timer.tick()
        self._tick_count += 1
        notices = []
        if timer.state == "running" and self._tick_count % 15 == 0:
            timer.checkpoint()
        if self._tick_count % 30 == 1:
            notices = reminders.process(self._db)
        if self._tick_count % 60 == 1:
            transfer.scheduled_backup(self._db)
        return notices

    def _control_timer(self, action="read", task_id=None, minutes=0, project_id=None, category=""):
        timer = self._timer
        if action in ("start", "break"):
            timer.start(task_id, duration(minutes, "Focus minutes", 0, 240), project_id=project_id,
                        category=category, kind="Break" if action == "break" else "Work")
        elif action in ("stop", "pause", "resume"):
            getattr(timer, action)()
        elif action in ("recover", "dismiss"):
            timer.recover(action == "recover")
        elif action != "read":
            raise ValueError("Unknown timer action.")
        return self._timer_state()

    def _workspace(self):
        db = self._db
        today = db.today()
        day = today.isoformat()
        first = today - timedelta(days=today.weekday())
        active = report(db, active=True, retain_recorded_time=True)
        _, worked, breaks = time_totals(db, day, day)
        settings = db.settings()
        reflection = db.conn.execute("SELECT reflection FROM daily_reviews WHERE day=?", (day,)).fetchone()
        settings["react_today_reflection"] = reflection[0] if reflection else ""
        scopes = task_lists(db)
        projects = db.rows("SELECT * FROM projects ORDER BY position,id")
        weekly_capacity = {row["weekday"]: row["minutes"] for row in db.rows("SELECT * FROM weekly_capacity")}
        active_projects = [row for row in projects if not row["is_muted"] and not row["archived"]
                           and row["status"] not in ("Completed", "On Hold")]
        weekly = [{"day": (first + timedelta(days=index)).isoformat(),
                   "seconds": active["seconds_by_day"][(first + timedelta(days=index)).isoformat()],
                   "target": daily_target(db, first + timedelta(days=index))}
                  for index in range(7)]
        cutoff = (today - timedelta(days=90)).isoformat()
        entries, _, _ = time_totals(db, cutoff, day)
        return {
            "today": day, "settings": settings,
            "totals": dict(active["totals"]), "target": daily_target(db, today),
            "weekTarget": week_target(db, today), "worked": active["seconds_by_day"][day],
            "tracked": worked, "breaks": breaks, "weekly": weekly,
            "dayTargets": [weekly_capacity.get(index, int(settings["daily_target"])) for index in range(7)],
            "counts": {key: len(rows) for key, rows in scopes.items()} | {
                "Muted": sum(row["is_muted"] for row in projects), "Active projects": len(active_projects)},
            "todayTasks": self._paint(sort_tasks(scopes["Today"], "Priority")),
            "upcoming": self._paint(scopes["Upcoming"][:15]), "recent": self._paint(active["recent"][:12]),
            "tasks": self._paint(list(instances(db, templates=True))),
            "projects": projects, "categories": db.rows("SELECT * FROM categories ORDER BY position,id"),
            "roadmaps": db.rows("SELECT * FROM roadmaps ORDER BY position,id"),
            "phases": db.rows("SELECT * FROM phases ORDER BY position,id"),
            "journal": db.rows("SELECT * FROM journal ORDER BY day DESC,id DESC"), "entries": entries,
            "byCategory": dict(active["seconds_by_category"]), "analytics": {
                "breakdown": active["breakdown"], "onTime": active["on_time"], "repeats": active["repeats"],
                "completedByDay": dict(active["completed_by_day"]), "estimated": active["estimated_minutes"],
            },
            "timer": self._timer_state(),
        }

    def _tasks(self, scope="all", day=None, project=None):
        db = self._db
        if scope in ("all", "archive", "project", "completed", "active_completed", "total", "pending", "progress"):
            if scope == "completed":
                rows = [r for r in instances(db, history=True, leaves=True) if r["status"] == "Completed"]
            elif scope in ("total", "pending", "progress", "active_completed"):
                statuses = {"pending": ("Not Started", "On Hold"), "progress": ("In Progress",),
                            "active_completed": ("Completed",)}
                rows = [r for r in report(db, active=True)["units"]
                        if scope == "total" or r["status"] in statuses[scope]]
            else:
                rows = list(instances(db, templates=True, history=scope == "archive", include_muted=scope == "project"))
                rows = [r for r in rows if not r["occurrence"] and (
                    r["archived"] if scope == "archive" else (
                        r["effective_project_id"] == project if scope == "project" else True))]
        else:
            lists = task_lists(db, day)
            if scope == "Today":
                rows = self._today_rows(day or db.today().isoformat(), lists)
            else:
                rows = lists[scope]
        return self._paint(rows)

    def _today_rows(self, day, lists):
        combined = lists["Today"] + lists["Overdue"] + lists["High priority"]
        work = {(row["id"], row["occurrence"]): row for row in combined}
        ranks = {(row["task_id"], row["occurrence_date"]): row["position"]
                 for row in self._db.rows("SELECT * FROM day_order WHERE day=?", (day,))}
        return [work[key] for key in sorted(work, key=lambda key: (
            work[key]["status"] == "Completed", ranks.get(key, len(ranks))
        ))]

    def _calendar(self, first, last):
        iso(first, required=True)
        iso(last, required=True)
        if (date.fromisoformat(last) - date.fromisoformat(first)).days not in range(63):
            raise ValueError("Select up to 63 days.")
        return {"days": {day: self._paint(rows) for day, rows in calendar_items(self._db, first, last).items()},
                "blocks": planned_blocks(self._db, first, last)}

    def _remember(self, before, identifier):
        after = read_branch(self._db, identifier)
        if before != after and before[0].keys() == after[0].keys():
            self._undo.append((before, after))
            self._undo[:] = self._undo[-40:]
            self._redo.clear()

    def _history(self, redo=False):
        source, target = (self._redo, self._undo) if redo else (self._undo, self._redo)
        if not source:
            raise ValueError("There is no task change to redo." if redo else "There is no task change to undo.")
        before, after = source[-1]
        apply_change(self._db, before if redo else after, after if redo else before)
        target.append(source.pop())

    def _save_task(self, values, identifier=None, occurrence=""):
        db = self._db
        if occurrence:
            before = read_branch(db, identifier)
            saved = db.occurrence_edits(identifier)[identifier].get(occurrence, {})
            db.save_occurrence(identifier, occurrence, saved | values)
            self._remember(before, identifier)
            return identifier
        previous = db.row("tasks", identifier) if identifier else {}
        before = read_branch(db, identifier) if identifier else None
        task = previous | values
        key = db.save_task(task.get("phase_id"), task.get("parent_id"), task, identifier)
        if before is not None:
            self._remember(before, key)
        return key

    def _task_action(self, action, identifier, occurrence="", done=False, offset=0, day=None):
        db = self._db
        previous = read_branch(db, identifier)
        if action == "complete":
            db.set_completed(identifier, done, occurrence or None)
        elif action in ("archive", "restore"):
            db.archive_task(identifier, action == "archive")
        elif action == "duplicate":
            return db.duplicate(identifier)
        elif action == "move":
            if day is None:
                db.reorder("tasks", identifier, int(offset))
            else:
                self._move_today(day, identifier, occurrence, int(offset))
                return
        elif action == "delete":
            self._timer.checkpoint()
            transfer.automatic_backup(db)
            if occurrence:
                saved = db.occurrence_edits(identifier)[identifier].get(occurrence, {})
                db.save_occurrence(identifier, occurrence, saved | {"cancelled": True})
                self._remember(previous, identifier)
            else:
                if self._timer.task_id in {row["id"] for row in db.subtree(identifier)}:
                    self._timer.stop()
                db.delete("tasks", identifier)
            return
        elif action == "reminders":
            return reminders.reminder_text(db, identifier)
        else:
            raise ValueError("Unknown task action.")
        self._remember(previous, identifier)

    def _move_today(self, day, identifier, occurrence, offset):
        db = self._db
        rows = self._today_rows(day, task_lists(db, day))
        index = next((index for index, row in enumerate(rows)
                      if (row["id"], row["occurrence"]) == (identifier, occurrence)), None)
        if index is None or offset not in (-1, 1) or not 0 <= index + offset < len(rows):
            return
        target = index + offset
        if (rows[index]["status"] == "Completed") != (rows[target]["status"] == "Completed"):
            return
        rows[index], rows[target] = rows[target], rows[index]
        with db.conn:
            db.conn.execute("DELETE FROM day_order WHERE day=?", (day,))
            db.conn.executemany("INSERT INTO day_order VALUES (?,?,?,?)", (
                (day, row["id"], row["occurrence"], position) for position, row in enumerate(rows)
            ))

    def _project_action(self, action, identifier, archive_tasks=True):
        db = self._db
        row = db.row("projects", identifier)
        if action in ("mute", "archive", "delete") and (
            self._timer.project_id == identifier or identifier in project_ids(db, self._timer.task_id)
        ):
            self._timer.stop()
        if action == "delete":
            transfer.automatic_backup(db)
            db.delete("projects", identifier, archive_project_tasks=archive_tasks)
        elif action == "mute":
            set_muted(db, identifier, not row["is_muted"])
        elif action == "archive":
            with db.conn:
                db._update("projects", identifier, {"archived": int(not row["archived"]), "updated_at": db.stamp()})
        elif action == "duplicate":
            document = project_document(db, identifier, template=True)
            document["project"]["title"] += " (copy)"
            return import_project(db, document, skip_duplicates=False)[0]
        else:
            raise ValueError("Unknown project action.")

    def _save_project(self, values, identifier=None):
        return self._db.save_project(values, identifier)

    def _save_journal(self, values, identifier=None):
        return self._db.save_journal(values, identifier)

    def _delete_journal(self, identifier):
        transfer.automatic_backup(self._db)
        self._db.delete("journal", identifier)

    def _settings(self, values):
        db = self._db
        if "theme" in values or "timezone" in values or "font_size" in values or "display_name" in values:
            combined = db.settings() | values
            combined["notifications"] = combined["notifications"] == "1"
            db.save_settings(combined)
        allowed = ("react_dashboard_layout", "react_reduced_motion", "custom_palette", "desktop_reminders",
                   "quiet_start", "quiet_end", "automatic_backups", "backup_retention", "deadline_rules",
                   "tray", "start_with_windows", "minimize_to_tray", "track_in_tray")
        safe = {key: value for key, value in values.items() if key in allowed}
        for key in ("quiet_start", "quiet_end"):
            if key in safe:
                clock(safe[key])
        if "deadline_rules" in safe:
            deadline_rules(safe["deadline_rules"])
        if "backup_retention" in safe:
            safe["backup_retention"] = duration(safe["backup_retention"], "Backup retention", 1, 365)
        if "start_with_windows" in safe:
            startup(safe["start_with_windows"] == "1", classic=False)
        with db.conn:
            db._set_settings(safe)

    def _work_targets(self, week=None, day=None, minutes=None):
        if week is not None:
            save_week(self._db, week)
        elif day:
            set_override(self._db, day, minutes)

    def _time_entry(self, action, values=None, identifier=None):
        if action == "delete":
            transfer.automatic_backup(self._db)
            with self._db.conn:
                self._db.conn.execute("DELETE FROM study_sessions WHERE id=?", (identifier,))
        else:
            self._timer.checkpoint()
            return save_manual(self._db, values, identifier)

    def _notifications(self):
        return [r for r in reminders.center_entries(self._db) if r["state"] != "Dismissed"]

    def _reminder_action(self, identifier, action):
        if action not in ("dismiss", "snooze"):
            raise ValueError("Choose Dismiss or Snooze.")
        reminders.change_notification(self._db, identifier, snooze=10 if action == "snooze" else 0)

    def _plan_block(self, values, identifier=None, delete=False):
        db = self._db
        with db.conn:
            if delete:
                db.conn.execute("DELETE FROM planned_study WHERE id=?", (identifier,))
                return
            data = {"title": values["title"].strip(), "day": iso(values["day"], required=True),
                    "clock": clock(values.get("clock", "")), "minutes": duration(values["minutes"], "Minutes", 1, 1440),
                    "task_id": values.get("task_id")}
            if not data["title"]:
                raise ValueError("Time blocks need a title.")
            return db._update("planned_study", identifier, data) if identifier else db._insert("planned_study", data)

    def _category(self, values, identifier=None):
        from .groups import group_save

        original = self._db.row("categories", identifier) if identifier else {}
        return group_save(self._db, "categories", original | values, identifier)

    def _roadmap(self, values, identifier=None, phase=False):
        if phase:
            original = self._db.row("phases", identifier) if identifier else {}
            return self._db.save_phase(original | values, identifier)
        from .groups import group_save

        original = self._db.row("roadmaps", identifier) if identifier else {}
        return group_save(self._db, "roadmaps", original | values, identifier)

    def _review(self, reflection=""):
        with self._db.conn:
            self._db.conn.execute("INSERT OR REPLACE INTO daily_reviews VALUES(?,?)",
                                  (self._db.today().isoformat(), str(reflection)))

    def _restore(self, token):
        pending = self._pending_restore
        if pending is None or token != pending[0]:
            raise ValueError("Choose the backup or workspace file again.")
        self._pending_restore = None
        _, kind, path = pending
        self._timer.stop()
        self._undo.clear()
        self._redo.clear()
        return (transfer.restore if kind == "backup_preview" else transfer.import_workspace)(self._db, path).name

    def _parse_project(self, outline):
        document = markdown_project(outline)
        _, counts, warnings = validated(document)
        return {"document": document, "counts": dict(counts), "warnings": warnings}

    def _import_project(self, document, existing=None, skip_duplicates=True):
        return import_project(self._db, document, existing=existing, skip_duplicates=skip_duplicates)

    def _undo_import(self):
        return undo_import(self._db)

    def _file(self, action, identifier=None):
        import webview

        options = {
            "project_import": ("Project files (*.xlsx;*.csv;*.md;*.json;*.txt)", None),
            "project_export": ("Project JSON (*.json)", "toodle-project.json"),
            "workspace_export": ("Workspace JSON (*.json)", "toodle-workspace.json"),
            "workspace_preview": ("Workspace JSON (*.json)", None),
            "tasks_export": ("CSV (*.csv)", "toodle-tasks.csv"),
            "journal_export": ("Markdown (*.md)", "toodle-journal.md"),
            "progress_export": ("Markdown (*.md)", "toodle-progress.md"),
            "backup": ("SQLite backup (*.sqlite3)", "toodle-backup.sqlite3"),
            "backup_preview": ("SQLite backup (*.sqlite3)", None),
        }
        if action not in options or self._window is None:
            raise ValueError("Choose a supported desktop file action.")
        kind, name = options[action]
        chosen = self._window.create_file_dialog(webview.FileDialog.SAVE if name else webview.FileDialog.OPEN,
                                                 save_filename=name or "", file_types=(kind,))
        if not chosen:
            return None
        path = Path(chosen[0] if isinstance(chosen, (tuple, list)) else chosen)
        return self._worker.submit(self._file_operation, action, path, identifier).result()

    def _file_operation(self, action, path, identifier):
        db = self._db
        if action == "project_import":
            document = read_project(path)
            _, counts, warnings = validated(document)
            return {"document": document, "counts": dict(counts), "warnings": warnings}
        if path.resolve() == db.path.resolve():
            raise ValueError("Choose a different path from the active Toodle database.")
        if action in ("backup_preview", "workspace_preview"):
            if action == "backup_preview":
                summary = transfer.backup_summary(db, path)
            else:
                if path.stat().st_size > transfer.MAX_IMPORT_BYTES:
                    raise ValueError("Workspace JSON must be 25 MB or smaller.")
                document = json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(document, dict) or document.get("format") != "cyber-mission-workspace":
                    raise ValueError("Choose a Toodle workspace export.")
                tables = document.get("tables")
                if not isinstance(tables, dict) or not all(isinstance(rows, list) for rows in tables.values()):
                    raise ValueError("The workspace contains invalid data tables.")
                counts = {"tasks": "tasks", "projects": "projects", "journal": "journal entries",
                          "study_sessions": "time records"}
                summary = "\n".join(f"{len(tables.get(table, []))} {label}" for table, label in counts.items())
            token = uuid4().hex
            self._pending_restore = (token, action, path)
            return {"summary": summary, "token": token}
        if action == "project_export":
            path.write_text(json.dumps(project_document(db, identifier), ensure_ascii=False, indent=2), encoding="utf-8")
        elif action == "backup":
            self._timer.checkpoint()
            transfer.backup(db, path)
        else:
            exporter = {"workspace_export": transfer.export_workspace, "tasks_export": transfer.export_tasks,
                        "journal_export": transfer.export_journal, "progress_export": transfer.export_progress}[action]
            exporter(db, path)
        return {"name": path.name}
