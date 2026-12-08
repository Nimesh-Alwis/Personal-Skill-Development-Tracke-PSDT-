"""Read, validate, and commit portable visual roadmaps."""
from collections import Counter, defaultdict
from contextlib import closing
import csv
from hashlib import sha256
import io
import json
from pathlib import Path
import re
from zipfile import BadZipFile, ZipFile

from .agenda import load_tasks
from .planning import clock, normalize_rule
from .project_io import PHASE_EXTRA, PROJECT_EXTRA, markdown_project, normalized, text_value
from .roadmap_views import KINDS, canvas_state, create_view, transaction, validate_edges
from .store import PHASE_FIELDS, PLANNING_FIELDS, PROJECT_FIELDS, TASK_FIELDS, fields, iso

FORMAT = "toodle-roadmap"
MAX_BYTES = 10 * 1024 * 1024
MAX_NODES = 12000
PORTABLE_ID = re.compile(r"[a-zA-Z0-9_.:-]{1,80}")
COLUMNS = ("Project", "Phase", "Main Task", "Subtask", "Description", "Priority", "Status",
           "Start Date", "Deadline", "Estimated Hours", "Estimated Minutes", "Notes", "Tags", "Dependencies")
TEMPLATES = {
    "Blank": (),
    "Learning": ("Foundation", "Intermediate", "Practical Exercises", "Advanced Topics", "Final Assessment"),
    "Research": ("Research Planning", "Literature Review", "Data Collection", "Analysis", "Documentation", "Final Report"),
    "Software Development": ("Requirements", "Planning", "UI/UX Design", "Development", "Testing", "Deployment", "Maintenance"),
    "Career": ("Skill Development", "Practical Projects", "Certifications", "Portfolio", "CV Preparation",
               "Interview Preparation", "Job Applications"),
}


def document(nodes, dependencies=(), **extra):
    return dict(format=FORMAT, version=1, nodes=nodes, dependencies=list(dependencies), **extra)


def template(title):
    return document([dict(id="root", type="project", parent=None, title=f"{title} Roadmap"), *(
        dict(id=f"p{index}", type="phase", parent="root", title=name)
        for index, name in enumerate(TEMPLATES[title], 1))])


def from_legacy(raw):
    if not isinstance(raw, dict) or raw.get("version") != 1 or raw.get("format") not in ("asura-project", "cyber-mission-roadmap"):
        raise ValueError("Choose a Toodle roadmap JSON document with schema version 1.")
    nodes = [dict(raw.get("project", {"title": "Imported roadmap"}), id="root", type="project", parent=None)]

    def branch(items, parent, depth=0):
        if not isinstance(items, list) or depth > 3 and items:
            raise ValueError("Expected a task list with at most three task levels.")
        for item in items:
            key = f"t{len(nodes)}"
            nodes.append(dict(item, id=key, type="task", parent=parent))
            branch(item.get("children", []), key, depth + 1)

    for phase in raw.get("phases", []):
        key = f"p{len(nodes)}"
        nodes.append(dict(phase, id=key, type="phase", parent="root"))
        branch(phase.get("tasks", phase.get("children", [])), key)
    branch(raw.get("tasks", []), "root")
    return document(nodes, warnings=raw.get("warnings", []))


def parse_text(source, title=""):
    if not isinstance(source, str) or len(source) > MAX_BYTES:
        raise ValueError("Choose text smaller than 10 MB.")
    if source.lstrip().startswith("{"):
        raw = json.loads(source)
        return preview_json(raw)
    if not re.search(r"(?im)^\s*(?:#{1,3}\s|(?:project|phase(?:\s+\d+)?|main task|subtask)\s*[:–—-])", source):
        return indented_document(source, title)
    # Keyword-based subtask lines can reuse the Markdown checkbox parser.
    source = re.sub(r"(?im)^(\s*)SUBTASK\s*:\s*", r"\1- ", source)
    return from_legacy(markdown_project(source, title if not re.search(r"(?im)^\s*(?:# |project\s*:)", source) else ""))


