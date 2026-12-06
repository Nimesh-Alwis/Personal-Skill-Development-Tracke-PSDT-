"""Parse, preview and transactionally import portable project hierarchies."""
import csv
import io
import json
import re
from collections import Counter
from contextlib import closing
from datetime import date, datetime, timedelta
from hashlib import sha256
from pathlib import Path

from .planning import clock, normalize_rule
from .store import PHASE_FIELDS, PLANNING_FIELDS, PROJECT_FIELDS, TASK_FIELDS, duration, fields, iso

HEADERS = ("Project", "Phase", "Main Task", "Subtask", "Description", "Start Date", "Deadline",
           "Scheduled Date", "Estimated Minutes", "Priority", "Status", "Category", "Tags", "Notes")
PROJECT_EXTRA = dict(icon="", color="#FF7139", priority="Medium", estimate_minutes=0, resources="", tags="")
PHASE_EXTRA = dict(estimate_minutes=0, notes="")
MAX_BYTES = 25 * 1024 * 1024
FORMAT = "asura-project"


def text_value(value):
    if isinstance(value, datetime):
        return value.date().isoformat()
    return value.isoformat() if isinstance(value, date) else str(value).strip() if value is not None else ""


def normalized(key):
    return " ".join(str(key or "").strip().casefold().replace("_", " ").split())


def blank_project(title=""):
    return {"format": FORMAT, "version": 1, "project": {"title": title}, "phases": [], "tasks": []}


def table_project(rows, title="", mapping=None):
    result = blank_project(title)
    phases, mains = {}, {}
    warnings = []
    mapping = {normalized(key): normalized(value) for key, value in (mapping or {}).items()}
    expected = {normalized(name) for name in HEADERS}
    seen_rows = set()
    for line, raw in enumerate(rows, 2):
        row = {mapping.get(normalized(k), normalized(k)): text_value(v) for k, v in raw.items()}
        if not expected.intersection(row):
            continue
        if not all(key in row for key in ("phase", "main task", "subtask")):
            raise ValueError("Map spreadsheet headers for Phase, Main Task, and Subtask.")
        if not any(row.values()):
            continue
        name, phase, main, sub = (row.get(key, "") for key in ("project", "phase", "main task", "subtask"))
        if not phase or not main:
            raise ValueError(f"Row {line} needs a phase and a main task.")
        if not result["project"]["title"] and name:
            result["project"]["title"] = name
        if name and result["project"]["title"] != name:
            warning = f"Row {line} lists project {name!r}; it will be previewed under the selected project title."
            if warning not in warnings:
                warnings.append(warning)
        phase_key = phase, row.get("phase group", "")
        main_key = phase_key, main, row.get("main task group", "")
        if phase_key not in phases:
            phases[phase_key] = {"title": phase, "tasks": []}
            result["phases"].append(phases[phase_key])
        if main_key not in mains:
            mains[main_key] = {"title": main, "children": []}
            phases[phase_key]["tasks"].append(mains[main_key])
        task = {dest: row.get(src, "") for dest, src in (
            ("description", "description"), ("start_date", "start date"), ("due_date", "deadline"),
            ("scheduled_date", "scheduled date"), ("estimate_minutes", "estimated minutes"),
            ("priority", "priority"), ("status", "status"), ("category", "category"),
            ("tags", "tags"), ("notes", "notes"),
        )}
        task["estimate_minutes"] = task["estimate_minutes"] or 0
        task["priority"] = task["priority"].title() or "Medium"
        statuses = {value.casefold(): value for value in ("Not Started", "In Progress", "On Hold", "Completed")}
        task["status"] = statuses.get(task["status"].casefold(), task["status"] or "Not Started")
        key = (*main_key, sub, tuple(task.values()))
        if key in seen_rows:
            warnings.append(f"Row {line} duplicates an earlier task.")
        seen_rows.add(key)
        if sub:
            mains[main_key]["children"].append({"title": sub, **task})
        else:
            mains[main_key].update(task)
    result["warnings"] = warnings
    return result


META = {"due": "due_date", "deadline": "due_date", "start": "start_date", "estimate": "estimate_minutes",
        "priority": "priority", "description": "description", "notes": "notes", "tags": "tags",
        "scheduled": "scheduled_date", "category": "category"}


