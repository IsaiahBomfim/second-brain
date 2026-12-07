"""TODAY: the home page, as a dashboard.

Stat tiles (due today, overdue, chats this week, active applications), then the
priority task list and today's briefing on the left, and a side panel on the right:
who to reach out to (with copyable check-in lines), the next 7 days at a glance, and
your weekly networking goal.
"""

from datetime import date, timedelta
from html import escape

import streamlit as st

import brain
from applications import ACTIVE
from briefing import fmt_day
from webapp import calendar_items as cal
from webapp import access, cards, data, layout
from webapp.empty import empty_state

CHAT_TYPES = {"coffee_chat", "call", "event"}   # what counts toward the weekly goal
REACH_OUT_N = 3

today = data.today()

# ---- Header ---------------------------------------------------------------
cards.page_header("Today")
st.caption(f"{today:%A, %B} {today.day}")

tasks = data.open_tasks()
people_by_id = data.people_by_id()

# Brand new: no tasks, no briefing, no people yet.
if not tasks and not people_by_id and not data.latest_briefing():
    if empty_state("today", "wb_sunny", "Your day starts here",
                   "Each morning, Today shows your briefing, what's due, connection requests, "
                   "and who's going cold. Log a coffee chat or call to get your first follow-ups.",
                   "Log a chat", button_icon=":material/forum:"):
        st.switch_page("app_pages/log_chat.py")
    st.stop()

active = [t for t in tasks if not cards.is_snoozed(t, today)]
snoozed = [t for t in tasks if cards.is_snoozed(t, today)]
connections = [t for t in active if t.get("action") == "accept_connection"]
dated = [t for t in active if t.get("action") != "accept_connection"]

week_end = today + timedelta(days=7)
due_now = [t for t in dated if cards.due_date(t) and cards.due_date(t) <= today]
this_week = [t for t in dated if not cards.due_date(t) or today < cards.due_date(t) <= week_end]
later = [t for t in dated if cards.due_date(t) and cards.due_date(t) > week_end]
for group in (due_now, this_week, later):
    group.sort(key=lambda t: cards.priority_key(t, today))

due_today = [t for t in due_now if cards.due_date(t) == today]
overdue = [t for t in due_now if cards.due_date(t) < today]

# Chats this week (Monday to today) and the same days last week, for the trend.
week_start = today - timedelta(days=today.weekday())
chat_days = [date.fromisoformat(i["date"]) for i in data.interactions() if i.get("type") in CHAT_TYPES]
chats_now = sum(week_start <= d <= today for d in chat_days)
chats_before = sum(week_start - timedelta(days=7) <= d <= today - timedelta(days=7) for d in chat_days)

apps = data.applications()
open_apps = [a for a in apps if a["status"] in ACTIVE]
interviewing = sum(a["status"] in ("interview", "offer") for a in open_apps)

# ---- Stat tiles -------------------------------------------------------------
high = sum(t.get("priority") == "high" for t in due_today)
oldest = max(((today - cards.due_date(t)).days for t in overdue), default=0)
layout.stat_tiles([
    {"label": "Due today", "value": len(due_today),
     "hint": f"{high} high priority" if high else f"{len(this_week)} more this week"},
    {"label": "Overdue", "value": len(overdue),
     "hint": f"oldest {oldest} day{'s' if oldest != 1 else ''} late" if overdue else "All caught up",
     "color": "red" if overdue else "green"},
    {"label": "Chats this week", "value": chats_now, "trend": chats_now - chats_before,
     "since": "vs last week",
     "help": "Coffee chats, calls and events since Monday, compared with the same days last week."},
    {"label": "Active applications", "value": len(open_apps),
     "hint": f"{interviewing} interviewing" if interviewing else
     (f"{len(apps)} tracked in all" if apps else "None yet")},
])

main, side = layout.split()

# ---- Main: the priority task list, then the briefing ----------------------
with main:
    st.subheader(f"Due today / overdue ({len(due_now)})", anchor=False)
    if not due_now:
        st.success("Nothing due today. 🎉")
    for t in due_now:
        cards.task_card(t, today, people_by_id)

    st.subheader(f"This week ({len(this_week)})", anchor=False)
    if not this_week:
        st.caption("Nothing else this week.")
    for t in this_week:
        cards.task_card(t, today, people_by_id)

    if later:
        with st.expander(f"Later ({len(later)})"):
            for t in later:
                cards.task_card(t, today, people_by_id, compact=True)

    if connections:
        st.subheader(f"Connection requests ({len(connections)})", anchor=False)
        for t in sorted(connections, key=lambda t: cards.priority_key(t, today)):
            cards.task_card(t, today, people_by_id, compact=True)

    if snoozed:
        with st.expander(f"💤 Snoozed ({len(snoozed)})"):
            for t in sorted(snoozed, key=lambda t: t["snoozed_until"]):
                cards.snoozed_row(t)

    briefing = data.latest_briefing()
    if briefing:
        when = "Today's briefing" if briefing["date"] == today.isoformat() else \
            f"Latest briefing ({fmt_day(date.fromisoformat(briefing['date']))})"
        with st.container(border=True, key="today_briefing"):
            st.markdown(f"**:material/newspaper: {when}**")
            with st.container(height=360, border=False):
                st.text(briefing["text"])   # plain text: nothing in it is rendered as markdown/HTML


