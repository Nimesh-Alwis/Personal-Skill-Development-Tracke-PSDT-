"""Persistent local reminders, notification delivery, and snoozing."""
from datetime import datetime, time, timedelta

from .agenda import instances
from .planning import clock
from .visibility import quiet_hours


def parse_reminders(text):
    parsed = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if "@" in line:
            left, right = (field.strip() for field in line.split("@", 1))
            if not left.isdecimal() or not 0 <= int(left) <= 365:
                raise ValueError("Reminder offsets must be from 0 to 365 days.")
            parsed.append((int(left), "", clock(right or "09:00")))
        else:
            try:
                day, hour = line.split()
                value = datetime.fromisoformat(f"{day}T{clock(hour)}")
                if value.date().isoformat() != day:
                    raise ValueError
            except ValueError:
                raise ValueError("Enter reminders as days @ HH:MM or YYYY-MM-DD HH:MM.") from None
            parsed.append((None, value.isoformat(timespec="minutes"), hour))
    return set(parsed)


def reminder_text(store, identifier):
    if identifier is None:
        return ""
    return "\n".join(f'{r["days_before"]} @ {r["clock"]}' if r["days_before"] is not None
                     else r["at"].replace("T", " ") for r in store.rows(
                         "SELECT * FROM reminders WHERE task_id=? ORDER BY id", (identifier,)
                     ))


def save_reminders(store, identifier, values):
    existing = {(r["days_before"], r["at"], r["clock"]): r["id"] for r in store.rows(
        "SELECT * FROM reminders WHERE task_id=?", (identifier,)
    )}
    for key, old_id in existing.items():
        if key not in values:
            store.conn.execute("DELETE FROM reminders WHERE id=?", (old_id,))
    for days, at, hour in sorted(values - existing.keys(), key=str):
        store._insert("reminders", dict(task_id=identifier, days_before=days, at=at, clock=hour))


def process(store):
    now = store.now().replace(tzinfo=None, second=0, microsecond=0)
    today = now.date()
    current = now.isoformat(timespec="minutes")
    system = store.settings()
    if system["desktop_reminders"] != "1" or quiet_hours(system, now):
        return []
    reminders = store.rows("""
        SELECT r.*,h.reminders_since FROM reminders r JOIN tasks t ON t.id=r.task_id
        LEFT JOIN hidden_tasks h ON h.task_id=t.id
        WHERE COALESCE(h.muted,0)=0 AND COALESCE(h.project_archived,0)=0 AND t.archived=0 AND (t.recurring=1 OR t.status<>'Completed')
    """)
    if not reminders:
        return []
    by_task = {}
    before = max((r["days_before"] or 0 for r in reminders), default=0)
    for task in instances(store, (today - timedelta(days=8)).isoformat(),
                          (today + timedelta(days=before)).isoformat()):
        if task["status"] != "Completed":
            by_task.setdefault(task["id"], []).append(task)
    cutoff = now - timedelta(days=7)
    with store.conn:
        store.conn.execute("BEGIN IMMEDIATE")
        for reminder in reminders:
            since = reminder["reminders_since"]
            allowed_since = max(cutoff, datetime.fromisoformat(since)) if since else cutoff
            if reminder["days_before"] is None:
                alarm = datetime.fromisoformat(reminder["at"])
                if allowed_since <= alarm <= now:
                    enqueue(store, reminder["id"], "", alarm)
                continue
            for task in by_task.get(reminder["task_id"], ()):
                if not task["due_date"]:
                    continue
                due = datetime.fromisoformat(task["due_date"])
                day = due.date() - timedelta(days=reminder["days_before"])
                alarm = datetime.combine(day, time.fromisoformat(reminder["clock"]))
                if reminder["days_before"] == 0 and task["due_time"]:
                    alarm = min(alarm, datetime.combine(day, time.fromisoformat(task["due_time"])))
                if allowed_since <= alarm <= now:
                    enqueue(store, reminder["id"], task["occurrence"], alarm)
        store.conn.execute(
            """UPDATE notifications SET state='New',notified_at='' WHERE state='Snoozed'
               AND snoozed_until<=?""", (current,),
        )
        rows = [row for row in center_entries(store) if row["state"] == "New" and not row["notified_at"]]
        store.conn.executemany("UPDATE notifications SET notified_at=? WHERE id=?",
                               ((current, row["id"]) for row in rows))
    return rows


def enqueue(store, reminder, day, when):
    store.conn.execute(
        "INSERT OR IGNORE INTO notifications(reminder_id,occurrence_date,fire_at) VALUES (?,?,?)",
        (reminder, day, when.isoformat(timespec="minutes")),
    )


def center_entries(store):
    return store.rows("""
        SELECT n.*, t.id AS task_id,t.title FROM notifications n
        JOIN reminders r ON r.id=n.reminder_id JOIN tasks t ON t.id=r.task_id
        LEFT JOIN hidden_tasks h ON h.task_id=t.id
        WHERE COALESCE(h.muted,0)=0 AND COALESCE(h.project_archived,0)=0 AND t.archived=0 AND (t.status<>'Completed' OR t.recurring=1)
        AND NOT EXISTS(SELECT 1 FROM recurring_completions c
                       WHERE c.task_id=t.id AND c.occurrence_date=n.occurrence_date)
        AND NOT EXISTS(SELECT 1 FROM occurrence_edits e WHERE e.task_id=t.id
                       AND e.occurrence_date=n.occurrence_date AND e.cancelled=1)
        ORDER BY n.fire_at DESC,n.id DESC
    """)


def change_notification(store, identifier, snooze=0):
    state = "Snoozed" if snooze else "Dismissed"
    until = (store.now() + timedelta(minutes=snooze)).strftime("%Y-%m-%dT%H:%M") if snooze else ""
    with store.conn:
        store._update("notifications", identifier, dict(state=state, snoozed_until=until))