def markdown_project(source, title=""):
    result = blank_project(title)
    phase = main = last = None
    indentation = []
    warnings = []
    for number, original in enumerate(source.splitlines(), 1):
        line = original.strip()
        if not line:
            continue
        heading = re.match(r"^(#{1,3})\s+(.+)$", line)
        plain_heading = re.match(r"^(Project|Phase(?:\s+\d+)?|Main Task)\s*[:—-]\s*(.+)$", line, re.I)
        if heading or plain_heading:
            if heading:
                depth = len(heading[1])
                value = heading[2]
            else:
                value = plain_heading[2]
                depth = 1 if plain_heading[1].lower() == "project" else 2 if plain_heading[1].lower().startswith("phase") else 3
            if depth == 1:
                if result["project"]["title"] and result["project"]["title"] != value and not title:
                    warnings.append(f"Line {number} contains another project heading.")
                result["project"]["title"] = title or value
                last = result["project"]
            elif depth == 2:
                phase = {"title": value, "tasks": []}
                result["phases"].append(phase)
                main, last = None, phase
            elif phase is not None:
                main = {"title": value, "children": []}
                phase["tasks"].append(main)
                last = main
            else:
                raise ValueError(f"Line {number} has a main task without a phase. Add a phase heading above it.")
            indentation = []
            continue
        bullet = re.match(r"^([-*+]|\d+[.)])\s+(?:\[([ xX])\]\s*)?(.+)$", line)
        if not bullet:
            holder = last if last is not None else result["project"]
            holder["notes"] = (holder.get("notes", "") + "\n" + line).strip()
            continue
        body = bullet[3].split("|")
        task = {"title": body[0].strip(), "status": "Completed" if (bullet[2] or "").lower() == "x" else "Not Started"}
        for metadata in body[1:]:
            key, sep, value = metadata.strip().partition(":")
            if not sep or key.lower() not in META:
                notes = task.get("notes", "")
                task["notes"] = (notes + "\n" + metadata).strip()
                warnings.append(f"Line {number} includes metadata retained as notes.")
                continue
            field = META[key.lower()]
            value = value.strip()
            task[field] = value.removesuffix("m") if field == "estimate_minutes" else value.title() if field == "priority" else value
        indent = len(original.expandtabs(4)) - len(original.expandtabs(4).lstrip())
        while indentation and indentation[-1][0] >= indent:
            indentation.pop()
        if indentation:
            indentation[-1][1].setdefault("children", []).append(task)
        elif main is not None:
            main["children"].append(task)
        elif phase is not None:
            phase["tasks"].append(task)
        else:
            result["tasks"].append(task)
        indentation.append((indent, task))
        last = task
    result["warnings"] = warnings
    return result


def read_project(path, *, title="", delimiter=",", mapping=None, sheets=()):
    path = Path(path)
    if path.stat().st_size > MAX_BYTES:
        raise ValueError("Choose a project file smaller than 25 MB.")
    suffix = path.suffix.lower()
    if suffix == ".xlsx":
        from zipfile import ZipFile
        from openpyxl import load_workbook

        with ZipFile(path) as archive:
            if sum(item.file_size for item in archive.infolist()) > 125 * 1024 * 1024:
                raise ValueError("This workbook expands beyond 125 MB.")
        with closing(load_workbook(path, read_only=True, data_only=False, keep_links=False)) as workbook:
            def rows():
                for name in sheets or workbook.sheetnames:
                    sheet = workbook[name]
                    values = sheet.iter_rows(values_only=True)
                    headers = next(values, ())
                    if not headers:
                        continue
                    for row in values:
                        yield dict(zip(headers, row))
            return table_project(rows(), title, mapping)
    source = path.read_text(encoding="utf-8-sig")
    if suffix == ".csv":
        if len(delimiter) != 1:
            raise ValueError("Enter one delimiter character.")
        return table_project(csv.DictReader(io.StringIO(source), delimiter=delimiter), title, mapping)
    if suffix in (".md", ".txt"):
        return markdown_project(source, title)
    if suffix == ".json":
        data = json.loads(source)
        if isinstance(data, dict) and data.get("format") == "cyber-mission-roadmap" and data.get("version") == 1:
            data = blank_project(title or path.stem) | {"phases": [
                {**phase, "tasks": phase.get("children", [])} for phase in data["phases"]
            ]}
        if title and isinstance(data, dict) and isinstance(data.get("project"), dict):
            data["project"]["title"] = title
        return data
    raise ValueError("Choose an Excel, CSV, Markdown, text, or JSON project file.")