def indented_document(source, title):
    lines = [line.expandtabs(4) for line in source.splitlines() if line.strip()]
    if not lines:
        raise ValueError("Enter a project name and outline.")
    prefix = re.compile(r"^(?:[-*+]|\d+[.)])\s+")
    first = lines[0].strip()
    heading = not prefix.match(first) and not first.startswith("[")
    nodes = [dict(id="root", type="project", parent=None, title=first if heading else title or "Imported roadmap")]
    parents = []
    for line in lines[int(heading):]:
        indent = len(line) - len(line.lstrip())
        while parents and parents[-1][0] >= indent:
            parents.pop()
        text = prefix.sub("", line.strip())
        checkbox = re.match(r"^\[([ xX])\]\s*(.*)$", text)
        node_type = "task" if parents or checkbox else "phase"
        text = checkbox[2].strip() if checkbox else text
        node = dict(id=f"n{len(nodes)}", type=node_type, parent=parents[-1][1] if parents else "root", title=text)
        if checkbox:
            node["status"] = "Completed" if checkbox[1].lower() == "x" else "Not Started"
        nodes.append(node)
        parents.append((indent, node["id"]))
    return document(nodes)


def preview_json(raw):
    if not isinstance(raw, dict) or raw.get("format") != FORMAT:
        return from_legacy(raw)
    nodes = raw.get("nodes")
    edges = raw.get("dependencies", [])
    if (raw.get("version") != 1 or not isinstance(nodes, list) or not 1 <= len(nodes) <= MAX_NODES
            or not isinstance(edges, list) or len(edges) > MAX_NODES
            or any(not isinstance(n, dict) for n in nodes) or any(not isinstance(e, dict) for e in edges)):
        raise ValueError("Invalid Toodle roadmap JSON structure or schema version.")
    if any(not isinstance(n.get("id"), str) or n.get("type") not in ("project", "phase", "task") for n in nodes):
        raise ValueError("Every JSON node needs a string identifier and a valid node type.")
    editable = ("title", "description", "status", "priority", "start_date", "due_date", "notes", "tags")
    cleaned = [n | {k: str(n.get(k) or "") for k in editable if k in n or k == "title"}
               | {"parent": n.get("parent") if isinstance(n.get("parent"), str) else None} for n in nodes]
    warnings = raw.get("warnings")
    return raw | {"nodes": cleaned, "warnings": [str(w) for w in warnings] if isinstance(warnings, list) else [],
                  "dependencies": [e | {"source": str(e.get("source", "")), "target": str(e.get("target", ""))} for e in edges]}


def read_source(name, raw):
    if not raw or len(raw) > MAX_BYTES:
        raise ValueError("Choose a nonempty roadmap file smaller than 10 MB.")
    suffix = Path(name).suffix.lower()
    if suffix in (".txt", ".md", ".json"):
        text = raw.decode("utf-8-sig")
        if suffix == ".json":
            return {"document": preview_json(json.loads(text))}
        return {"document": parse_text(text, Path(name).stem)}
    if suffix == ".csv":
        source = raw.decode("utf-8-sig")
        try:
            delimiter = csv.Sniffer().sniff(source[:4096], delimiters=",;\t").delimiter
        except csv.Error:
            delimiter = ","
        return {"table": table_data(csv.reader(io.StringIO(source), delimiter=delimiter))}
    if suffix == ".xlsx":
        from openpyxl import load_workbook
        try:
            with ZipFile(io.BytesIO(raw)) as archive:
                if sum(entry.file_size for entry in archive.infolist()) > 70 * 1024 * 1024:
                    raise ValueError("This workbook expands beyond 70 MB.")
            with closing(load_workbook(io.BytesIO(raw), read_only=True, data_only=False, keep_links=False)) as book:
                tabs, remaining = [], MAX_NODES
                for sheet in book.worksheets:
                    data = table_data(sheet.iter_rows(values_only=True), remaining)
                    remaining -= len(data["rows"])
                    tabs.append(dict(data, name=sheet.title))
                tabs = [sheet for sheet in tabs if any(sheet["headers"])]
                if not tabs:
                    raise ValueError("The workbook has no sheet with headers.")
                return {"table": tabs[0], "sheets": tabs}
        except (BadZipFile, KeyError, OSError, SyntaxError) as error:
            raise ValueError("The Excel workbook could not be opened.") from error
    raise ValueError("Choose Markdown, text, JSON, Excel, or CSV.")


