"""Local-clock deadlines and recurrence rules shared by all views."""
import calendar
import json
import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DAY = timedelta(days=1)
COLORS = {"far": "#22C55E", "later": "#84CC16", "week": "#EAB308", "near": "#F97316",
          "urgent": "#EF4444", "today": "#EF4444", "overdue": "#991B1B",
          "completed": "#22C55E", "none": "#64748B"}
THRESHOLDS = (14, 8, 7, 4)
RULES = ("None", "Daily", "Weekdays", "Weekly", "Monthly", "Selected weekdays", "Every N days")


def preferred_zone(name):
    if name == "UTC":
        return timezone.utc
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError:
        if name == "Asia/Colombo":
            return timezone(timedelta(hours=5, minutes=30), name)
        raise ValueError("Enter an available timezone such as Asia/Colombo or UTC.") from None


def clock(value):
    if not value:
        return ""
    if not isinstance(value, str) or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", value):
        raise ValueError("Enter a time in 24-hour HH:MM format.")
    return value


def deadline_rules(encoded=""):
    if not encoded:
        return THRESHOLDS, COLORS
    try:
        data = json.loads(encoded)
        bounds = data["thresholds"]
        colors = data["colors"]
        if (not isinstance(bounds, list) or len(bounds) != 4
                or any(type(n) is not int or not 2 <= n <= 365 for n in bounds)
                or sorted(set(bounds), reverse=True) != bounds or set(colors) != set(COLORS)
                or any(not re.fullmatch(r"#[0-9a-fA-F]{6}", value) for value in colors.values())):
            raise ValueError
        return tuple(bounds), colors
    except (KeyError, TypeError, ValueError):
        raise ValueError("Use four descending day thresholds above 1 and valid #RRGGBB colors.") from None


@dataclass(frozen=True)
class Countdown:
    text: str
    color: str
    state: str
    days: int | None = None


def countdown(due, hour, status, now, rules=(THRESHOLDS, COLORS)):
    thresholds, colors = rules

    def result(text, state, days=None):
        return Countdown(text, colors[state], state, days)

    if status == "Completed":
        return result("✓ Completed", "completed")
    if not due:
        return result("No deadline", "none")
    day = date.fromisoformat(due)
    days = (day - now.date()).days
    minutes = None
    if hour:
        target = datetime.combine(day, time.fromisoformat(hour), now.tzinfo)
        minutes = (target - now).total_seconds() / 60
    if days < 0:
        return result(f"OVERDUE by {-days} day{'s' if days != -1 else ''}", "overdue", days)
    if minutes is not None and minutes < 0:
        elapsed = max(1, int(-minutes))
        amount = f"{elapsed // 60}h {elapsed % 60:02d}m" if elapsed >= 60 else f"{elapsed} min"
        return result(f"OVERDUE by {amount}", "overdue", days)
    if days == 0:
        if minutes is not None:
            remaining = max(0, int(minutes + 0.999))
            return result(f"DUE TODAY · {remaining // 60}h {remaining % 60:02d}m", "today", days)
        return result("DUE TODAY", "today", days)
    state = next((name for bound, name in zip(thresholds, ("far", "later", "week", "near"))
                  if days >= bound), "urgent")
    text = ("Due tomorrow" if days == 1 else f"{days // 7} week{'s' if days != 7 else ''} left"
            if days % 7 == 0 else f"{days} days left")
    if minutes is not None and minutes < 1440:
        remaining = int(minutes + 0.999)
        text += f" · {remaining // 60}h {remaining % 60:02d}m"
    return result(text, state, days)


def normalize_rule(value):
    if value in ("", "Daily", "Weekdays", "Weekly", "Monthly"):
        return value
    if isinstance(value, str):
        if re.fullmatch(r"Days:[0-6](?:,[0-6])*", value):
            return "Days:" + ",".join(sorted(set(value[5:].split(","))))
        if re.fullmatch(r"Every:[0-9]{1,3}", value) and 1 <= int(value[6:]) <= 365:
            return f"Every:{int(value[6:])}"
    raise ValueError("Select a repeat rule and enter weekday numbers (0–6) or a day interval (1–365).")


def occurs(rule, day, start):
    offset = (day - start).days
    if offset < 0:
        return False
    if rule == "Monthly":
        return day.day == min(start.day, calendar.monthrange(day.year, day.month)[1])
    if rule == "Weekdays":
        return day.weekday() < 5
    if rule.startswith("Days:"):
        return str(day.weekday()) in rule[5:].split(",")
    interval = 7 if rule == "Weekly" else int(rule[6:]) if rule.startswith("Every:") else 1
    return offset % interval == 0


def occurrence_dates(task, start, end, first=None, last=None):
    anchor = date.fromisoformat(start)
    lower = max(anchor, date.fromisoformat(first)) if first else anchor
    upper = date.fromisoformat(last or end) if (last or end) else lower + 34 * DAY
    if end:
        upper = min(upper, date.fromisoformat(end))
    rule = task.get("recurrence_rule") or "Daily"
    return (day.isoformat() for day in (lower + index * DAY for index in range((upper - lower).days + 1))
            if occurs(rule, day, anchor))
