"""CALENDAR: month and week views of task due dates, events and application deadlines.

Tap a day (month view) to list what's on it; tap an item to see details and mark it done.
Stat tiles on top; a side panel with the next 7 days as an agenda and what's overdue.
"""

from datetime import timedelta

import streamlit as st

from briefing import fmt_day, fmt_time
from webapp import calendar_items as cal
from webapp import cards, data, layout
from webapp.empty import empty_state

AGENDA_DAYS = 7
OVERDUE_MAX = 5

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


def item_list(day_items, prefix="item", dated=False):
    """One tappable row per item; tapping opens the details pop-up. `prefix` keeps the
    keys apart when an item shows twice (the selected day and the side panel); `dated`
    starts each row with its date."""
    for item in day_items:
        ref_id = item["ref"]["id"]
        label = (f":gray[{item['date']:%a %-m/%-d}] " if dated else "") + item_label(item)
        if st.button(label, key=f"{prefix}_{item['kind']}_{ref_id}", type="tertiary"):
            show_item(item)


def day_heading(day):
    label = f"**{fmt_day(day)}**"
    return label + (" · :orange[today]" if day == today else "")


# ---- Stat tiles ---------------------------------------------------------------
def _awake(item):
    return item["kind"] == "application" or not cards.is_snoozed(item["ref"], today)


span = [today + timedelta(days=k) for k in range(AGENDA_DAYS)]
todays = [i for i in days.get(today, []) if _awake(i)]
ahead = {d: [i for i in days.get(d, []) if _awake(i)] for d in span}
week_n = sum(len(v) for v in ahead.values())
busiest = max(span, key=lambda d: len(ahead[d]))
events_ahead = sorted((i for i in items if i["kind"] == "event" and today <= i["date"] <= today + timedelta(days=30)
                       and _awake(i)), key=lambda i: (i["date"], i["time"] or "99:99"))
overdue = sorted((i for i in items if i["date"] < today and _awake(i)), key=lambda i: i["date"])
timed = [i for i in todays if i["time"]]
late = (today - overdue[0]["date"]).days if overdue else 0

layout.stat_tiles([
    {"label": "Today", "value": len(todays),
     "hint": f"first at {fmt_time(timed[0]['time'])}" if timed else ("nothing timed" if todays else "a free day")},
    {"label": "Next 7 days", "value": week_n,
     "hint": f"busiest: {busiest:%a} ({len(ahead[busiest])})" if week_n else "nothing scheduled"},
    {"label": "Events (30 days)", "value": len(events_ahead),
     "hint": ("next: today" if events_ahead[0]["date"] == today else f"next: {events_ahead[0]['date']:%a %-m/%-d}")
     if events_ahead else "none coming up"},
    {"label": "Overdue", "value": len(overdue),
     "hint": f"oldest {late} day{'s' if late != 1 else ''} late" if overdue else "All caught up",
     "color": "red" if overdue else "green"},
])

main, side = layout.split()

with main:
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

# ---- Side panel: agenda and overdue ---------------------------------------------
with side:
    with layout.panel("Agenda", f"The next {AGENDA_DAYS} days. Tap an item for details.", key="cal_agenda"):
        if not week_n:
            st.caption("Nothing in the next 7 days. Tasks with due dates, events and application "
                       "steps show up here.")
        for d in span:
            if not ahead[d]:
                continue
            name = "Today" if d == today else "Tomorrow" if d == today + timedelta(days=1) else fmt_day(d)
            st.markdown(f"**{name}**" + (f" · :gray[{fmt_day(d)}]" if d <= today + timedelta(days=1) else ""))
            item_list(ahead[d], prefix="ag")

    with layout.panel("Overdue", "Past their date and still open, oldest first.", key="cal_overdue"):
        if not overdue:
            st.caption("Nothing overdue. 🎉")
        item_list(overdue[:OVERDUE_MAX], prefix="od", dated=True)
        if len(overdue) > OVERDUE_MAX:
            st.caption(f"…and {len(overdue) - OVERDUE_MAX} more.")
