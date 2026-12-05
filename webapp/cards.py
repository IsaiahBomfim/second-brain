"""Reusable UI pieces: task cards, person cards, small formatting helpers."""

import html
import re
from datetime import date, timedelta
from urllib.parse import quote

import streamlit as st

from briefing import fmt_day, fmt_time
from webapp import data

ACTION_ICONS = {"reply": "💬", "accept_connection": "🤝", "event": "📅", "todo": "📝", "read": "📖"}
PRIORITY_DOTS = {"high": "🔴", "medium": "🟡", "low": "⚪", "ignore": "⚪"}
PRIORITY_RANK = {"high": 0, "medium": 1, "low": 2, "ignore": 3}
SOURCE_LABELS = {"linkedin": "LinkedIn", "school": "School", "applications": "Applications"}


def safe(text):
    """Escape text that came from an email before showing it as markdown.

    Without this, an email could smuggle in a link or a tracking image
    (![](https://...)) that loads every time you open the app.
    """
    text = html.escape(str(text or ""), quote=False)
    # A zero-width space stops bare web addresses from being auto-linked.
    text = re.sub(r"(?i)(https?|ftp)://", "\\1:\u200b//", text).replace("www.", "www\u200b.")
    return re.sub(r"([\\`*_{}\[\]()#+\-.!|~>:$])", r"\\\1", text)


def source_label(source):
    return SOURCE_LABELS.get(source, (source or "").title())


def due_date(task):
    return date.fromisoformat(task["due"]) if task.get("due") else None


def is_snoozed(task, today):
    return bool(task.get("snoozed_until")) and date.fromisoformat(task["snoozed_until"]) > today


def priority_key(task, today):
    """Overdue first, then due today, then priority (high > medium > low), then due date."""
    due = due_date(task)
    return (
        0 if due and due < today else 1,
        0 if due == today else 1,
        PRIORITY_RANK.get(task.get("priority"), 3),
        task.get("due") or "9999-12-31",
        task.get("event_time") or "99:99",
    )


def open_link(task):
    """Where ↗ Open goes: LinkedIn for LinkedIn tasks, otherwise the email in Gmail."""
    if task.get("source") == "linkedin":
        if task.get("action") == "accept_connection":
            return "https://www.linkedin.com/mynetwork/invitation-manager/"
        return "https://www.linkedin.com/messaging/"
    if task.get("gmail_id"):
        account = quote(st.secrets.get("ALLOWED_EMAIL", ""))
        return f"https://mail.google.com/mail/?authuser={account}#all/{task['gmail_id']}"
    return None


def _due_text(task, today):
    """'Mon 12/7 3:30pm', 'today', or a red ':red[Overdue 2d · Fri 12/4]'."""
    due = due_date(task)
    if not due:
        return "no date"
    when = "today" if due == today else ("tomorrow" if due == today + timedelta(days=1) else fmt_day(due))
    if task.get("event_time"):
        when += f" {fmt_time(task['event_time'])}"
    if due < today:
        return f":red[**Overdue {(today - due).days}d** · {fmt_day(due)}]"
    return when


# ---------------------------------------------------------------------------
# Callbacks (run before the page redraws)
# ---------------------------------------------------------------------------

def _done(task):
    data.complete_task(task)
    st.toast(f"✅ Done: {task['title']}")


def _snooze(task, until):
    data.snooze_task(task["id"], until)
    st.toast(f"⏰ Snoozed until {fmt_day(until)}")


def _snooze_picked(task, key):
    until = st.session_state.get(key)
    if until:
        _snooze(task, until)


def _wake(task):
    data.snooze_task(task["id"], None)
    st.toast(f"Back on your list: {task['title']}")


# ---------------------------------------------------------------------------
# Cards
# ---------------------------------------------------------------------------

def task_card(task, today, people_by_id, compact=False):
    """One task as a bordered card with ✅ Done, ⏰ Snooze, ↗ Open (and a copyable opener)."""
    person = people_by_id.get(task.get("person_id")) or {}
    icon = ACTION_ICONS.get(task.get("action"), "•")
    dot = PRIORITY_DOTS.get(task.get("priority"), "")

    with st.container(border=True):
        st.markdown(f"{icon} **{safe(task['title'])}** {dot}")

        meta = [safe(m) for m in (person.get("company"), source_label(task.get("source"))) if m]
        if task.get("due") or task.get("action") != "accept_connection":
            meta.append(_due_text(task, today))
        if (task.get("message_count") or 1) > 1:
            meta.append(f"{task['message_count']} messages")
        st.caption(" · ".join(meta))

        if not compact:
            if task.get("description"):
                st.markdown(safe(task["description"]))
            if task.get("prep_notes"):
                st.markdown("\n".join(f"- {safe(n)}" for n in task["prep_notes"]))
            if task.get("action") == "reply" and task.get("reply_opener"):
                # st.code has a built-in copy button: that's the 📋 Copy.
                st.code(task["reply_opener"], language=None, wrap_lines=True)

        with st.container(horizontal=True, gap="small"):
            st.button("✅ Done", key=f"done_{task['id']}", on_click=_done, args=(task,))
            with st.popover("⏰ Snooze"):
                st.button("1 day", key=f"s1_{task['id']}", on_click=_snooze,
                          args=(task, today + timedelta(days=1)), width="stretch")
                st.button("3 days", key=f"s3_{task['id']}", on_click=_snooze,
                          args=(task, today + timedelta(days=3)), width="stretch")
                pick_key = f"spick_{task['id']}"
                st.date_input("Until", value=today + timedelta(days=7), min_value=today + timedelta(days=1),
                              key=pick_key, format="MM/DD/YYYY")
                st.button("Snooze until date", key=f"sd_{task['id']}", on_click=_snooze_picked,
                          args=(task, pick_key), width="stretch")
            link = open_link(task)
            if link:
                st.link_button("↗ Open", link)


def snoozed_row(task):
    with st.container(horizontal=True, vertical_alignment="center"):
        st.markdown(f"{ACTION_ICONS.get(task.get('action'), '•')} {safe(task['title'])} · until "
                 f"{fmt_day(date.fromisoformat(task['snoozed_until']))}")
        st.button("Wake up", key=f"wake_{task['id']}", on_click=_wake, args=(task,))


def _reached_out(person):
    data.log_contact(person["id"], summary="Reached out (app)")
    st.toast(f"Logged contact with {person['name']}")


def reconnect_card(person):
    """A going-cold person with a copyable check-in line and a 'Reached out' button."""
    with st.container(border=True):
        color = person.get("warmth_color", "#8c8c8c")
        quiet = f"{person['days_since']} days quiet" if person.get("days_since") is not None else "no contact logged"
        company = f" · {safe(person['company'])}" if person.get("company") else ""
        st.markdown(
            f"<span style='color:{html.escape(color)}'>●</span> **{safe(person['name'])}**{company}",
            unsafe_allow_html=True,
        )
        st.caption(f"{quiet} · warmth {person.get('warmth', '?')}")
        if person.get("check_in_line"):
            st.code(person["check_in_line"], language=None, wrap_lines=True)
        st.button("✅ Reached out", key=f"reach_{person['id']}", on_click=_reached_out, args=(person,))
