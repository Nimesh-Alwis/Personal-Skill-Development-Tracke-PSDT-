"""Data and actions exposed to the local Toodle desktop frontend."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
import json
from pathlib import Path
import sqlite3
from uuid import uuid4

from . import reminders, transfer, roadmap_import, roadmap_views, roadmap_files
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
        self._roadmap_changes = {}
        self._roadmap_creations = {}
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
            "roadmap_graph": self._roadmap_graph, "roadmap_canvas": self._roadmap_canvas,
            "roadmap_command": self._roadmap_command, "roadmap_parse": self._roadmap_parse,
            "roadmap_validate": self._roadmap_validate, "roadmap_import": self._roadmap_import,
            "roadmap_templates": self._roadmap_templates,
            "roadmap_task_change": self._roadmap_task_change, "roadmap_replay": self._roadmap_replay,
            "roadmap_replay_creation": self._roadmap_replay_creation,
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
            if task_id is not None and action == "start":
                roadmap_views.require_dependencies(self._db, [task_id], start_only=True)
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
        for row in db.rows("""SELECT e.project_id, COUNT(*) AS total, SUM(t.status='Completed') AS done
            FROM effective_projects e JOIN tasks t ON t.id=e.task_id WHERE t.archived=0
            AND EXISTS(SELECT 1 FROM roadmaps r WHERE r.project_id=e.project_id)
            AND NOT EXISTS(SELECT 1 FROM tasks child WHERE child.parent_id=t.id AND child.archived=0)
            GROUP BY e.project_id"""):
            project = next((p for p in projects if p['id'] == row['project_id']), None)
            if project is not None:
                project['progress'] = round(100 * row['done'] / row['total'])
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
            "roadmaps": roadmap_views.library(db),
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
        task = previous | ({"roadmap_blocked": 0} if "status" in values else {}) | values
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

    def _roadmap_graph(self, identifier):
        return roadmap_views.graph(self._db, identifier)

    def _roadmap_canvas(self, identifier, state, revision):
        return roadmap_views.save_canvas(self._db, identifier, state, revision)

    def _roadmap_parse(self, outline=None, name=None, content=None, table=None, mapping=None):
        if table is not None:
            return {"document": roadmap_import.from_table(table, mapping or {})}
        if name is not None:
            return roadmap_import.read_source(name, roadmap_files.image_bytes(content))
        return {"document": roadmap_import.parse_text(outline)}

    def _roadmap_validate(self, document):
        _, counts, warnings = roadmap_import.clean_document(document)
        return dict(counts=counts, warnings=warnings)

    def _roadmap_import(self, document, target, existing=None, allow_repeat=False):
        return roadmap_import.commit(self._db, document, target, existing, allow_repeat)

    def _roadmap_templates(self, name=None):
        if name is not None:
            return roadmap_import.template(name)
        return dict(builtins=list(roadmap_import.TEMPLATES), saved=[
            row | {"document": json.loads(row["document"])}
            for row in self._db.rows("SELECT * FROM roadmap_templates ORDER BY title,id")])

    def _roadmap_task_change(self, identifier, values=None, done=None):
        db = self._db
        before = read_branch(db, identifier)
        if not before[0]:
            raise ValueError("This task no longer exists.")
        if done is not None:
            db.set_completed(identifier, bool(done))
        else:
            record = db.row("tasks", identifier) | ({"roadmap_blocked": 0} if values and "status" in values else {}) | (values or {})
            db.save_task(record["phase_id"], record["parent_id"], record, identifier)
        return self._remember_roadmap(identifier, before, read_branch(db, identifier))

    def _remember_roadmap(self, identifier, before, after):
        token = uuid4().hex
        self._roadmap_changes[token] = (identifier, before, after)
        if len(self._roadmap_changes) > 200:
            del self._roadmap_changes[next(iter(self._roadmap_changes))]
        return token

    def _roadmap_replay(self, token, redo=False):
        if token not in self._roadmap_changes:
            raise ValueError("This task change is no longer available to undo.")
        identifier, before, after = self._roadmap_changes[token]
        if set(read_branch(self._db, identifier)[0]) != set(before[0]):
            raise ValueError("This task's children have changed. The action could not be reversed safely.")
        apply_change(self._db, before if redo else after, after if redo else before)

    def _record_roadmap_creation(self, keys):
        token = uuid4().hex
        self._roadmap_creations[token] = roadmap_views.capture_creation(self._db, keys)
        if len(self._roadmap_creations) > 120:
            del self._roadmap_creations[next(iter(self._roadmap_creations))]
        return token

    def _roadmap_replay_creation(self, token, redo=False):
        if token not in self._roadmap_creations:
            raise ValueError("This creation is no longer available to undo.")
        roadmap_views.replay_creation(self._db, self._roadmap_creations[token], redo)

    def _roadmap_command(self, action, identifier=None, values=None):
        db = self._db
        values = values or {}
        if action == "create":
            with roadmap_views.transaction(db):
                return roadmap_views.create_view(db, values.get("title", ""), values.get("project_id"))
        if action == "dependency":
            return roadmap_views.set_dependency(db, identifier, **values)
        if action == "paste":
            mapping = roadmap_import.paste(db, identifier, **values)
            return {"mapping": mapping, "token": self._record_roadmap_creation(mapping.values())}
        if action == "create_node":
            graph = self._roadmap_graph(identifier)
            project = graph["roadmap"]["project_id"]
            parent = next((node for node in graph["nodes"] if node["id"] == values["parent"]), None)
            if parent is None:
                raise ValueError("The parent has changed.")
            row = parent["record"]
            title = values["title"]
            if values["phase"]:
                if parent["type"] != "project":
                    raise ValueError("A phase belongs directly beneath the project.")
                key = f'p{db.save_phase(dict(title=title, project_id=project, roadmap_id=None if project else identifier))}'
            else:
                phase = row["id"] if parent["type"] == "phase" else row.get("phase_id")
                task = row["id"] if parent["type"] == "task" else None
                roadmap = identifier if project is None else row.get("roadmap_id")
                key = f't{db.save_task(phase, task, dict(title=title, project_id=project, roadmap_id=roadmap))}'
            return {"key": key, "token": self._record_roadmap_creation([key])}
        if action == "template":
            clean, _, _ = roadmap_import.clean_document(values["document"])
            title = values["title"].strip()
            if not title:
                raise ValueError("Enter a template name.")
            with roadmap_views.transaction(db):
                return db._insert("roadmap_templates", {"title": title, "document": json.dumps(clean, ensure_ascii=False)})
        view = db.row("roadmaps", identifier)
        if action == "phase_duplicate":
            from .groups import group_duplicate

            return group_duplicate(db, "phases", values["phase_id"])
        if action == "phase_move":
            return roadmap_views.phase_reorder(db, values["phase_id"], values["offset"], identifier)
        if action == "phase_delete":
            phase_id = values["phase_id"]
            if not any(n["id"] == f"p{phase_id}" for n in self._roadmap_graph(identifier)["nodes"]):
                raise ValueError("This phase does not belong to the roadmap.")
            self._timer.checkpoint()
            transfer.automatic_backup(db)
            if self._timer.task_id and db.row("tasks", self._timer.task_id)["phase_id"] == phase_id:
                self._timer.stop()
            return db.delete("phases", phase_id)
        if action == "rename":
            return self._roadmap({"title": values["title"]}, identifier)
        if action == "link":
            if view["project_id"] is not None:
                raise ValueError("This roadmap already has a linked project.")
            db.row("projects", values["project_id"])
            with roadmap_views.transaction(db):
                db._update("roadmaps", identifier, {"project_id": values["project_id"]})
            return identifier
        state, _ = roadmap_views.load_canvas(db, identifier)
        if action == "archive":
            with roadmap_views.transaction(db):
                db.conn.execute("""INSERT INTO roadmap_canvases(roadmap_id,archived) VALUES(?,?)
                    ON CONFLICT(roadmap_id) DO UPDATE SET archived=excluded.archived""", (identifier, int(values["archived"])))
            return identifier
        if action == "duplicate" and view["project_id"] is not None:
            with roadmap_views.transaction(db):
                new = roadmap_views.create_view(db, view["title"] + " (copy)", view["project_id"])
                db._insert("roadmap_canvases", {"roadmap_id": new, "state": json.dumps(state, ensure_ascii=False)})
                return new
        raise ValueError("Unknown roadmap action.")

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
        self._roadmap_changes.clear()
        self._roadmap_creations.clear()
        return (transfer.restore if kind == "backup_preview" else transfer.import_workspace)(self._db, path).name

    def _parse_project(self, outline):
        document = markdown_project(outline)
        _, counts, warnings = validated(document)
        return {"document": document, "counts": dict(counts), "warnings": warnings}

    def _import_project(self, document, existing=None, skip_duplicates=True):
        return import_project(self._db, document, existing=existing, skip_duplicates=skip_duplicates)

    def _undo_import(self):
        return undo_import(self._db)

    def _file(self, action, identifier=None, extension=None, content=None, page=None):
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
            "roadmap_import": ("Roadmap files (*.md;*.txt;*.json;*.csv;*.xlsx)", None),
        }
        if action in ("roadmap_export", "roadmap_example"):
            allowed = {"roadmap_export": ("png", "svg", "pdf", "md", "json"),
                       "roadmap_example": ("md", "txt", "json", "csv", "xlsx")}
            if extension not in allowed[action]:
                raise ValueError("Choose a supported roadmap format.")
            options[action] = (f"{extension.upper()} (*.{extension})", f"toodle-roadmap.{extension}")
        if action not in options or self._window is None:
            raise ValueError("Choose a supported desktop file action.")
        kind, name = options[action]
        chosen = self._window.create_file_dialog(webview.FileDialog.SAVE if name else webview.FileDialog.OPEN,
                                                 save_filename=name or "", file_types=(kind,))
        if not chosen:
            return None
        path = Path(chosen[0] if isinstance(chosen, (tuple, list)) else chosen)
        return self._worker.submit(self._file_operation, action, path, identifier, extension, content, page).result()

    def _file_operation(self, action, path, identifier, extension=None, content=None, page=None):
        db = self._db
        if action == "roadmap_import":
            with path.open("rb") as selected:
                return roadmap_import.read_source(path.name, selected.read(roadmap_import.MAX_BYTES + 1))
        if action == "project_import":
            document = read_project(path)
            _, counts, warnings = validated(document)
            return {"document": document, "counts": dict(counts), "warnings": warnings}
        if path.resolve() == db.path.resolve():
            raise ValueError("Choose a different path from the active Toodle database.")
        if action == "roadmap_export":
            roadmap_files.write_export(path, extension, content, page)
            return {"name": path.name}
        if action == "roadmap_example":
            roadmap_files.atomic_write(path, roadmap_files.example(extension))
            return {"name": path.name}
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
