"""TODAY: the home page. Briefing, then everything that needs you, most urgent first."""

from datetime import date, timedelta

import streamlit as st

from briefing import fmt_day
from people import _fallback_line, going_cold
from webapp import cards, data
from webapp.empty import empty_state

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

overdue = sum(1 for t in due_now if cards.due_date(t) < today)

# ---- Summary + briefing ---------------------------------------------------
with st.container(horizontal=True):
    st.metric("Due now", len(due_now), delta=f"{overdue} overdue" if overdue else None,
              delta_color="inverse", delta_arrow="off", border=True)
    st.metric("This week", len(this_week), border=True)
    st.metric("Requests", len(connections), border=True)

briefing = data.latest_briefing()
if briefing:
    when = "Today's briefing" if briefing["date"] == today.isoformat() else \
        f"Latest briefing ({fmt_day(date.fromisoformat(briefing['date']))})"
    with st.expander(f"📰 {when}"):
        st.text(briefing["text"])   # plain text: nothing in it is rendered as markdown/HTML

# ---- Due today / overdue -------------------------------------------------
st.subheader(f"Due today / overdue ({len(due_now)})")
if not due_now:
    st.success("Nothing due today. 🎉")
for t in due_now:
    cards.task_card(t, today, people_by_id)

# ---- This week ------------------------------------------------------------
st.subheader(f"This week ({len(this_week)})")
if not this_week:
    st.caption("Nothing else this week.")
for t in this_week:
    cards.task_card(t, today, people_by_id)

if later:
    with st.expander(f"Later ({len(later)})"):
        for t in later:
            cards.task_card(t, today, people_by_id, compact=True)

# ---- Connection requests -------------------------------------------------
if connections:
    st.subheader(f"Connection requests ({len(connections)})")
    for t in sorted(connections, key=lambda t: cards.priority_key(t, today)):
        cards.task_card(t, today, people_by_id, compact=True)

# ---- Reconnect --------------------------------------------------------------
# The morning run saves today's going-cold list with Claude-written lines. If it
# hasn't (older briefing), work it out here with a simple template line instead.
saved = (briefing or {}).get("reconnect") or []
if saved:
    reconnect = []
    for r in saved:
        p = people_by_id.get(r["id"])
        if p and p.get("last_contact_date") == today.isoformat():
            continue   # you already reached out today
        reconnect.append({**r, **({"warmth": p["warmth"], "warmth_band": p["warmth_band"]} if p else {})})
else:
    cold = going_cold([dict(p) for p in data.people()], today, data.interactions())
    reconnect = [{**p, "days_since": (today - date.fromisoformat(p["last_contact_date"])).days
                  if p.get("last_contact_date") else None,
                  "check_in_line": _fallback_line(p)} for p in cold]

if reconnect:
    st.subheader(f"Reconnect ({len(reconnect)})")
    for p in reconnect:
        cards.reconnect_card(p)

# ---- Snoozed --------------------------------------------------------------
if snoozed:
    with st.expander(f"💤 Snoozed ({len(snoozed)})"):
        for t in sorted(snoozed, key=lambda t: t["snoozed_until"]):
            cards.snoozed_row(t)