def table_data(rows, maximum=MAX_NODES):
    rows = iter(rows)
    headers = [text_value(value) for value in next(rows, ())]
    if len(headers) > 80:
        raise ValueError("Roadmap tables support up to 80 columns.")
    content = []
    for row in rows:
        values = [text_value(value) for _, value in zip(headers, row)]
        if any(values):
            content.append(values)
        if len(content) > maximum:
            raise ValueError("The table has more than 12,000 populated rows.")
    return dict(headers=headers, rows=content)


def from_table(table, mapping):
    headers = table["headers"]
    if not isinstance(headers, list) or not isinstance(table["rows"], list) or len(headers) > 80 or len(table["rows"]) > MAX_NODES:
        raise ValueError("Invalid roadmap table.")
    columns = [normalized(mapping.get(str(index), header)) for index, header in enumerate(headers)]
    nodes = [dict(id="root", type="project", parent=None, title="")]
    index = {}
    pending = {}
    warnings = []

    def find(parent, title, kind):
        key = parent, title.casefold()
        if key not in index:
            index[key] = dict(id=f"{kind[0]}{len(nodes)}", type=kind, parent=parent, title=title)
            nodes.append(index[key])
        return index[key]

    for number, values in enumerate(table["rows"], 2):
        row = dict(zip(columns, values))
        project, phase, main, sub = (row.get(k, "").strip() for k in ("project", "phase", "main task", "subtask"))
        if project and not nodes[0]["title"]:
            nodes[0]["title"] = project
        if project and project != nodes[0]["title"]:
            warnings.append(f"Row {number} uses another project title: {project}.")
        target = find("root", phase, "phase") if phase else nodes[0]
        if main:
            target = find(target["id"], main, "task")
        if sub:
            if not main:
                warnings.append(f"Row {number} has a subtask without a main task. Check its parent.")
            target = find(target["id"], sub, "task")
        if target.get("_row"):
            warnings.append(f"Row {number} repeats {target['title']}. Spreadsheet rows with matching paths are combined.")
        target["_row"] = True
        for field, column in (("description", "description"), ("priority", "priority"), ("status", "status"),
                              ("start_date", "start date"), ("due_date", "deadline"),
                              ("estimate_minutes", "estimated minutes"), ("notes", "notes"), ("tags", "tags")):
            if row.get(column):
                target[field] = row[column]
        if row.get("estimated hours") and not row.get("estimated minutes"):
            try:
                target["estimate_minutes"] = str(round(float(row["estimated hours"]) * 60))
            except (ValueError, OverflowError):
                target["estimate_minutes"] = row["estimated hours"]
        if row.get("dependencies"):
            pending.setdefault(target["id"], []).extend(re.split(r"\s*[,;]\s*", row["dependencies"]))
    tasks = defaultdict(list)
    for node in nodes:
        node.pop("_row", None)
        if node["type"] == "task":
            tasks[node["title"].casefold()].append(node["id"])
    dependencies = []
    for target, names in pending.items():
        for name in names:
            matches = tasks[name.casefold()]
            dependencies.append(dict(source=matches[0] if len(matches) == 1 else name, target=target, kind="FS"))
    return document(nodes, dependencies, warnings=warnings[:250])


