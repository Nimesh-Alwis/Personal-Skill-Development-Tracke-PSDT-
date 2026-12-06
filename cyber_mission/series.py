"""Split a recurring series at an occurrence while retaining its history."""
from datetime import date

from .planning import clock, normalize_rule, occurrence_dates
from .store import DAY, iso, schedule


def split_series(store, identifier, day, values):
    day = iso(day, "First changed occurrence", required=True)
    with store.conn:
        store.conn.execute("BEGIN IMMEDIATE")
        task = store.row("tasks", identifier)
        phase = store.row("phases", task["phase_id"]) if task["phase_id"] else None
        first, last = schedule(task, phase, store.settings())
        if not task["recurring"] or day <= first:
            raise ValueError("To change the first occurrence, edit the entire series.")
        if not any(occurrence_dates(task, first, last, day, day)):
            raise ValueError("Choose a scheduled occurrence to start the new series.")
        title = values["title"].strip()
        if not title:
            raise ValueError("Enter a task title.")
        finish = iso(values.get("repeat_until", last), "Repeat until")
        if finish and finish < day:
            raise ValueError("The series end must follow its first changed date.")
        rule = normalize_rule(values.get("recurrence_rule") or task["recurrence_rule"] or "Daily")
        record = {key: value for key, value in task.items() if key != "id"}
        record.update(title=title, start_date=day, repeat_from="", repeat_until=finish, recurrence_rule=rule,
                      due_time=clock(values.get("due_time", task["due_time"])),
                      due_date=max(day, task["due_date"]) if task["due_date"] else "",
                      scheduled_date="", status="Not Started", completed_on="", actual_on="", actual_minutes=0,
                      position=store._next_position("tasks",task["phase_id"],task["parent_id"]),
                      created_at=store.stamp(), updated_at=store.stamp())
        target = store._insert("tasks", record)
        store._update("tasks", identifier, {
            "repeat_until": (date.fromisoformat(day) - DAY).isoformat(), "updated_at":store.stamp()
        })
        for table in ("recurring_completions", "occurrence_edits", "completion_history", "day_order"):
            store.conn.execute(f"UPDATE {table} SET task_id=? WHERE task_id=? AND occurrence_date>=?",
                               (target, identifier, day))
        for reminder in store.rows("SELECT * FROM reminders WHERE task_id=?",(identifier,)):
            if reminder["days_before"] is None:
                if reminder["at"][:10] >= day:
                    store._update("reminders", reminder["id"], {"task_id":target})
            else:
                new_reminder = store._insert("reminders", {
                    "task_id":target,"days_before":reminder["days_before"],"at":reminder["at"],"clock":reminder["clock"],
                })
                store.conn.execute(
                    "UPDATE notifications SET reminder_id=? WHERE reminder_id=? AND occurrence_date>=?",
                    (new_reminder, reminder["id"], day),
                )
        store._validate_all_schedules()
        store._recalculate()
        return target