def validated(document):
    if (not isinstance(document, dict) or document.get("format") != FORMAT or document.get("version") != 1
            or not isinstance(document.get("project"), dict)):
        raise ValueError("Choose a Toodle project document with schema version 1.")
    metadata = document["project"].copy()
    if metadata.get("status") == "Active":
        metadata["status"] = "In Progress"
    if metadata.get("status") == "Archived":
        metadata["archived"], metadata["status"] = 1, "Not Started"
    project = fields(metadata, PROJECT_FIELDS | PROJECT_EXTRA)
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", project["color"]):
        raise ValueError("Project colors use #RRGGBB.")
    count = Counter()
    warnings = list(document.get("warnings", []))
    if not all(isinstance(warning, str) for warning in warnings):
        raise ValueError("Import warnings must be text.")

    def task_list(raw, depth):
        if not isinstance(raw, list) or raw and depth > 3:
            raise ValueError("Each phase supports up to three task levels.")
        result = []
        names = set()
        for item in raw:
            if not isinstance(item, dict):
                raise ValueError("Every task must contain a title.")
            record = fields(item, TASK_FIELDS)
            if record["title"].casefold() in names:
                warnings.append(f'Duplicate task title: {record["title"]}')
                count["duplicates"] += 1
            names.add(record["title"].casefold())
            count["main" if depth == 1 else "subtasks"] += 1
            count["completed"] += record["status"] == "Completed"
            count["minutes"] += record["estimate_minutes"]
            for key in ("scheduled_date", "repeat_until", "repeat_from"):
                record[key] = iso(item.get(key, ""), key.replace("_", " "))
            record["due_time"] = clock(item.get("due_time", ""))
            record["recurrence_rule"] = normalize_rule(item.get("recurrence_rule", ""))
            record["daily_priority"] = int(bool(item.get("daily_priority", 0)))
            for name in ("category", "completions", "occurrence_edits", "reminders", "sessions", "history", "archived"):
                if name in item:
                    record[name] = item[name]
            record["children"] = task_list(item.get("children", []), depth + 1)
            if record["recurring"] and record["children"]:
                raise ValueError(f'{record["title"]!r} cannot repeat and contain child tasks.')
            result.append(record)
        return result

    if not isinstance(document.get("phases"), list):
        raise ValueError("The phases value must be a list.")
    phases = []
    for phase in document["phases"]:
        if not isinstance(phase, dict):
            raise ValueError("Every phase must contain a title.")
        phases.append(fields(phase, PHASE_FIELDS | PHASE_EXTRA) | {"tasks": task_list(phase.get("tasks", []), 1)})
    count["phases"] = len(phases)
    branch = task_list(document.get("tasks", []), 1)
    payload = metadata
    extras = {k: payload[k] for k in ("is_muted", "muted_at", "mute_reason", "archived", "category") if k in payload}
    for name, value in extras.items():
        if name in ("is_muted", "archived") and value not in (0, 1):
            raise ValueError("Project mute and archive flags must be 0 or 1.")
        if name not in ("is_muted", "archived") and not isinstance(value, str):
            raise ValueError(f"{name} must be text.")
    return blank_project() | {"project": project | extras, "phases": phases, "tasks": branch}, count, warnings