def clean_document(raw):
    if (not isinstance(raw, dict) or raw.get("format") != FORMAT or raw.get("version") != 1
            or not isinstance(raw.get("nodes"), list) or not 1 <= len(raw["nodes"]) <= MAX_NODES):
        raise ValueError("Choose a roadmap document with 1 to 12,000 nodes and schema version 1.")
    nodes = {}
    siblings = defaultdict(set)
    warnings = [str(w)[:500] for w in raw.get("warnings", [])[:250]] if isinstance(raw.get("warnings"), list) else []
    counts = Counter()
    for entry in raw["nodes"]:
        if not isinstance(entry, dict) or not isinstance(entry.get("id"), str) or not PORTABLE_ID.fullmatch(entry["id"]):
            raise ValueError("Each roadmap node needs a valid identifier.")
        kind, key, parent = entry.get("type"), entry["id"], entry.get("parent")
        if kind not in ("project", "phase", "task") or key in nodes or parent is not None and not isinstance(parent, str):
            raise ValueError("Invalid node type, parent, or duplicate identifier.")
        model = {"project": PROJECT_FIELDS | PROJECT_EXTRA, "phase": PHASE_FIELDS | PHASE_EXTRA, "task": TASK_FIELDS}[kind]
        item = entry.copy()
        for field in ("status", "priority"):
            if isinstance(item.get(field), str):
                item[field] = item[field].title()
        blocked = item.get("status") == "Blocked"
        if blocked:
            item["status"] = "On Hold"
        try:
            clean = fields(item, model)
            if kind == "task":
                clean["roadmap_blocked"] = int(clean["status"] == "On Hold" and bool(blocked or item.get("roadmap_blocked")))
                clean.update({field: item.get(field, default) for field, default in PLANNING_FIELDS.items()})
                for field in ("scheduled_date", "repeat_until", "repeat_from"):
                    clean[field] = iso(clean[field], field)
                clean["due_time"] = clock(clean["due_time"])
                clean["recurrence_rule"] = normalize_rule(clean["recurrence_rule"] or "Daily") if clean["recurring"] else ""
                clean["daily_priority"] = int(bool(clean["daily_priority"]))
                if clean["due_time"] and not (clean["due_date"] or clean["recurring"]):
                    raise ValueError("A deadline time requires a deadline date.")
            if kind == "project" and not re.fullmatch(r"#[0-9a-fA-F]{6}", clean["color"]):
                raise ValueError("Use a project color in #RRGGBB format.")
        except (ValueError, TypeError) as error:
            raise ValueError(f'{item.get("title") or key}: {error}') from error
        if parent is not None:
            if clean["title"].casefold() in siblings[parent]:
                counts["duplicates"] += 1
                warnings.append(f'Duplicate sibling title: {clean["title"]}. Matching entries are combined.')
            siblings[parent].add(clean["title"].casefold())
        nodes[key] = clean | dict(id=key, type=kind, parent=parent)
    roots = [n for n in nodes.values() if n["type"] == "project"]
    if len(roots) != 1 or roots[0]["parent"] is not None:
        raise ValueError("A roadmap must have one project root.")
    ordered = []
    children = defaultdict(list)
    for node in nodes.values():
        parent = nodes.get(node["parent"])
        if node["type"] == "project":
            continue
        if parent is None or node["type"] == "phase" and parent["type"] != "project":
            raise ValueError(f'Choose a valid parent for {node["title"]}.')
        children[parent["id"]].append(node)

    def visit(node, depth=0):
        if depth > 3:
            raise ValueError("A phase can contain at most three task levels.")
        ordered.append(node)
        kind = node["type"]
        if kind == "task":
            counts["main" if nodes[node["parent"]]["type"] != "task" else "subtasks"] += 1
            if children[node["id"]] and node["recurring"]:
                raise ValueError(f'Repeating task {node["title"]} cannot have children.')
            if not children[node["id"]]:
                counts["completed" if node["status"] == "Completed" else "pending"] += 1
        elif kind == "phase":
            counts["phases"] += 1
        if node["due_date"]:
            counts["deadlines"] += 1
        for child in children[node["id"]]:
            visit(child, depth + (child["type"] == "task"))

    visit(roots[0])
    if len(ordered) != len(nodes):
        raise ValueError("The hierarchy contains a parent cycle.")
    edges = raw.get("dependencies", [])
    if not isinstance(edges, list) or len(edges) > MAX_NODES:
        raise ValueError("Invalid dependency list.")
    for edge in edges:
        if not isinstance(edge, dict) or any(not isinstance(edge.get(k), str) or
                nodes.get(edge[k], {}).get("type") != "task" for k in ("source", "target")):
            raise ValueError("A dependency references a missing or ambiguous task. Edit the dependency in the preview.")
        if edge.get("kind", "FS") not in KINDS or type(edge.get("enforce", False)) is not bool:
            raise ValueError("Invalid dependency type or enforcement setting.")
    validate_edges([(edge["source"], edge["target"]) for edge in edges])
    counts["dependencies"] = len(edges)
    state = canvas_state(raw.get("canvas", {}), PORTABLE_ID)
    return document(ordered, edges, canvas=state), dict(counts), warnings[:500]


