"""Task projections for calendars, planning views and progress reports."""
from collections import defaultdict
from datetime import date

from .planning import countdown, deadline_rules, occurrence_dates
from .store import DAY, schedule
from .visibility import hidden_ids

SORTS = ("Deadline", "Priority", "Created", "Completion", "Category", "Status", "Alphabetical", "Manual", "Project", "Estimate")


def load_tasks(store):
    return store.rows("""
        SELECT t.*,p.title AS phase,c.title AS category,c.color AS category_color,c.icon AS category_icon,
               r.title AS roadmap,j.title AS project,j.id AS effective_project_id,
               t.status<>'Completed' AND (t.roadmap_blocked OR EXISTS(
                   SELECT 1 FROM task_dependencies d JOIN tasks source ON source.id=d.source_id
                   WHERE d.target_id=t.id AND ((substr(d.kind,1,1)='F' AND source.status<>'Completed')
                       OR (substr(d.kind,1,1)='S' AND source.status NOT IN ('In Progress','Completed'))))) AS blocked
        FROM tasks t LEFT JOIN phases p ON p.id=t.phase_id
        LEFT JOIN categories c ON c.id=t.category_id LEFT JOIN roadmaps r ON r.id=t.roadmap_id
        LEFT JOIN projects j ON j.id=COALESCE(t.project_id,p.project_id,r.project_id,
            (SELECT min(e.project_id) FROM effective_projects e WHERE e.task_id=t.id)) ORDER BY t.position,t.id
    """)


def instances(store, first="", last="", *, leaves=False, history=False, templates=False, include_muted=False):
    phases = {p["id"]: p for p in store.rows("SELECT * FROM phases")}
    rows = load_tasks(store)
    parents = {task["parent_id"] for task in rows}
    done = store._completion_dates()
    edits = store.occurrence_edits()
    settings = store.settings()
    today = store.today()
    first_open = date.fromisoformat(first) if first else today
    last_open = date.fromisoformat(last) if last else today
    max_open = last or (max(today, first_open) + 34 * DAY).isoformat()
    min_open = first or (last_open - 34 * DAY).isoformat()
    hidden = hidden_ids(store) if not history and not include_muted else set()
    for task in rows:
        if task["id"] in hidden or task["archived"] and not history:
            continue
        if task["recurring"] and not templates or history and done[task["id"]]:
            start, end = schedule(task, phases.get(task["phase_id"]), settings)
            keys = set(done[task["id"]]) | set(edits[task["id"]])
            if task["recurring"] and not templates:
                keys.update(occurrence_dates(task, start, end, first or (min_open if not end else ""),
                                             last or (max_open if not end else "")))
            for day in sorted(keys):
                completed = done[task["id"]].get(day, "")
                edit = edits[task["id"]].get(day, {})
                if edit.get("cancelled") and not (history and completed):
                    continue
                yield task | dict(
                    occurrence=day, title=edit.get("title") or task["title"],
                    start_date=edit.get("scheduled_date") or edit.get("due_date") or day,
                    scheduled_date=edit.get("scheduled_date") or edit.get("due_date") or day,
                    due_date=edit.get("due_date") or day, due_time=edit.get("due_time") or task["due_time"],
                    status="Completed" if completed else "Not Started", completed_on=completed,
                    blocked=int(bool(task["blocked"]) and not completed),
                )
        if (not task["recurring"] or templates) and (not leaves or task["id"] not in parents):
            yield task | {"occurrence": ""}


def associated(row, day):
    return day in (row["scheduled_date"], row["due_date"], row["start_date"])


def deadlines(store):
    now = store.now()
    rules = deadline_rules(store.settings()["deadline_rules"])
    return lambda task: countdown(task["due_date"], task["due_time"], task["status"], now, rules)


