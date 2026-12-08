"""Visual roadmap views over the existing project, phase, and task records."""
from collections import defaultdict, deque
from contextlib import contextmanager
import json
import re

from .agenda import deadlines, load_tasks
from .store import PHASE_FIELDS, fields

KINDS = ("FS", "SS", "FF", "SF")
MODES = ("tree", "horizontal", "mind", "flow")
NODE_ID = re.compile(r"(?:root|[pt][1-9][0-9]*)")
SHAPES = ("rounded", "rectangle", "circle", "diamond", "pill", "note")


@contextmanager
def transaction(db):
    with db.conn:
        db.conn.execute("BEGIN IMMEDIATE")
        yield


def library(db):
    return db.rows("""SELECT r.*, COALESCE(c.archived,0) AS archived,
        COALESCE(p.is_muted,0) AS muted, COALESCE(p.archived,0) AS project_archived,
        COALESCE(p.title,r.title) AS project_title
        FROM roadmaps r LEFT JOIN roadmap_canvases c ON c.roadmap_id=r.id
        LEFT JOIN projects p ON p.id=r.project_id ORDER BY r.position,r.id""")


def create_view(db, title, project_id=None):
    if project_id is not None:
        project = db.row("projects", project_id)
        title = title.strip() or project["title"]
    record = fields({"title": title}, PHASE_FIELDS)
    return db._insert("roadmaps", record | {
        "project_id": project_id, "position": db._next_position("roadmaps"),
    })


def load_canvas(db, identifier):
    row = db.conn.execute("SELECT * FROM roadmap_canvases WHERE roadmap_id=?", (identifier,)).fetchone()
    return (json.loads(row["state"]), row["revision"]) if row else ({}, 0)


def number(value, low, high):
    return type(value) in (int, float) and low <= value <= high