def remap_canvas(state, mapping):
    def keys(items):
        return {mapping[k]: v for k, v in items.items() if k in mapping}
    return dict(state, styles=keys(state.get("styles", {})),
                positions={mode: keys(value) for mode, value in state.get("positions", {}).items()},
                collapsed=[mapping[k] for k in state.get("collapsed", []) if k in mapping],
                hidden=[mapping[k] for k in state.get("hidden", []) if k in mapping],
                relations=[dict(source=mapping[e["source"]], target=mapping[e["target"]])
                           for e in state.get("relations", []) if e["source"] in mapping and e["target"] in mapping])


def commit(db, raw, target="standalone", existing=None, allow_repeat=False):
    clean, _, _ = clean_document(raw)
    if target not in ("standalone", "project", "merge") or target == "merge" and existing is None:
        raise ValueError("Choose an import destination.")
    root, *items = clean["nodes"]
    fingerprint = "visual-roadmap:" + sha256(json.dumps(clean, sort_keys=True).encode()).hexdigest()
    with transaction(db):
        if not allow_repeat and target != "merge" and db.conn.execute(
                "SELECT 1 FROM imports WHERE digest=?", (fingerprint,)).fetchone():
            raise ValueError("This roadmap was already imported. Enable intentional copies to import it again.")
        project, view = None, None
        if target == "project":
            project = db._insert("projects", {k: root[k] for k in PROJECT_FIELDS | PROJECT_EXTRA} | {
                "position": db._next_position("projects"), "created_at": db.stamp(), "updated_at": db.stamp()})
        elif target == "merge":
            db.row("projects", existing)
            project = existing
            existing_view = db.conn.execute("SELECT id FROM roadmaps WHERE project_id=? ORDER BY position,id LIMIT 1",
                                            (project,)).fetchone()
            view = existing_view[0] if existing_view else None
        created_view = view is None
        if created_view:
            view = create_view(db, root["title"], project)
            db._update("roadmaps", view, {key: root[key] for key in PHASE_FIELDS if key != "title"})
        mapping = {root["id"]: "root"}
        phases = {}
        tasks = {}
        if target == "merge":
            for phase in db.rows("""SELECT p.* FROM phases p LEFT JOIN roadmaps r ON r.id=p.roadmap_id
                                    WHERE p.project_id=? OR r.project_id=? ORDER BY p.position,p.id""", (project, project)):
                phases.setdefault(phase["title"].casefold(), phase["id"])
            for task in load_tasks(db):
                if task["effective_project_id"] == project and not task["archived"]:
                    tasks.setdefault((task["phase_id"], task["parent_id"], task["title"].casefold()), task["id"])
        membership = {}
        for item in items:
            key = item["title"].casefold()
            if item["type"] == "phase":
                identifier = phases.get(key)
                if identifier is None:
                    identifier = db._insert("phases", {k: item[k] for k in PHASE_FIELDS | PHASE_EXTRA} | {
                        "project_id": project, "roadmap_id": view if project is None else None,
                        "position": db._next_position("phases")})
                    phases[key] = identifier
                mapping[item["id"]] = f"p{identifier}"
                membership[item["id"]] = identifier, None, 0
                continue
            phase_id, parent_id, depth = membership.get(item["parent"], (None, None, 0))
            if depth >= 3:
                raise ValueError("A roadmap supports up to three nested task levels.")
            task_key = phase_id, parent_id, key
            identifier = tasks.get(task_key)
            if identifier is None:
                if parent_id is not None and db.row("tasks", parent_id)["recurring"]:
                    raise ValueError("A repeating task cannot be the parent of imported tasks.")
                record = {k: item[k] for k in (*TASK_FIELDS, *PLANNING_FIELDS, "roadmap_blocked")}
                if record["status"] == "Completed" and not record["completed_on"] and not record["recurring"]:
                    record["completed_on"] = db.today().isoformat()
                identifier = db._insert("tasks", record | dict(
                    phase_id=phase_id, parent_id=parent_id, project_id=project, roadmap_id=view if project is None else None,
                    position=db._next_position("tasks", phase_id, parent_id), created_at=db.stamp(), updated_at=db.stamp()))
                tasks[task_key] = identifier
                if record["status"] == "Completed" and not record["recurring"]:
                    db._record_history(db.row("tasks", identifier), "Completed")
            membership[item["id"]] = phase_id, identifier, depth + 1
            mapping[item["id"]] = f"t{identifier}"
        existing_edges = {(row[0], row[1]) for row in db.conn.execute("SELECT source_id,target_id FROM task_dependencies")}
        additions = {}
        for edge in clean["dependencies"]:
            source, destination = (int(mapping[edge[key]][1:]) for key in ("source", "target"))
            if (source, destination) not in existing_edges:
                additions[source, destination] = edge
        validate_edges(existing_edges | additions.keys())
        for (source, destination), edge in additions.items():
            db.conn.execute("INSERT INTO task_dependencies VALUES (?,?,?,?)",
                            (source, destination, edge.get("kind", "FS"), int(edge.get("enforce", False))))
        db._validate_all_schedules()
        db._recalculate()
        if created_view and raw.get("canvas"):
            state = remap_canvas(clean["canvas"], mapping)
            db._insert("roadmap_canvases", dict(roadmap_id=view, state=json.dumps(state, ensure_ascii=False)))
        if target != "merge":
            db.conn.execute("INSERT OR IGNORE INTO imports VALUES (?)", (fingerprint,))
    return view