# ---- Side panel ---------------------------------------------------------------

def _reached_out(person):
    data.log_contact(person["id"], summary="Reached out (app)")
    st.toast(f"Logged contact with {person['name']}")


def reach_out_panel():
    """Top 3 from "Who should I reach out to?" (importance x coldness), with check-in lines."""
    pool = [p for p in data.people() if p.get("last_contact_date") != today.isoformat()]
    top = brain.reach_out(pool, n=REACH_OUT_N)
    with layout.panel("Reach out to", "Important people who've gone quiet. Copy a line, send it, "
                      "then tap Reached out.", key="today_reach"):
        if not top:
            st.caption("Nobody yet. Add people (People, or log a chat) and they show up here "
                       "when they go quiet.")
            return
        lines = data.check_in_lines(tuple(p["id"] for p in top), today.isoformat())
        companies = data.companies_by_id()
        for p in top:
            company = (companies.get(p.get("company_id")) or {}).get("name")
            last = p.get("last_contact_date")
            quiet = f"{(today - date.fromisoformat(last)).days} days quiet" if last else "no contact logged"
            with st.container(gap="xsmall"):
                st.markdown(f"**{cards.safe(p['name'])}**" + (f" · {cards.safe(company)}" if company else ""))
                st.caption(f"{quiet} · warmth {p['warmth']} {cards.warmth_dot(p)}")
                if lines.get(p["id"]):
                    st.code(lines[p["id"]], language=None, wrap_lines=True)
                st.button("Reached out", key=f"reach_{p['id']}", on_click=_reached_out, args=(p,),
                          icon=":material/check:", type="tertiary")


def week_strip():
    """The next 7 days: a strip with each day's count, then the items themselves."""
    items = cal.build_items(active, apps, data.companies_by_id())
    days = cal.by_day(items)
    span = [today + timedelta(days=k) for k in range(7)]
    with layout.panel("Next 7 days", key="today_week"):
        cells = []
        for d in span:
            n = len(days.get(d, []))
            cls = "bw-day" + (" bw-today" if d == today else "") + (" bw-busy" if n else "")
            cells.append(f'<div class="{cls}"><span class="bw-dow">{d:%a}</span>'
                         f'<span class="bw-date">{d.day}</span>'
                         f'<span class="bw-count">{n if n else "·"}</span></div>')
        label = ", ".join(f"{d:%A} {len(days.get(d, []))}" for d in span)
        st.html(f'<div class="bw-week" role="img" aria-label="Items each day for the next 7 days: '
                f'{escape(label)}">{"".join(cells)}</div>')
        upcoming = [i for d in span for i in days.get(d, [])]
        if not upcoming:
            st.caption("Nothing scheduled this week.")
        for item in upcoming[:6]:
            when = "Today" if item["date"] == today else f"{item['date']:%a}"
            st.markdown(f"{item['icon']} :gray[{when}] {cards.safe(item['title'])}")
        if len(upcoming) > 6:
            st.page_link("app_pages/calendar.py", label=f"{len(upcoming) - 6} more in Calendar",
                         icon=":material/calendar_month:")


def goal_panel():
    goal = data.chat_goal()
    days_left = 6 - today.weekday()          # after today, through Sunday
    left = goal - chats_now
    with layout.panel("Weekly networking goal", key="today_goal"):
        st.markdown(f"**{chats_now} of {goal}** chats this week" if chats_now <= goal else
                    f"**{chats_now}** chats this week · goal **{goal}**")
        st.progress(min(1.0, chats_now / goal))
        if left <= 0:
            note = "Goal met. Nice work!"
        elif days_left:
            note = f"{left} more to go, {days_left} day{'s' if days_left != 1 else ''} left after today."
        else:
            note = f"{left} more to go; the week ends today."
        st.caption(note + " Coffee chats, calls and events count.")
        with st.container(horizontal=True, gap="small"):
            st.page_link("app_pages/log_chat.py", label="Log a chat", icon=":material/forum:")
            if access.is_owner():       # Settings isn't a page for viewers
                st.page_link("app_pages/settings.py", label="Change goal", icon=":material/flag:")


with side:
    reach_out_panel()
    week_strip()
    goal_panel()
