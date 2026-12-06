"""Work capacity, manual time entries and local time summaries."""
from datetime import date, datetime, time, timedelta, timezone

from .planning import clock
from .store import duration, iso

WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def daily_target(store, day):
    parsed = date.fromisoformat(day) if isinstance(day, str) else day
    override = store.conn.execute("SELECT minutes FROM capacity_overrides WHERE day=?", (parsed.isoformat(),)).fetchone()
    if override is not None:
        return override[0]
    base = store.conn.execute("SELECT minutes FROM weekly_capacity WHERE weekday=?", (parsed.weekday(),)).fetchone()
    return base[0] if base is not None else int(store.settings()["daily_target"])


def save_week(store, values):
    days = list(values)
    if len(days) != 7:
        raise ValueError("Set a work target for each weekday.")
    week = [parse_minutes(value) for value in days]
    with store.conn:
        store.conn.execute("DELETE FROM weekly_capacity")
        store.conn.executemany("INSERT INTO weekly_capacity VALUES(?,?)", enumerate(week))


def parse_minutes(value):
    if isinstance(value, str) and ":" in value:
        hours, minutes = value.split(":", 1)
        number = 60 * duration(hours, "Hours", 0, 24) + duration(minutes, "Minutes", 0, 59)
        return duration(number, "Daily target", 0, 1440)
    return duration(value, "Minutes", 0, 1440)


def set_override(store, day, minutes=None):
    day = iso(day, required=True)
    with store.conn:
        if minutes is None:
            store.conn.execute("DELETE FROM capacity_overrides WHERE day=?", (day,))
        else:
            store.conn.execute("INSERT OR REPLACE INTO capacity_overrides VALUES(?,?)",
                               (day, parse_minutes(minutes)))


def week_target(store, day):
    monday = day - timedelta(days=day.weekday())
    return sum(daily_target(store, monday + timedelta(days=index)) for index in range(7))


def fmt_minutes(value):
    return f"{int(value) // 60}h {int(value) % 60:02d}m"


def time_totals(store, first, last):
    rows = store.rows("""
        SELECT s.*,t.title AS task,p.title AS project FROM study_sessions s
        LEFT JOIN tasks t ON t.id=s.task_id LEFT JOIN projects p ON p.id=s.project_id
        WHERE s.day BETWEEN ? AND ? ORDER BY s.day DESC,s.id DESC
    """, (first, last))
    return rows, sum(r["seconds"] for r in rows if r["kind"] == "Work"), sum(
        r["seconds"] for r in rows if r["kind"] == "Break"
    )


def save_manual(store, values, identifier=None):
    day = iso(values["day"], required=True)
    minutes = duration(values["minutes"], "Minutes", 1, 1440)
    kind = values.get("kind", "Work")
    hour = clock(values.get("clock", ""))
    if kind not in ("Work", "Break"):
        raise ValueError("Choose Work or Break.")
    if not hour:
        raise ValueError("Enter the start time for this entry.")
    start = datetime.combine(date.fromisoformat(day), time.fromisoformat(hour), store._zone)
    end = start + timedelta(minutes=minutes)
    start_utc = start.astimezone(timezone.utc).isoformat(timespec="seconds")
    end_utc = end.astimezone(timezone.utc).isoformat(timespec="seconds")
    if start_utc > store.now().astimezone(timezone.utc).isoformat(timespec="seconds"):
        raise ValueError("Manual time entries must start in the past.")
    base = dict(task_id=values.get("task_id"), project_id=values.get("project_id"),
                category=values.get("category", "").strip() or "General work", kind=kind,
                note=values.get("note", "").strip())
    chunks = []
    cursor = start
    while cursor < end:
        midnight = datetime.combine(cursor.date() + timedelta(days=1), time(), store._zone)
        finish = min(end, midnight)
        chunks.append(dict(base, day=cursor.date().isoformat(),
                           seconds=int((finish.timestamp() - cursor.timestamp())),
                           started_at=cursor.astimezone(timezone.utc).isoformat(timespec="seconds"),
                           ended_at=finish.astimezone(timezone.utc).isoformat(timespec="seconds")))
        cursor = finish
    with store.conn:
        store.conn.execute("BEGIN IMMEDIATE")
        if store.conn.execute(
            """SELECT 1 FROM study_sessions WHERE id IS NOT ? AND started_at<>'' AND ended_at<>''
               AND started_at<? AND ended_at>? LIMIT 1""", (identifier, end_utc, start_utc)
        ).fetchone():
            raise ValueError("This entry overlaps recorded work or break time.")
        if identifier is not None:
            store.row("study_sessions", identifier)
            store._update("study_sessions", identifier, chunks.pop(0))
        for chunk in chunks:
            store._insert("study_sessions", chunk)