def paste(db, identifier, document, parent):
    from .roadmap_views import graph
    clean, _, _ = clean_document(document)
    live = graph(db, identifier)
    destination = next((n for n in live["nodes"] if n["id"] == parent), None)
    if destination is None:
        raise ValueError("Choose a node to paste into.")
    project = live["roadmap"]["project_id"]
    dest = destination["record"]
    root, *nodes = clean["nodes"]
    phase = dest["id"] if destination["type"] == "phase" else dest.get("phase_id")
    parent_id = dest["id"] if destination["type"] == "task" else None
    roadmap = identifier if project is None else None
    mapping = {}
    membership = {root["id"]: (phase, parent_id, roadmap)}
    with transaction(db):
        for node in nodes:
            phase, task_parent, ownership = membership[node["parent"]]
            if node["type"] == "phase":
                if destination["type"] != "project":
                    raise ValueError("Paste phases beneath the project.")
                key = db._insert("phases", {k: node[k] for k in PHASE_FIELDS | PHASE_EXTRA} | {
                    "project_id": project, "roadmap_id": roadmap, "position": db._next_position("phases")})
                membership[node["id"]] = key, None, roadmap
                mapping[node["id"]] = f"p{key}"
                continue
            db._ancestor_depth(phase, task_parent)
            phase_row = db.row("phases", phase) if phase else None
            if phase_row:
                ownership = phase_row["roadmap_id"]
            parent_row = db.row("tasks", task_parent) if task_parent else None
            if parent_row:
                ownership = parent_row["roadmap_id"]
            record = {k: node[k] for k in TASK_FIELDS | PLANNING_FIELDS}
            record.update(status="Not Started", completed_on="", actual_on="", actual_minutes=0)
            key = db._insert("tasks", record | dict(phase_id=phase, parent_id=task_parent,
                roadmap_id=ownership, project_id=project, position=db._next_position("tasks", phase, task_parent),
                created_at=db.stamp(), updated_at=db.stamp()))
            membership[node["id"]] = phase, key, ownership
            mapping[node["id"]] = f"t{key}"
        for edge in clean["dependencies"]:
            db.conn.execute("INSERT INTO task_dependencies VALUES (?,?,?,?)",
                            (int(mapping[edge["source"]][1:]), int(mapping[edge["target"]][1:]),
                             edge.get("kind", "FS"), int(edge.get("enforce", False))))
        db._validate_all_schedules()
        db._recalculate()
    return mapping
