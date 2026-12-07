"""Turn open tasks + recent messages into a short, phone-friendly morning email.

Order: due today -> this week (grouped by source) -> people to reconnect with
(stage 6) -> connection requests -> FYI -> one line about low-priority stuff.
"""

import html
import re
from collections import Counter
from datetime import date, datetime, timedelta

import design
from config import APP_EMOJI, APP_NAME, APP_TAGLINE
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


def match_lines(m, today):
    """One TOP MATCHES entry: '• Data Analyst Intern · Northwind (Boston, MA) · 92' plus
    Claude's reason and who you know there / the deadline."""
    where = f" ({m['location']})" if m.get("location") else ""
    lines = [f"• {m['title']} · {m['company']}{where} · {m['score']}"]
    if m.get("reason"):
        lines.append(f"  {m['reason']}")
    extra = []
    if m.get("person"):
        more = f" +{m['people'] - 1}" if (m.get("people") or 0) > 1 else ""
        extra.append(f"You know {m['person']}{more}")
    if m.get("deadline"):
        extra.append(f"apply by {fmt_day(date.fromisoformat(m['deadline']))}")
    if extra:
        lines.append(f"  {' · '.join(extra)}")
    return lines


def build_briefing(tasks, recent, today, failed=0, reconnect=(), applications=(), matches=()):
    """Return (subject, body).

    tasks:     open task rows from the database
    recent:    message rows saved in the last day
    today:     a date (Eastern time)
    failed:    how many emails couldn't be triaged this run
    reconnect: people going cold (filled in by stage 6)
    applications: application changes from this run (applications.record_applications
                  and mark_ghosted): {"company", "role", "from", "to"}
    matches:   strong new internship matches (matching.briefing_matches), at most 3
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

    # 3b. Strong new internship matches (only when there are some).
    if matches:
        out.append(f"TOP MATCHES ({len(matches)})")
        for m in matches:
            out += match_lines(m, today)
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

    subject = f"{APP_NAME} · {fmt_day(today)}: {len(due_today)} due today"
    if this_week:
        subject += f", {len(this_week)} this week"
    moved = sorted((c for c in applications if c["from"] is not None and c["to"] != "ghosted"),
                   key=lambda c: _SUBJECT_RANK.get(c["to"], 9))
    if moved:
        subject += f" · {moved[0]['company']} → {moved[0]['to'].title()}"
        if len(moved) > 1:
            subject += f" (+{len(moved) - 1})"
    return subject, "\n".join(out).rstrip() + "\n"


# ---------------------------------------------------------------------------
# The HTML version of the email
# ---------------------------------------------------------------------------
# Built from the plain-text body above (which stays in the email as the fallback),
# so the two can never say different things. Colors and fonts come from design.py;
# every style is inline because email apps ignore <style> blocks and web fonts
# (Inter shows where the mail app has it; otherwise the system font).

_SECTION = re.compile(r"^([A-Z][A-Z /]+?)(?: \((\d+)\))?(?::\s*(.*))?$")   # "THIS WEEK (3)"
_OVERDUE = re.compile(r"(OVERDUE \d+d)")


def _css(**rules):
    return "; ".join(f"{k.replace('_', '-')}: {v}" for k, v in rules.items())


_FONT = design.FONT_STACK.replace('"', "'")
_S, _T = design.SPACE, design.TYPE
_TEXT = _css(color=design.TEXT, font_size=f"{_T['body']}px", line_height="1.5", margin="0")
_SMALL = _css(color=design.TEXT_SECONDARY, font_size=f"{_T['caption'] + 1}px", line_height="1.45",
              margin="2px 0 0")
_SECTION_TITLE = _css(color=design.TEXT_SECONDARY, font_size=f"{_T['caption']}px", font_weight="500",
                      letter_spacing="0.6px", text_transform="uppercase", margin=f"0 0 {_S['xs']}px")
_GROUP = _css(color=design.ACCENT, font_size=f"{_T['caption']}px", font_weight="500",
              margin=f"{_S['md']}px 0 0")
_ITEM = _css(padding=f"{_S['sm']}px 0", border_top=f"1px solid {design.BORDER}")
_OVERDUE_STYLE = _css(color=design.DANGER, font_weight="600")
_CARD = _css(background_color=design.SURFACE, border=f"1px solid {design.BORDER}",
             border_radius=f"{design.RADIUS['card']}px", padding=f"{_S['lg']}px")
_BRAND = _css(color=design.TEXT_SECONDARY, font_size=f"{_T['caption']}px", margin="0")
_GREETING = _css(color=design.TEXT, font_size=f"{_T['h2'] + 2}px", font_weight="500",
                 letter_spacing="-0.3px", line_height="1.25", margin=f"{_S['xs']}px 0 0")
_GAP = f'<tr><td style="height: {_S["md"]}px; line-height: {_S["md"]}px">&nbsp;</td></tr>'


def _item_html(head, subs):
    """One '• ...' task: the line itself, then its indented lines in secondary text.
    'OVERDUE 2d' is bold red, and still says OVERDUE (never color alone)."""
    head = _OVERDUE.sub(rf'<strong style="{_OVERDUE_STYLE}">\1</strong>', html.escape(head))
    lines = [f'<p style="{_TEXT}">{head}</p>'] + [f'<p style="{_SMALL}">{html.escape(s)}</p>' for s in subs]
    return f'<div style="{_ITEM}">{"".join(lines)}</div>'


def _section_html(name, count, inline, lines):
    """A card: small uppercase title (+ count), then its items."""
    title = html.escape(name if name == "FYI" else name.title())
    count = f' <span style="color: {design.TEXT_MUTED}; font-weight: 400">{count}</span>' if count else ""
    parts = [f'<p style="{_SECTION_TITLE}">{title}{count}</p>']
    if inline:                                     # "CONNECTION REQUESTS (2): Ana, Ben"
        parts.append(f'<p style="{_TEXT}">{html.escape(inline)}</p>')
    item = None
    for line in lines:
        if line.startswith("  ") and item:         # Prep / Start with / Try lines
            item[1].append(line.strip())
            continue
        if item:
            parts.append(_item_html(*item))
            item = None
        if line.startswith("• "):
            item = (line[2:], [])
        elif line.endswith(":"):                   # a source group in THIS WEEK, e.g. "LinkedIn:"
            parts.append(f'<p style="{_GROUP}">{html.escape(line[:-1])}</p>')
        else:                                      # "Nothing due today."
            parts.append(f'<p style="{_TEXT}">{html.escape(line)}</p>')
    if item:
        parts.append(_item_html(*item))
    return f'<tr><td bgcolor="{design.SURFACE}" style="{_CARD}">{"".join(parts)}</td></tr>{_GAP}'


def briefing_html(subject, body):
    """The briefing as a simple dark HTML email, in the app's colors and fonts."""
    blocks = [b.splitlines() for b in body.strip().split("\n\n")]
    greeting = blocks[0][0] if blocks and blocks[0] else ""
    rows = []
    for k, block in enumerate(blocks):
        lines = block[1:] if k == 0 else block       # block 0 starts with the greeting
        if not lines:
            continue
        match = _SECTION.match(lines[0])
        if match:
            rows.append(_section_html(match[1], match[2], match[3], lines[1:]))
        else:                                        # "Later: ...", "Skipped ...", notes
            text = "".join(f'<p style="{_SMALL}">{html.escape(line)}</p>' for line in lines)
            rows.append(f'<tr><td style="padding: 0 {_S["xs"]}px {_S["md"]}px">{text}</td></tr>')

    page = _css(margin="0", padding="0", background_color=design.BG, font_family=_FONT)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="dark">
<meta name="supported-color-schemes" content="dark">
<title>{html.escape(subject)}</title>
</head>
<body style="{page}">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" bgcolor="{design.BG}" style="background-color: {design.BG}">
<tr><td align="center" style="padding: {_S['xl']}px {_S['md']}px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="max-width: 560px; font-family: {_FONT}">
<tr><td style="padding: 0 {_S['xs']}px {_S['lg']}px">
<p style="{_BRAND}">{APP_EMOJI} {APP_NAME} · {html.escape(APP_TAGLINE)}</p>
<h1 style="{_GREETING}">{html.escape(greeting)}</h1>
</td></tr>
{"".join(rows)}
</table>
</td></tr>
</table>
</body>
</html>
"""