def import_project(store, document, *, existing=None, skip_duplicates=True):
    clean, counts, warnings = validated(document)
    digest = sha256(json.dumps(clean, sort_keys=True).encode()).hexdigest()
    changes = {"project": existing is None, "phases": [], "tasks": []}
    with store.conn:
        store.conn.execute("BEGIN IMMEDIATE")
        if skip_duplicates and store.conn.execute(
            "SELECT 1 FROM project_imports WHERE digest=? AND project_id IS NOT NULL AND (? IS NULL OR project_id=?)",
            (digest, existing, existing),
        ).fetchone():
            raise ValueError("This project was already imported. Choose intentional duplicates to import again.")
        project = clean["project"].copy()
        category_name = project.pop("category", "")
        if category_name:
            project["category_id"] = resolve_category(store, category_name)
        project.update(created_at=store.stamp(), updated_at=store.stamp())
        project_id = existing or store._insert("projects", project | {"position": store._next_position("projects")})
        if existing:
            store.row("projects", existing)

        def insert_tasks(items, phase_id=None, parent_id=None):
            for item in items:
                task = {key: value for key, value in item.items() if key in TASK_FIELDS or key in PLANNING_FIELDS}
                match = store.conn.execute(
                    "SELECT id FROM tasks WHERE project_id=? AND phase_id IS ? AND parent_id IS ? AND title=? COLLATE NOCASE",
                    (project_id, phase_id, parent_id, task["title"]),
                ).fetchone() if skip_duplicates else None
                if match:
                    insert_tasks(item["children"], phase_id, match[0])
                    continue
                if task["status"] == "Completed" and not task["recurring"] and not task["completed_on"]:
                    task["completed_on"] = store.today().isoformat()
                identifier = store._insert("tasks", task | dict(
                    parent_id=parent_id, phase_id=phase_id, project_id=project_id,
                    category_id=resolve_category(store, item.get("category", "")),
                    position=store._next_position("tasks", phase_id, parent_id), created_at=store.stamp(),
                    updated_at=store.stamp(), archived=int(bool(item.get("archived", False))),
                ))
                changes["tasks"].append(identifier)
                for day, completed in item.get("completions", {}).items():
                    store.conn.execute("INSERT INTO recurring_completions VALUES(?,?,?)",
                                       (identifier, iso(day, required=True), iso(completed, required=True)))
                for related, keys in (
                    ("occurrence_edits", ("occurrence_date", "title", "scheduled_date", "due_date", "due_time", "cancelled")),
                    ("study_sessions", ("day", "seconds", "category", "kind", "started_at", "ended_at", "note")),
                    ("reminders", ("days_before", "at", "clock")),
                    ("completion_history", ("title", "occurrence_date", "event", "recorded_at", "due_date", "due_time")),
                ):
                    collection = {"occurrence_edits": "occurrence_edits", "study_sessions": "sessions",
                                  "completion_history": "history", "reminders": "reminders"}[related]
                    for entry in item.get(collection, []):
                        payload = {key: entry[key] for key in keys if key in entry}
                        if "day" in payload:
                            iso(payload["day"], required=True)
                            payload["project_id"] = project_id
                        store._insert(related, payload | {"task_id": identifier})
                insert_tasks(item["children"], phase_id, identifier)

        for item in clean["phases"]:
            phase = {key: value for key, value in item.items() if key != "tasks"}
            match = store.conn.execute(
                "SELECT id FROM phases WHERE project_id=? AND title=? COLLATE NOCASE",
                (project_id, phase["title"]),
            ).fetchone() if skip_duplicates else None
            phase_id = match[0] if match else store._insert("phases", phase | {
                "project_id": project_id, "position": store._next_position("phases"),
            })
            if not match:
                changes["phases"].append(phase_id)
            insert_tasks(item["tasks"], phase_id)
        insert_tasks(clean["tasks"])
        store._validate_all_schedules()
        store._recalculate()
        changes["signature"] = import_signature(store, project_id, changes)
        store._insert("project_imports", dict(project_id=project_id, digest=digest,
                                             changes=json.dumps(changes), created_at=store.stamp()))
    return project_id, len(changes["tasks"]), warnings


def resolve_category(store, name):
    if not isinstance(name, str) or not name.strip():
        return None
    row = store.conn.execute("SELECT id FROM categories WHERE title=?", (name.strip(),)).fetchone()
    return row[0] if row else store._insert("categories", {"title": name.strip()})


def import_signature(store, project_id, changes):
    ids = set(changes["tasks"])
    phases = set(changes["phases"])
    tables = {
        "tasks": [r for r in store.rows("SELECT * FROM tasks ORDER BY id") if
                  r["id"] in ids or r["parent_id"] in ids or r["phase_id"] in phases
                  or changes["project"] and r["project_id"] == project_id],
        "phases": [r for r in store.rows("SELECT * FROM phases ORDER BY id") if
                   r["id"] in phases or changes["project"] and r["project_id"] == project_id],
    }
    if changes["project"]:
        tables["projects"] = [store.row("projects", project_id)]
    for table in ("study_sessions", "reminders", "completion_history", "occurrence_edits", "recurring_completions",
                  "planned_study", "journal"):
        tables[table] = [r for r in store.rows(f"SELECT * FROM {table} ORDER BY rowid")
                         if r["task_id"] in ids or changes["project"] and r.get("project_id") == project_id]
    return sha256(json.dumps(tables, sort_keys=True).encode()).hexdigest()


