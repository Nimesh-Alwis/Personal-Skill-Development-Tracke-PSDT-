"""Convert task leaves and daily occurrences into consistent progress metrics."""

from collections import Counter, defaultdict
from datetime import date

from .store import DAY, iso, schedule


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


def report(store, first="", last=""):
    includes = date_range(first, last)
    today = store.today().isoformat()
    settings = store.settings()
    phases, tasks = store.tree()
    phase_by_id = {phase["id"]: phase for phase in phases}
    completions = store._completion_dates()
    parents = {task["parent_id"] for task in tasks}
    minutes_by_task = Counter()
    seconds_by_day, seconds_by_category = Counter(), Counter()

    for entry in store.rows("SELECT * FROM study_sessions"):
        minutes_by_task[entry["task_id"]] += entry["seconds"]
        if includes(entry["day"]):
            seconds_by_day[entry["day"]] += entry["seconds"]
            seconds_by_category[entry["category"]] += entry["seconds"]
    for task in tasks:
        seconds = task["actual_minutes"] * 60
        if seconds and includes(task["actual_on"]):
            seconds_by_day[task["actual_on"]] += seconds
            seconds_by_category[phase_by_id[task["phase_id"]]["title"]] += seconds

    units = []
    for task in tasks:
        phase = phase_by_id[task["phase_id"]]
        shared = dict(id=task["id"], title=task["title"], phase_id=phase["id"], phase=phase["title"],
                      priority=task["priority"])
        completed_dates = completions[task["id"]]
        occurrence_days = set(completed_dates)
        if task["recurring"]:
            first_day, last_day = schedule(task, phase, settings)
            start = date.fromisoformat(first_day)
            occurrence_days.update(
                (start + index * DAY).isoformat()
                for index in range((date.fromisoformat(last_day) - start).days + 1)
            )
        for day in sorted(occurrence_days):
            done = completed_dates.get(day, "")
            units.append(dict(shared, day=day, start=day, due=day, completed_on=done,
                              status="Completed" if done else "Not Started"))
        if not task["recurring"] and task["id"] not in parents:
            units.append(dict(
                shared, day="", start=task["start_date"], due=task["due_date"],
                completed_on=task["completed_on"], status=task["status"],
            ))

    totals = Counter()
    by_phase = defaultdict(Counter)
    completed_by_day, planned_by_day = Counter(), Counter()
    today_tasks, recently_completed, upcoming = [], [], []
    for unit in units:
        due, done = unit["due"], unit["completed_on"]
        if includes(due):
            for counts in (totals, by_phase[unit["phase_id"]]):
                counts["total"] += 1
                counts[unit["status"]] += 1
                if unit["status"] != "Completed" and due and due < today:
                    counts["overdue"] += 1
            if due:
                planned_by_day[due] += 1
        if done and includes(done):
            completed_by_day[done] += 1
            recently_completed.append(unit)
        if due == today or unit["start"] == today:
            today_tasks.append(unit)
        if due and due >= today and unit["status"] != "Completed":
            upcoming.append(unit)

    active = [phase for phase in phases if phase["start_date"] and phase["start_date"] <= today
              and (not phase["due_date"] or today <= phase["due_date"])]
    return dict(
        totals=totals, by_phase=by_phase, phases=phases, completed_by_day=completed_by_day,
        planned_by_day=planned_by_day, seconds_by_day=seconds_by_day,
        seconds_by_category=seconds_by_category, timer_seconds_by_task=minutes_by_task,
        today_tasks=today_tasks, recent=sorted(recently_completed, key=lambda u: u["completed_on"], reverse=True),
        upcoming=sorted(upcoming, key=lambda u: u["due"]),
        days_remaining=max(0, (date.fromisoformat(settings["roadmap_deadline"]) - store.today()).days + 1),
        current_phase=" · ".join(phase["title"] for phase in active) or "No phase scheduled today",
    )


def weekly(counts):
    result = Counter()
    for day, count in counts.items():
        parsed = date.fromisoformat(day)
        result[(parsed - parsed.weekday() * DAY).isoformat()] += count
    return result
