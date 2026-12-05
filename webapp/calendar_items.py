"""Turns tasks and applications into calendar items. No Streamlit here, so it's easy to test.

Each item is a dict:
    kind     "task", "event" or "application"
    date     a datetime.date
    time     "15:30" or None
    title    short text (from your data, so escape it before showing as markdown)
    icon     emoji for the type (so meaning isn't carried by color alone)
    color    a Streamlit markdown color name: events blue, applications violet,
             tasks by priority (high red, medium orange, low gray)
    ref      the task or application row it came from
"""

import calendar
from datetime import date, timedelta

TYPE_ICONS = {"reply": "💬", "accept_connection": "🤝", "event": "📅", "todo": "📝",
              "read": "📖", "application": "💼"}
PRIORITY_COLORS = {"high": "red", "medium": "orange", "low": "gray", "ignore": "gray"}
EVENT_COLOR = "blue"
APPLICATION_COLOR = "violet"
# Applications that are over don't have deadlines worth showing.
CLOSED_STATUSES = {"rejected", "withdrawn", "ghosted"}

LEGEND = [("📅", EVENT_COLOR, "Event"), ("💼", APPLICATION_COLOR, "Application step"),
          ("📝", "red", "High priority"), ("📝", "orange", "Medium"), ("📝", "gray", "Low")]


def build_items(tasks, applications, companies_by_id):
    """Everything with a date: open tasks with a due date, and application next steps
    (unless an open task already covers that step, like "Fidelity assessment")."""
    items = []
    has_task = {t["application_id"] for t in tasks if t.get("application_id")}
    for t in tasks:
        if not t.get("due"):
            continue   # e.g. connection requests: nothing to put on a day
        is_event = t.get("action") == "event"
        items.append({
            "kind": "event" if is_event else "task",
            "date": date.fromisoformat(t["due"]),
            "time": t.get("event_time"),
            "title": t.get("title") or t.get("description") or "Task",
            "icon": TYPE_ICONS.get(t.get("action"), "•"),
            "color": EVENT_COLOR if is_event else PRIORITY_COLORS.get(t.get("priority"), "gray"),
            "ref": t,
        })
    for a in applications:
        if not a.get("next_step_due") or a.get("status") in CLOSED_STATUSES or a["id"] in has_task:
            continue
        company = (companies_by_id.get(a.get("company_id")) or {}).get("name")
        step = a.get("next_step") or "Next step"
        items.append({
            "kind": "application",
            "date": date.fromisoformat(a["next_step_due"]),
            "time": None,
            "title": f"{step}: {company} {a['role']}" if company else f"{step}: {a['role']}",
            "icon": TYPE_ICONS["application"],
            "color": APPLICATION_COLOR,
            "ref": a,
        })
    return items


# Most urgent color first: high-priority tasks, events, application steps, medium, low.
COLOR_RANK = {"red": 0, "blue": 1, "violet": 2, "orange": 3, "gray": 4}


def sort_key(item):
    """Timed items in time order first, then by color urgency, then title."""
    return (item["time"] or "99:99", COLOR_RANK.get(item["color"], 5), item["title"].lower())


def by_day(items):
    """{date: [items sorted]}."""
    days = {}
    for item in items:
        days.setdefault(item["date"], []).append(item)
    for day_items in days.values():
        day_items.sort(key=sort_key)
    return days


def month_weeks(day):
    """The weeks (lists of 7 dates, Sunday first) covering day's month."""
    return calendar.Calendar(firstweekday=6).monthdatescalendar(day.year, day.month)


def week_days(day):
    """The 7 dates (Sunday to Saturday) of the week containing day."""
    sunday = day - timedelta(days=(day.weekday() + 1) % 7)
    return [sunday + timedelta(days=i) for i in range(7)]


def shift_month(day, months):
    """Same-ish day, `months` months later (clamped to the month's length)."""
    index = day.year * 12 + day.month - 1 + months
    year, month = divmod(index, 12)
    last = calendar.monthrange(year, month + 1)[1]
    return date(year, month + 1, min(day.day, last))
