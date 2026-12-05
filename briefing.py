"""Turn open tasks + recent messages into a short, phone-friendly morning email.

Order: due today -> this week (grouped by source) -> people to reconnect with
(stage 6) -> connection requests -> FYI -> one line about low-priority stuff.
"""

from collections import Counter
from datetime import date, datetime, timedelta

from db import tidy_notes

SOURCE_LABELS = {"linkedin": "LinkedIn", "school": "School", "chat": "Chats"}


def _label(source):
    return SOURCE_LABELS.get(source, source.title())


def fmt_time(hhmm):
    """'15:30' -> '3:30pm'."""
    if not hhmm:
        return ""
    t = datetime.strptime(hhmm, "%H:%M")
    text = f"{t.hour % 12 or 12}:{t:%M}{'am' if t.hour < 12 else 'pm'}"
    return text.replace(":00", "")  # '3:00pm' -> '3pm'


def fmt_day(d):
    """date -> 'Mon 12/7'."""
    return f"{d:%a} {d.month}/{d.day}"


def _due(task):
    return date.fromisoformat(task["due"]) if task.get("due") else None


def _task_lines(task, today, show_day, show_opener):
    """Format one task as 1-3 short lines."""
    due = _due(task)
    when = []
    if due and due < today:
        when.append(f"OVERDUE {(today - due).days}d")
    elif show_day and due:
        when.append(fmt_day(due))
    if task.get("event_time"):
        when.append(fmt_time(task["event_time"]))
    prefix = " ".join(when) + " · " if when else ""

    extra = [_label(task["source"])]
    if (task.get("message_count") or 1) > 1:
        extra.append(f"{task['message_count']} messages")

    lines = [f"• {prefix}{task['title']} ({', '.join(extra)})", f"  {task['description']}"]
    notes = tidy_notes(task.get("prep_notes"))  # older rows may have long lists
    if notes:
        lines.append(f"  Prep: {', '.join(notes)}")
    if show_opener and task.get("action") == "reply" and task.get("reply_opener"):
        lines.append(f'  Start with: "{task["reply_opener"]}"')
    return lines


def _sort_key(task):
    return (task.get("due") or "9999", task.get("event_time") or "99:99")


def application_line(change):
    """'Fidelity · Data Analyst Intern → Interview', or 'New: ... (applied)'."""
    what = f"{change['company']} · {change['role']}"
    if change["from"] is None:
        return f"New: {what} ({change['to']})"
    return f"{what} → {change['to'].title()}"


# Which application change goes in the subject line first.
_SUBJECT_RANK = {"offer": 0, "interview": 1, "assessment": 2, "rejected": 3, "applied": 4,
                 "withdrawn": 5, "ghosted": 6}


def build_briefing(tasks, recent, today, failed=0, reconnect=(), applications=()):
    """Return (subject, body).

    tasks:     open task rows from the database
    recent:    message rows saved in the last day
    today:     a date (Eastern time)
    failed:    how many emails couldn't be triaged this run
    reconnect: people going cold (filled in by stage 6)
    applications: application changes from this run (applications.record_applications
                  and mark_ghosted): {"company", "role", "from", "to"}
    """
    week_end = today + timedelta(days=7)
    # Snoozed tasks stay out of the briefing until their snooze date.
    tasks = [t for t in tasks
             if not t.get("snoozed_until") or date.fromisoformat(t["snoozed_until"]) <= today]
    connections = [t for t in tasks if t.get("action") == "accept_connection"]
    dated = [t for t in tasks if t.get("action") != "accept_connection"]

    due_today = sorted((t for t in dated if _due(t) and _due(t) <= today), key=_sort_key)
    this_week = sorted((t for t in dated if not _due(t) or today < _due(t) <= week_end), key=_sort_key)
    later = sorted((t for t in dated if _due(t) and _due(t) > week_end), key=_sort_key)

    out = [f"Good morning! {today:%A, %B} {today.day}", ""]

    # 1. Due today (overdue items too, so nothing silently falls off).
    out.append(f"DUE TODAY / OVERDUE ({len(due_today)})")
    if due_today:
        for t in due_today:
            out += _task_lines(t, today, show_day=False, show_opener=True)
    else:
        out.append("Nothing due today.")
    out.append("")

    # 2. This week, grouped by source.
    if this_week:
        out.append(f"THIS WEEK ({len(this_week)})")
        for source in sorted({t["source"] for t in this_week}):
            out.append(f"{_label(source)}:")
            for t in this_week:
                if t["source"] == source:
                    out += _task_lines(t, today, show_day=True, show_opener=False)
        out.append("")
    if later:
        out.append(f"Later: {len(later)} more (next: {later[0]['title']}, {fmt_day(_due(later[0]))})")
        out.append("")

    # 3. Job applications that moved (new ones, status changes, ghosted).
    if applications:
        out.append(f"APPLICATIONS ({len(applications)})")
        for c in sorted(applications, key=lambda c: (c["from"] is None, _SUBJECT_RANK.get(c["to"], 9))):
            out.append(f"• {application_line(c)}")
        out.append("")

    # 4. People to reconnect with (stage 6 fills this in).
    if reconnect:
        out.append(f"RECONNECT ({len(reconnect)})")
        for p in reconnect:
            company = f", {p['company']}" if p.get("company") else ""
            quiet = f"{p['days_since']} days" if p.get("days_since") is not None else "no contact logged"
            out.append(f"• {p['name']}{company} · {quiet}")
            out.append(f'  Try: "{p["check_in_line"]}"')
        out.append("")

    # 5. Connection requests, on one line.
    if connections:
        names = ", ".join(t["title"].removeprefix("Accept ").removesuffix("'s connection request")
                          for t in connections)
        out.append(f"CONNECTION REQUESTS ({len(connections)}): {names}")
        out.append("")

    # 6. High-priority things to read (no action needed).
    fyi = [m for m in recent if m.get("action") == "read" and m.get("priority") == "high"]
    if fyi:
        out.append("FYI")
        for m in fyi:
            out.append(f"• {m['sender'] or _label(m['source'])}: {m['summary']}")
        out.append("")

    # 7. One line for everything low-priority.
    low = [m for m in recent if m.get("priority") in ("low", "ignore")]
    if low:
        by_source = Counter(_label(m["source"]) for m in low)
        parts = ", ".join(f"{n} {s}" for s, n in by_source.most_common())
        out.append(f"Skipped {len(low)} low-priority email(s): {parts}.")
    if failed:
        out.append(f"Note: {failed} email(s) couldn't be triaged; they'll be retried next run.")

    subject = f"Briefing {fmt_day(today)}: {len(due_today)} due today"
    if this_week:
        subject += f", {len(this_week)} this week"
    moved = sorted((c for c in applications if c["from"] is not None and c["to"] != "ghosted"),
                   key=lambda c: _SUBJECT_RANK.get(c["to"], 9))
    if moved:
        subject += f" · {moved[0]['company']} → {moved[0]['to'].title()}"
        if len(moved) > 1:
            subject += f" (+{len(moved) - 1})"
    return subject, "\n".join(out).rstrip() + "\n"
