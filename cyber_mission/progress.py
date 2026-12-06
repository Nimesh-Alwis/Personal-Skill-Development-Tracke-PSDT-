"""Convert task leaves and daily occurrences into consistent progress metrics."""

from collections import Counter, defaultdict
from datetime import date

from .store import DAY, iso
from .agenda import deadlines, instances
from .visibility import hidden_ids, hidden_phase_ids, active_projects


def percent(completed, total):
    return 100 * completed / total if total else 0


def date_range(first, last):
    iso(first, "From")
    iso(last, "To")
    if first and last and first > last:
        raise ValueError("The end of the filter must be on or after its start.")
    return lambda day: (not first and not last) or bool(
        day and (not first or first <= day) and (not last or day <= last)
    )


def report(store, first="", last="", *, active=False, retain_recorded_time=False, project=None, category=None):
    includes = date_range(first, last)
    today = store.today().isoformat()
    settings = store.settings()
    phases, tasks = store.tree()
    phase_by_id = {phase["id"]: phase for phase in phases}
    if active:
        hidden_phases = hidden_phase_ids(store)
        phases = [p for p in phases if p["id"] not in hidden_phases]
    categories = {row["id"]: row["title"] for row in store.rows("SELECT * FROM categories")}
    minutes_by_task = Counter()
    seconds_by_day, seconds_by_category = Counter(), Counter()
    estimated = 0
    hidden = hidden_ids(store) if active else set()
    visible_projects = {row["id"] for row in active_projects(store)}
    effective = {row["id"]: row for row in instances(store, templates=True, history=True) if not row["occurrence"]}
    for entry in store.rows("SELECT * FROM study_sessions"):
        if entry["kind"] == "Break":
            continue
        minutes_by_task[entry["task_id"]] += entry["seconds"]
        if (active and not retain_recorded_time
                and (entry["task_id"] in hidden or entry["project_id"] and entry["project_id"] not in visible_projects)):
            continue
        if project is not None and entry["project_id"] != project:
            continue
        if category is not None and effective.get(entry["task_id"],{}).get("category_id") != category:
            continue
        if includes(entry["day"]):
            seconds_by_day[entry["day"]] += entry["seconds"]
            seconds_by_category[entry["category"]] += entry["seconds"]
    for task in tasks:
        seconds = task["actual_minutes"] * 60
        if active and not retain_recorded_time and task["id"] in hidden:
            continue
        if project is not None and effective.get(task["id"],{}).get("effective_project_id") != project:
            continue
        if category is not None and task["category_id"] != category:
            continue
        if seconds and includes(task["actual_on"]):
            seconds_by_day[task["actual_on"]] += seconds
            name = categories.get(task["category_id"]) or phase_by_id.get(task["phase_id"], {}).get(
                "title", "General study"
            )
            seconds_by_category[name] += seconds

    paint = deadlines(store)
    units = [
        row | dict(day=row["occurrence"], due=row["due_date"], start=row["start_date"])
        for row in instances(store, first, last, leaves=True, history=True)
        if row["id"] not in hidden and (not active or not row["archived"])
        and (project is None or row["effective_project_id"] == project)
        and (category is None or row["category_id"] == category)
    ]
    totals = Counter()
    by_phase = defaultdict(Counter)
    breakdown = {kind: defaultdict(Counter) for kind in ("category", "project", "roadmap")}
    timely = dated = elapsed = durations = repeats = repeated_done = 0
    recorded = {(row["task_id"], row["occurrence_date"]): row for row in store.rows(
        "SELECT * FROM completion_history WHERE event='Completed' ORDER BY id"
    )}
    completed_by_day, planned_by_day = Counter(), Counter()
    today_tasks, recently_completed, upcoming = [], [], []
    for unit in units:
        due, done = unit["due"], unit["completed_on"]
        if includes(due):
            estimated += unit["estimate_minutes"]
            groups = [totals, by_phase[unit["phase_id"]]]
            for kind, bucket in breakdown.items():
                groups.append(bucket[unit[kind] or "Unassigned"])
            for counts in groups:
                counts["total"] += 1
                counts[unit["status"]] += 1
                if not unit["archived"] and paint(unit).state == "overdue":
                    counts["overdue"] += 1
            if due:
                planned_by_day[due] += 1
        if unit["occurrence"] and due <= today and includes(due):
            repeats += 1
            repeated_done += bool(done)
        if done and includes(done):
            record = recorded.get((unit["id"], unit["occurrence"]), {})
            deadline_date = record.get("due_date") or due
            if deadline_date:
                dated += 1
                hour = record.get("due_time", "")
                timestamp = record.get("recorded_at", "")
                timely += (timestamp[11:16] <= hour if done == deadline_date and hour and len(timestamp) > 10
                           else done <= deadline_date)
            if unit["created_at"] and done >= unit["created_at"][:10]:
                durations += 1
                elapsed += (date.fromisoformat(done) - date.fromisoformat(unit["created_at"][:10])).days
            completed_by_day[done] += 1
            recently_completed.append(unit)
        if not unit["archived"] and today in (due, unit["start"], unit["scheduled_date"]):
            today_tasks.append(unit)
        if not unit["archived"] and due and due >= today and unit["status"] != "Completed":
            upcoming.append(unit)

    active_phases = [phase for phase in phases if (not active or by_phase[phase["id"]]["total"])
              and phase["start_date"] and phase["start_date"] <= today
              and (not phase["due_date"] or today <= phase["due_date"])]
    return dict(
        breakdown=breakdown, on_time=(timely, dated), average_days=elapsed / durations if durations else None,
        repeats=(repeated_done, repeats), estimated_minutes=estimated,
        totals=totals, units=units, by_phase=by_phase, phases=phases, completed_by_day=completed_by_day,
        planned_by_day=planned_by_day, seconds_by_day=seconds_by_day,
        seconds_by_category=seconds_by_category, timer_seconds_by_task=minutes_by_task,
        today_tasks=today_tasks, recent=sorted(recently_completed, key=lambda u: u["completed_on"], reverse=True),
        upcoming=sorted(upcoming, key=lambda u: u["due"]),
        days_remaining=max(0, (date.fromisoformat(settings["roadmap_deadline"]) - store.today()).days + 1),
        current_phase=" · ".join(phase["title"] for phase in active_phases) or "No phase scheduled today",
    )


def weekly(counts):
    result = Counter()
    for day, count in counts.items():
        parsed = date.fromisoformat(day)
        result[(parsed - parsed.weekday() * DAY).isoformat()] += count
    return result