def sort_tasks(rows, order="Deadline"):
    priority = {name: index for index, name in enumerate(("Critical", "High", "Medium", "Low"))}
    keys = {
        "Deadline": lambda r: (r["due_date"] or "9999", r["due_time"] or "23:59"),
        "Priority": lambda r: priority[r["priority"]],
        "Created": lambda r: r["created_at"],
        "Completion": lambda r: r["completed_on"],
        "Category": lambda r: (r["category"] or "").casefold(),
        "Status": lambda r: r["status"],
        "Alphabetical": lambda r: r["title"].casefold(),
        "Manual": lambda r: r["position"],
        "Project": lambda r: (r["project"] or "").casefold(),
        "Estimate": lambda r: r["estimate_minutes"],
    }
    return sorted(rows, key=keys[order], reverse=order in ("Created", "Completion"))


def task_lists(store, day=None):
    selected = day or store.today().isoformat()
    paint = deadlines(store)
    all_rows = list(instances(store))
    active = [r for r in all_rows if r["status"] != "Completed"]
    overdue = [r for r in active if paint(r).state == "overdue"]
    scheduled = [r for r in all_rows if associated(r, selected)]
    if day and abs((date.fromisoformat(day) - store.today()).days) > 34:
        scheduled = [r for r in instances(store, day, day) if associated(r, day)]
    opened = {row["id"] for row in scheduled}
    high = [r for r in instances(store, templates=True) if r["id"] not in opened and not r["recurring"]
            and r["status"] != "Completed" and (r["priority"] in ("Critical", "High") or r["daily_priority"])]
    upcoming = [r for r in active if r["due_date"] and paint(r).state not in ("overdue", "today")]
    critical = [r for r in active if r["due_date"] and paint(r).state != "overdue"
                and (r["priority"] == "Critical" or paint(r).state in ("today", "urgent"))]
    return {
        "Today": sort_tasks(scheduled), "Due today": sort_tasks(r for r in active if r["due_date"] == selected),
        "Upcoming": sort_tasks(upcoming), "Overdue": sort_tasks(overdue), "Critical": sort_tasks(critical),
        "Active": sort_tasks(r for r in instances(store, templates=True) if r["status"] != "Completed"),
        "Recurring": sort_tasks(r for r in scheduled if r["occurrence"]),
        "High priority": sort_tasks(high, "Priority"),
    }


def calendar_items(store, first, last):
    buckets = defaultdict(list)
    for task in instances(store, first, last):
        for day in {task["start_date"], task["scheduled_date"], task["due_date"]}:
            if day and first <= day <= last:
                buckets[day].append(task)
    return {day: sort_tasks(rows) for day, rows in buckets.items()}


def matches(task, *, query="", category=None, project=None, roadmap=None, phase=None, status="", priority="",
            first="", last="", condition="", now=None):
    if category is not None and task["category_id"] != category:
        return False
    if project is not None and task.get("effective_project_id", task["project_id"]) != project:
        return False
    if roadmap is not None and task["roadmap_id"] != roadmap:
        return False
    if phase is not None and task["phase_id"] != phase:
        return False
    if status and task["status"] != status or priority and task["priority"] != priority:
        return False
    due = task["due_date"]
    if first or last:
        if not due or first and due < first or last and due > last:
            return False
    if query and query.casefold() not in " ".join(str(task.get(key) or "") for key in (
        "title", "description", "category", "project", "roadmap", "tags", "notes", "resources"
    )).casefold():
        return False
    if condition == "Tomorrow":
        return due == (now.date() + DAY).isoformat()
    if condition == "Next week":
        start = now.date() + (7 - now.weekday()) * DAY
        return start.isoformat() <= due <= (start + 6 * DAY).isoformat()
    if condition == "Standalone":
        return task.get("effective_project_id", task["project_id"]) is None
    if condition == "Project-related":
        return task.get("effective_project_id", task["project_id"]) is not None
    if condition == "High priority":
        return task["priority"] in ("Critical", "High")
    if condition == "Recurring":
        return bool(task["recurring"])
    if condition == "No deadline":
        return not due
    if condition == "Due today":
        return due == now.date().isoformat()
    if condition == "This week":
        monday = now.date() - now.weekday() * DAY
        return monday.isoformat() <= due <= (monday + 6 * DAY).isoformat()
    if condition == "Next 7 days":
        return now.date().isoformat() <= due <= (now.date() + 6 * DAY).isoformat()
    if condition == "Overdue":
        return countdown(due, task["due_time"], task["status"], now).state == "overdue"
    return True