def canvas_state(raw, id_pattern=NODE_ID):
    if not isinstance(raw, dict):
        raise ValueError("Invalid roadmap canvas.")
    def key(value):
        return isinstance(value, str) and id_pattern.fullmatch(value) is not None

    def settings(name, allowed):
        value = raw.get(name, {})
        if not isinstance(value, dict) or any(k not in allowed or not allowed[k](v) for k, v in value.items()):
            raise ValueError(f"Invalid canvas {name}.")
        return value

    def point(value):
        return isinstance(value, dict) and set(value) == {"x", "y"} and all(number(v, -1e7, 1e7) for v in value.values())

    def id_list(value):
        return isinstance(value, list) and len(value) <= 15000 and all(key(v) for v in value)

    state = settings("preferences", {
        "layout": lambda v: v in MODES, "grid": lambda v: type(v) is bool,
        "snap": lambda v: type(v) is bool, "minimap": lambda v: type(v) is bool,
        "compact": lambda v: type(v) is bool, "wheelZoom": lambda v: type(v) is bool,
        "inspector": lambda v: type(v) is bool, "library": lambda v: type(v) is bool,
        "outline": lambda v: type(v) is bool, "arrow": lambda v: v in ("curve", "straight"),
        "inspectorWidth": lambda v: number(v, 220, 560),
        "gapX": lambda v: number(v, 20, 300), "gapY": lambda v: number(v, 20, 300),
    })
    positions = raw.get("positions", {})
    if not isinstance(positions, dict) or any(
        mode not in MODES or not isinstance(items, dict) or len(items) > 15000 or
        any(not key(k) or not point(v) for k, v in items.items()) for mode, items in positions.items()
    ):
        raise ValueError("Invalid canvas positions.")
    styles = raw.get("styles", {})
    checks = {
        "width": lambda v: number(v, 140, 720), "height": lambda v: number(v, 72, 480),
        "locked": lambda v: type(v) is bool, "shape": lambda v: v in SHAPES,
        "icon": lambda v: isinstance(v, str) and len(v) <= 16,
        "color": lambda v: isinstance(v, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", v),
    }
    if not isinstance(styles, dict) or len(styles) > 15000 or any(
        not key(k) or not isinstance(style, dict) or any(field not in checks or not checks[field](v)
                                                       for field, v in style.items()) for k, style in styles.items()
    ):
        raise ValueError("Invalid node appearance.")
    viewport = settings("viewport", {"x": lambda v: number(v, -1e8, 1e8),
                                    "y": lambda v: number(v, -1e8, 1e8), "zoom": lambda v: number(v, .06, 3)})
    collapsed, hidden = raw.get("collapsed", []), raw.get("hidden", [])
    edges = raw.get("relations", [])
    if not id_list(collapsed) or not id_list(hidden) or not isinstance(edges, list) or len(edges) > 15000 or any(
        not isinstance(e, dict) or set(e) != {"source", "target"} or not key(e["source"])
        or not key(e["target"]) or e["source"] == e["target"] for e in edges
    ):
        raise ValueError("Invalid canvas branches or connections.")
    return dict(preferences=state, positions=positions, styles=styles, viewport=viewport,
                collapsed=collapsed, hidden=hidden, relations=edges)


def save_canvas(db, identifier, state, revision):
    clean = canvas_state(state)
    with transaction(db):
        db.row("roadmaps", identifier)
        _, actual = load_canvas(db, identifier)
        if revision != actual:
            raise ValueError("This canvas changed in another view. Reopen it before saving.")
        db.conn.execute("""INSERT INTO roadmap_canvases(roadmap_id,state,revision) VALUES(?,?,?)
            ON CONFLICT(roadmap_id) DO UPDATE SET state=excluded.state,revision=excluded.revision""",
                        (identifier, json.dumps(clean, ensure_ascii=False), actual + 1))
    return actual + 1


def graph(db, identifier):
    roadmap = db.row("roadmaps", identifier)
    project_id = roadmap["project_id"]
    project = db.row("projects", project_id) if project_id is not None else None
    phases = db.rows("""SELECT DISTINCT p.* FROM phases p LEFT JOIN roadmaps r ON r.id=p.roadmap_id
        WHERE p.roadmap_id=? OR (? IS NOT NULL AND (p.project_id=? OR r.project_id=?))
        ORDER BY p.position,p.id""", (identifier, project_id, project_id, project_id))
    phase_ids = {phase["id"] for phase in phases}
    tasks = [row for row in load_tasks(db) if not row["archived"] and (
        project_id is not None and row["effective_project_id"] == project_id
        or row["roadmap_id"] == identifier or row["phase_id"] in phase_ids)]
    task_ids = {row["id"] for row in tasks}
    work = {row["task_id"]: row["seconds"] for row in db.rows(
        "SELECT task_id,SUM(seconds) AS seconds FROM study_sessions WHERE kind='Work' GROUP BY task_id")}
    project_only = db.conn.execute("""SELECT COALESCE(SUM(seconds),0) FROM study_sessions
        WHERE project_id=? AND task_id IS NULL AND kind='Work'""", (project_id,)).fetchone()[0]
    paint = deadlines(db)
    nodes = [{"id": "root", "type": "project", "parent": None,
              "record": (project or roadmap) | {"effective_project_id": project_id}, "seconds": project_only}]
    nodes.extend({"id": f"p{row['id']}", "type": "phase", "parent": "root", "ordinal": index,
                  "record": row | {"effective_project_id": project_id}, "seconds": 0}
                 for index, row in enumerate(phases, 1))
    for row in tasks:
        parent = (f"t{row['parent_id']}" if row["parent_id"] in task_ids else
                  f"p{row['phase_id']}" if row["phase_id"] in phase_ids else "root")
        nodes.append({"id": f"t{row['id']}", "type": "task", "parent": parent,
                      "record": row | {"occurrence": ""}, "seconds": work.get(row["id"], 0) + 60 * row["actual_minutes"]})
    dependencies = []
    for edge in db.rows("SELECT * FROM task_dependencies ORDER BY source_id,target_id"):
        source, target = edge["source_id"], edge["target_id"]
        if source in task_ids and target in task_ids:
            dependencies.append(dict(source=f"t{source}", target=f"t{target}", kind=edge["kind"], enforce=bool(edge["enforce"])))
    children = defaultdict(list)
    for node in nodes:
        row = node["record"]
        node["deadline"] = vars(paint({"due_date": row["due_date"], "due_time": row.get("due_time", ""),
                                       "status": row.get("status", "")}))
        node["blocked"] = bool(row.get("blocked"))
        children[node["parent"]].append(node)

    def summarize(node, depth):
        branch = children[node["id"]]
        leaf = not branch and node["type"] == "task"
        for child in branch:
            summarize(child, depth + 1)
        total = 1 if leaf else sum(child["total"] for child in branch)
        completed = int(node["record"]["status"] == "Completed") if leaf else sum(child["completed"] for child in branch)
        node.update(depth=depth, total=total, completed=completed, children_count=len(branch),
                    seconds=node["seconds"] + sum(child["seconds"] for child in branch))

    summarize(nodes[0], 0)
    state, revision = load_canvas(db, identifier)
    return dict(roadmap=roadmap, nodes=nodes, dependencies=dependencies, state=state, revision=revision)


def prerequisite_met(status, kind):
    return status == "Completed" if kind[0] == "F" else status in ("In Progress", "Completed")


def validate_edges(edges):
    outgoing = defaultdict(list)
    incoming = defaultdict(int)
    seen = set()
    for source, target in edges:
        if source == target:
            raise ValueError("A task cannot depend on itself.")
        if (source, target) in seen:
            raise ValueError("Duplicate dependency.")
        seen.add((source, target))
        outgoing[source].append(target)
        incoming[source] += 0
        incoming[target] += 1
    queue = deque(key for key, count in incoming.items() if not count)
    while queue:
        for target in outgoing[queue.popleft()]:
            incoming[target] -= 1
            if not incoming[target]:
                queue.append(target)
    if any(incoming.values()):
        raise ValueError("These dependencies would create a cycle.")


def set_dependency(db, identifier, source, target, kind="FS", enforce=False, remove=False,
                   expected=None):
    if kind not in KINDS or type(enforce) is not bool or not all(
        isinstance(key, str) and re.fullmatch(r"t[1-9][0-9]*", key) for key in (source, target)
    ):
        raise ValueError("Choose two tasks and a dependency type.")
    visible = {node["id"] for node in graph(db, identifier)["nodes"]}
    if source not in visible or target not in visible:
        raise ValueError("Both tasks must belong to this roadmap.")
    pair = int(source[1:]), int(target[1:])
    with transaction(db):
        current = db.conn.execute("SELECT kind,enforce FROM task_dependencies WHERE source_id=? AND target_id=?", pair).fetchone()
        before = dict(kind=current[0], enforce=bool(current[1])) if current else None
        if expected is not None and before != expected.get("value"):
            raise ValueError("This dependency changed since the action was recorded.")
        if remove:
            db.conn.execute("DELETE FROM task_dependencies WHERE source_id=? AND target_id=?", pair)
        else:
            edges = [(row[0], row[1]) for row in db.conn.execute("SELECT source_id,target_id FROM task_dependencies")]
            if not current:
                validate_edges([*edges, pair])
            db.conn.execute("""INSERT INTO task_dependencies VALUES (?,?,?,?)
                ON CONFLICT(source_id,target_id) DO UPDATE SET kind=excluded.kind,enforce=excluded.enforce""",
                            (*pair, kind, int(enforce)))
    return before


def require_dependencies(db, identifiers, *, start_only=False):
    if not identifiers:
        return
    targets = set(identifiers)
    for edge in db.rows("""SELECT d.*,s.status AS source_status,s.title AS source_title,t.title AS target_title
        FROM task_dependencies d JOIN tasks s ON s.id=d.source_id JOIN tasks t ON t.id=d.target_id WHERE d.enforce"""):
        if edge["target_id"] not in targets or (start_only and edge["kind"][1] != "S"):
            continue
        # A branch may be completed in one operation, including its prerequisites.
        if edge["source_id"] in targets and not start_only:
            continue
        if not prerequisite_met(edge["source_status"], edge["kind"]):
            raise ValueError(f'{edge["target_title"]} is blocked by {edge["source_title"]}.')


def phase_reorder(db, identifier, offset, view):
    phases = [node["record"]["id"] for node in graph(db, view)["nodes"] if node["type"] == "phase"]
    index = phases.index(identifier)
    other = index + offset
    if offset in (-1, 1) and 0 <= other < len(phases):
        phases[index], phases[other] = phases[other], phases[index]
        with transaction(db):
            db.conn.executemany("UPDATE phases SET position=? WHERE id=?", enumerate(phases))



def capture_creation(db, identifiers):
    tasks = {int(key[1:]) for key in identifiers if key.startswith("t")}
    phases = {int(key[1:]) for key in identifiers if key.startswith("p")}
    return {
        "tasks": [row for row in db.rows("SELECT * FROM tasks ORDER BY id") if row["id"] in tasks],
        "phases": [row for row in db.rows("SELECT * FROM phases ORDER BY id") if row["id"] in phases],
        "edges": [row for row in db.rows("SELECT * FROM task_dependencies ORDER BY source_id,target_id")
                  if row["source_id"] in tasks and row["target_id"] in tasks],
    }


def replay_creation(db, creation, redo):
    tasks = {row["id"] for row in creation["tasks"]}
    phases = {row["id"] for row in creation["phases"]}
    with transaction(db):
        if redo:
            for row in creation["phases"]:
                db._insert("phases", row)
            for row in creation["tasks"]:
                db._insert("tasks", row)
            for edge in creation["edges"]:
                db._insert("task_dependencies", edge)
        else:
            for table in ("tasks", "phases"):
                for row in creation[table]:
                    actual = db.row(table, row["id"])
                    if any(actual[key] != value for key, value in row.items() if key != "updated_at"):
                        raise ValueError("A created item has changed. The creation cannot be undone safely.")
            for row in db.rows("SELECT id,phase_id,parent_id FROM tasks"):
                if row["id"] not in tasks and (row["phase_id"] in phases or row["parent_id"] in tasks):
                    raise ValueError("A created item now has other tasks attached.")
            for table in ("study_sessions", "journal", "planned_study", "reminders", "completion_history",
                          "recurring_completions", "occurrence_edits", "day_order", "timer_checkpoint"):
                if any(row[0] in tasks for row in db.conn.execute(f"SELECT task_id FROM {table} WHERE task_id IS NOT NULL")):
                    raise ValueError("A created task has related activity. The creation cannot be undone safely.")
            edges = [row for row in db.rows("SELECT * FROM task_dependencies ORDER BY source_id,target_id")
                     if row["source_id"] in tasks or row["target_id"] in tasks]
            if edges != creation["edges"]:
                raise ValueError("A created task has new or changed dependencies.")
            db.conn.executemany("DELETE FROM tasks WHERE id=?", ((row,) for row in tasks))
            db.conn.executemany("DELETE FROM phases WHERE id=?", ((row,) for row in phases))
        db._validate_all_schedules()
        db._recalculate()