def undo_import(store):
    from .transfer import automatic_backup

    source = store.rows("SELECT * FROM project_imports WHERE project_id IS NOT NULL ORDER BY id DESC LIMIT 1")
    if not source:
        raise ValueError("There is no project import to undo.")
    row = source[0]
    changes = json.loads(row["changes"])
    automatic_backup(store)
    with store.conn:
        store.conn.execute("BEGIN IMMEDIATE")
        if import_signature(store, row["project_id"], changes) != changes["signature"]:
            raise ValueError("The imported work has changed since import. Review those changes before removing it.")
        for table in ("tasks", "phases"):
            store.conn.executemany(f"DELETE FROM {table} WHERE id=?", ((item,) for item in reversed(changes[table])))
        if changes["project"]:
            store.conn.execute("DELETE FROM projects WHERE id=?", (row["project_id"],))
        store.conn.execute("DELETE FROM project_imports WHERE id=?", (row["id"],))
        store._recalculate()
    return row["project_id"]


def project_document(store, project_id, template=False):
    project = store.row("projects", project_id)
    output = blank_project(project["title"])
    people = {r["id"]: r["title"] for r in store.rows("SELECT id,title FROM categories")}
    output["project"].update({key: project[key] for key in (*PROJECT_FIELDS, *PROJECT_EXTRA)})
    output["project"]["category"] = people.get(project["category_id"], "")
    if not template:
        output["project"].update({key: project[key] for key in ("is_muted", "muted_at", "mute_reason", "archived")})
    else:
        output["project"].update(progress=0, status="Not Started")
        checklist = json.loads(output["project"]["checklist"])
        for item in checklist:
            item["done"] = False
        output["project"]["checklist"] = json.dumps(checklist, ensure_ascii=False)
    tasks = store.rows(
        "SELECT t.* FROM tasks t JOIN effective_projects e ON e.task_id=t.id WHERE e.project_id=? ORDER BY position,id",
        (project_id,),
    )
    ids = {r["id"]: r for r in tasks}
    nodes = {}
    completions = store._completion_dates()
    for t in tasks:
        node = {key: t[key] for key in (*TASK_FIELDS, *PLANNING_FIELDS)}
        node.update(category=people.get(t["category_id"], ""), children=[])
        if template:
            node.update(status="Not Started", completed_on="", actual_on="", actual_minutes=0)
        else:
            node.update(completions=completions[t["id"]], archived=t["archived"])
            for key, table in (("occurrence_edits", "occurrence_edits"), ("sessions", "study_sessions"),
                               ("history", "completion_history"), ("reminders", "reminders")):
                node[key] = store.rows(f"SELECT * FROM {table} WHERE task_id=?", (t["id"],))
        nodes[t["id"]] = node
    phases = {}
    for phase in store.rows(
        """SELECT p.* FROM phases p LEFT JOIN roadmaps r ON r.id=p.roadmap_id
           WHERE p.project_id=? OR r.project_id=? ORDER BY p.position,p.id""", (project_id, project_id)
    ):
        phases[phase["id"]] = {key: phase[key] for key in (*PHASE_FIELDS, *PHASE_EXTRA)} | {"tasks": []}
    for t in tasks:
        if t["parent_id"] in ids:
            nodes[t["parent_id"]]["children"].append(nodes[t["id"]])
        elif t["phase_id"] in phases:
            phases[t["phase_id"]]["tasks"].append(nodes[t["id"]])
        else:
            output["tasks"].append(nodes[t["id"]])
    output["phases"] = list(phases.values())
    return output


def rebase_template(document, new_day):
    base = document["project"].get("start_date") or document.get("template_anchor") or new_day
    delta = date.fromisoformat(iso(new_day, required=True)) - date.fromisoformat(base)

    def shift(item):
        if isinstance(item, dict):
            for key, value in item.items():
                if key in ("start_date", "due_date", "scheduled_date", "repeat_from", "repeat_until") and value:
                    item[key] = (date.fromisoformat(value) + delta).isoformat()
                elif isinstance(value, (list, dict)):
                    shift(value)
        elif isinstance(item, list):
            for child in item:
                shift(child)
    shift(document)
    return document
