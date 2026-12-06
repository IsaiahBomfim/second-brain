"""CALENDAR: month and week views of task due dates, events and application deadlines.

Tap a day (month view) to list what's on it; tap an item to see details and mark it done.
"""

from datetime import timedelta

import streamlit as st

from briefing import fmt_day, fmt_time
from webapp import calendar_items as cal
from webapp import cards, data
from webapp.empty import empty_state

today = data.today()
cards.page_header("Calendar")

# "cal_day" is the selected day; the month/week shown is the one containing it.
if "cal_day" not in st.session_state:
    st.session_state.cal_day = today


def _move(days=0, months=0):
    day = st.session_state.cal_day
    st.session_state.cal_day = cal.shift_month(day, months) if months else day + timedelta(days=days)


def _pick(day):
    st.session_state.cal_day = day


def _go_today():
    st.session_state.cal_day = today


# ---- Data -----------------------------------------------------------------
people_by_id = data.people_by_id()
items = cal.build_items(data.open_tasks(), data.applications(), data.companies_by_id())
days = cal.by_day(items)

if not items:
    if empty_state("calendar", "calendar_month", "Nothing on your calendar yet",
                   "Tasks with due dates, events from your email, and application deadlines show up "
                   "here by day. Logging a chat adds thank-you and follow-up dates.",
                   "Log a chat", button_icon=":material/forum:"):
        st.switch_page("app_pages/log_chat.py")
    st.stop()


# ---- Item details (pop-up) -------------------------------------------------
@st.dialog("Details", width="medium")
def show_item(item):
    if item["kind"] in ("task", "event"):
        cards.task_card(item["ref"], today, people_by_id, in_dialog=True)
        return
    # An application's next step.
    app = item["ref"]
    company = (data.companies_by_id().get(app.get("company_id")) or {}).get("name")
    with st.container(border=True):
        st.markdown(f"💼 **{cards.safe(app['role'])}**" + (f" · {cards.safe(company)}" if company else ""))
        st.caption(f"Status: {app['status']} · due {fmt_day(item['date'])}")
        st.markdown(f"Next step: {cards.safe(app.get('next_step') or '(not set)')}")
        with st.container(horizontal=True, gap="small"):
            if st.button("✅ Step done", key=f"appdone_{app['id']}"):
                data.finish_next_step(app["id"])
                st.toast("✅ Next step cleared")
                st.rerun()
            if (app.get("portal_link") or "").startswith("https://"):
                st.link_button("↗ Portal", app["portal_link"])


def item_label(item):
    when = f"**{fmt_time(item['time'])}** " if item["time"] else ""
    snoozed = " 💤" if item["kind"] != "application" and cards.is_snoozed(item["ref"], today) else ""
    overdue = " · :red[overdue]" if item["date"] < today else ""
    return f"{item['icon']} :{item['color']}[●] {when}{cards.safe(item['title'])}{snoozed}{overdue}"


def item_list(day_items):
    """One tappable row per item; tapping opens the details pop-up."""
    for item in day_items:
        ref_id = item["ref"]["id"]
        if st.button(item_label(item), key=f"item_{item['kind']}_{ref_id}", type="tertiary"):
            show_item(item)


def day_heading(day):
    label = f"**{fmt_day(day)}**"
    return label + (" · :orange[today]" if day == today else "")


# ---- Toolbar ----------------------------------------------------------------
view = st.segmented_control("View", ["Month", "Week"], default="Month", required=True,
                            key="cal_view", label_visibility="collapsed")
selected = st.session_state.cal_day
step = {"months": 1} if view == "Month" else {"days": 7}
back = {k: -v for k, v in step.items()}
title = f"{selected:%B %Y}" if view == "Month" else \
    f"Week of {fmt_day(cal.week_days(selected)[0])}"

with st.container(horizontal=True, vertical_alignment="center", gap="small"):
    st.button("", icon=":material/chevron_left:", key="cal_prev", on_click=_move, kwargs=back,
              help="Previous")
    st.markdown(f"**{title}**", width="content")
    st.button("", icon=":material/chevron_right:", key="cal_next", on_click=_move, kwargs=step,
              help="Next")
    st.button("Today", key="cal_today", on_click=_go_today, type="tertiary")

# ---- Month view -----------------------------------------------------------
if view == "Month":
    grid = st.grid(7, wrap=False, gap="xsmall", min_column_width=40)
    for name in ["S", "M", "T", "W", "T", "F", "S"]:
        grid.caption(name, text_alignment="center")
    for week in cal.month_weeks(selected):
        for day in week:
            day_items = days.get(day, [])
            # One dot in the day's most urgent color. Empty days get a blank (U+2800)
            # in the same spot, so every row of the grid is the same height.
            dot = f":{min((i['color'] for i in day_items), key=cal.COLOR_RANK.get)}[●]" \
                if day_items else "\u2800"
            number = f"**{day.day}**" if day == today else str(day.day)
            if day.month != selected.month:
                number = f":gray[{day.day}]"
            grid.button(f"{number} {dot}", key=f"day_{day.isoformat()}",
                        type="primary" if day == selected else "secondary", width="stretch",
                        wrap=True, on_click=_pick, args=(day,))

    st.markdown(day_heading(selected))
    if days.get(selected):
        item_list(days[selected])
    else:
        st.caption("Nothing on this day.")

    month_items = [i for d, its in days.items() if (d.year, d.month) == (selected.year, selected.month)
                   for i in its]
    st.caption(f"{len(month_items)} item{'s' if len(month_items) != 1 else ''} this month")

# ---- Week view ------------------------------------------------------------
else:
    for day in cal.week_days(selected):
        if not days.get(day):
            st.caption(f"{fmt_day(day)}{' · today' if day == today else ''} · nothing")
            continue
        with st.container(border=True, gap="xsmall"):
            st.markdown(day_heading(day))
            item_list(days[day])

# ---- Legend ---------------------------------------------------------------
undated = sum(1 for t in data.open_tasks() if not t.get("due"))
with st.expander("Legend"):
    st.markdown("  \n".join(f"{icon} :{color}[●] {label}" for icon, color, label in cal.LEGEND))
    st.caption("Tasks are colored by priority, events blue, application steps violet. "
               "💤 = snoozed. " + (f"{undated} open task(s) with no date aren't shown." if undated else ""))
