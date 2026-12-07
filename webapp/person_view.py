"""One person's details and buttons, shared by the person page and the Brain side panel.

The full page is a dashboard: stat tiles, then notes and the timeline on the left and a
side panel with warmth over time, their company (and who else you know there) and
their tasks. The Brain side panel keeps the single narrow column.
"""

import re
from contextlib import nullcontext
from datetime import date, timedelta

import pandas as pd
import streamlit as st

import warmth
from briefing import fmt_day
from people import _fallback_line
from webapp import cards, data, layout

INTERACTION_LABELS = {
    "email_in": ("📧", "Email from them"),
    "linkedin_message": ("💬", "LinkedIn message"),
    "coffee_chat": ("☕", "Coffee chat"),
    "call": ("📞", "Call"),
    "event": ("🎟️", "Met at an event"),
    "application_update": ("💼", "Application update"),
    "note": ("📝", "Note"),
    "reply_sent": ("↩️", "You replied"),
    "connection": ("🤝", "Connected"),
    "other": ("✅", "Contact"),
}
# What you can log by hand from this page.
CONTACT_KINDS = ["coffee_chat", "call", "reply_sent", "event", "other"]
TIMELINE_SHOWN = 15
HISTORY_DAYS = 180        # warmth over time: this far back (or since you met)
TREND_DAYS = 30           # the warmth tile compares with this many days ago
OTHERS_MAX = 5            # others you know at their company
BADGE_UNSAFE = r"[^\w &+#/.-]"


def render(person, in_panel=False):
    """Draw everything about one person. in_panel: the narrower Brain side panel
    (smaller header, no refresh button)."""
    today = data.today()
    pid = person["id"]
    company = cards.company_name(person, data.companies_by_id())

    # ---- Callbacks (save, then the page redraws with fresh data) --------------------------
    def _set_importance():
        level = st.session_state[f"imp_{pid}"]
        if level and level != person.get("importance"):
            data.set_importance(pid, level)
            st.toast(f"Importance set to {cards.stars(level)}")

    def _add_note():
        text = (st.session_state.get(f"note_{pid}") or "").strip()
        if text:
            data.add_note(pid, person.get("company_id"), text)
            st.session_state[f"note_{pid}"] = ""
            st.toast("📝 Note saved")

    def _log_contact():
        kind = st.session_state[f"ckind_{pid}"]
        summary = (st.session_state.get(f"csum_{pid}") or "").strip() or INTERACTION_LABELS[kind][1]
        data.log_contact(pid, summary=summary, kind=kind, day=st.session_state[f"cday_{pid}"])
        st.session_state[f"csum_{pid}"] = ""
        st.toast(f"Logged: {summary}")

    # ---- Header -----------------------------------------------------------------
    if in_panel:
        st.subheader(cards.safe(person["name"]), anchor=False)
        st.page_link("app_pages/person.py", label="Open full page", icon=":material/open_in_new:",
                     query_params={"id": str(pid)})
    else:
        cards.page_header(cards.safe(person["name"]))
    who = " · ".join(cards.safe(x) for x in (person.get("role"), company) if x)
    st.caption(" · ".join(x for x in (who, cards.safe(person.get("email"))) if x) or "No details yet")
    topics = data.person_topic_names(pid)
    linkedin_url = person.get("linkedin_url") or ""
    if topics or linkedin_url.startswith("https://www.linkedin.com/"):
        with st.container(horizontal=True, vertical_alignment="center", gap="small"):
            if topics:   # plain characters only inside a badge, so a name can't break the markdown
                st.markdown(" ".join(f":violet-badge[{re.sub(BADGE_UNSAFE, '', t)}]" for t in topics))
            if linkedin_url.startswith("https://www.linkedin.com/"):
                st.link_button("LinkedIn", linkedin_url, icon=":material/open_in_new:", type="tertiary")

    timeline = sorted((i for i in data.interactions() if i.get("person_id") == pid),
                      key=lambda i: (i["date"], i["id"]), reverse=True)
    tasks = sorted((t for t in data.open_tasks() if t.get("person_id") == pid),
                   key=lambda t: cards.priority_key(t, today))
    if in_panel:
        with st.container(horizontal=True):
            st.metric("Warmth", person["warmth"], delta=person["warmth_band"], delta_color="off",
                      delta_arrow="off", border=True)
            st.metric("Last contact", cards.days_ago(person.get("last_contact_date"), today), border=True)
        main = side = nullcontext()
    else:
        _tiles(person, timeline, tasks, today)
        main, side = layout.split()
    with main:
        # ---- Buttons ----------------------------------------------------------------
        with st.container(horizontal=True, gap="small"):
            with st.popover(f"Importance {cards.stars(person.get('importance'))}", icon=":material/star:"):
                st.segmented_control(
                    "Importance", [1, 2, 3], default=person.get("importance") or 1, required=True,
                    format_func=lambda n: {1: "★ Normal", 2: "★★ Important", 3: "★★★ Key"}[n],
                    key=f"imp_{pid}", on_change=_set_importance,
                )
            with st.popover("Add note", icon=":material/edit_note:"):
                st.text_area("Note", key=f"note_{pid}", placeholder="What did you learn? What to remember?")
                st.button("Save note", key=f"savenote_{pid}", on_click=_add_note, type="primary",
                          width="stretch")
            with st.popover("Log contact", icon=":material/check_circle:"):
                st.selectbox("What", CONTACT_KINDS, format_func=lambda k: INTERACTION_LABELS[k][1],
                             key=f"ckind_{pid}")
                st.date_input("When", value=today, max_value=today, key=f"cday_{pid}", format="MM/DD/YYYY")
                st.text_input("Summary (optional)", key=f"csum_{pid}", placeholder="e.g. Talked about the data team")
                st.button("Save contact", key=f"savecontact_{pid}", on_click=_log_contact, type="primary",
                          width="stretch")
            st.page_link("app_pages/log_chat.py", label="Log a chat", icon=":material/forum:",
                         query_params={"person": str(pid)})

        # ---- How we met + check-in line -----------------------------------------------
        if person.get("how_we_met"):
            st.markdown(f"**How we met:** {cards.safe(person['how_we_met'])}")

        saved = {r["id"]: r for r in (data.latest_briefing() or {}).get("reconnect") or []}
        line = (saved.get(pid) or {}).get("check_in_line") or _fallback_line({**person, "company": company})
        st.markdown("**Check-in line**")
        st.code(line, language=None, wrap_lines=True)

        if in_panel:
            _tasks_and_apps(person, company, tasks, today)
        _notes_and_timeline(person, timeline, today)
    if not in_panel:
        with side:
            _warmth_chart(person, timeline, today)
            _company_card(person, company, today)
            _tasks_panel(tasks, today)


def _tasks_and_apps(person, company, tasks, today):
    """The Brain side panel: open tasks, then applications at their company."""
    if tasks:
        st.subheader(f"Open tasks ({len(tasks)})")
        people_by_id = data.people_by_id()
        for t in tasks:
            cards.task_card(t, today, people_by_id, compact=True)

    # ---- Applications at their company --------------------------------------------
    if person.get("company_id"):
        apps = [a for a in data.applications() if a.get("company_id") == person["company_id"]]
        st.subheader(f"Applications at {cards.safe(company)} ({len(apps)})")
        if not apps:
            st.caption("None yet.")
        for a in apps:
            step = ""
            if a.get("next_step"):
                due = f" (by {fmt_day(date.fromisoformat(a['next_step_due']))})" if a.get("next_step_due") else ""
                step = f" · next: {cards.safe(a['next_step'])}{due}"
            st.markdown(f"💼 **{cards.safe(a['role'])}** · {a['status']}{step}")



def _notes_and_timeline(person, timeline, today):
    pid = person["id"]
    notes = data.person_notes(pid)
    st.subheader(f"Notes ({len(notes) + bool(person.get('notes'))})")
    if not notes and not person.get("notes"):
        st.caption("No notes yet. Use **Add note** above.")
    for n in notes:
        with st.container(border=True, gap="xsmall"):
            st.caption(cards.short_date(date.fromisoformat(n["created_at"][:10]), today))
            st.markdown(cards.safe(n["text"]))
    if person.get("notes"):   # older free-text notes saved on the person
        with st.container(border=True, gap="xsmall"):
            st.caption("Earlier")
            st.markdown(cards.safe(person["notes"]))

    st.subheader(f"Timeline ({len(timeline)})")
    if not timeline:
        st.caption("No interactions logged yet.")

    def timeline_rows(rows):
        for i in rows:
            icon, label = INTERACTION_LABELS.get(i["type"], ("•", i["type"]))
            summary = f" — {cards.safe(i['summary'])}" if i.get("summary") else ""
            st.markdown(f"{icon} **{cards.short_date(date.fromisoformat(i['date']), today)}** · {label}{summary}")

    timeline_rows(timeline[:TIMELINE_SHOWN])
    if len(timeline) > TIMELINE_SHOWN:
        with st.expander(f"Older ({len(timeline) - TIMELINE_SHOWN})"):
            timeline_rows(timeline[TIMELINE_SHOWN:])


# ---- Full page only ----------------------------------------------------------------

def _tiles(person, timeline, tasks, today):
    """Warmth (and its change), last contact, touchpoints, open tasks."""
    before = warmth.warmth_score(person, timeline, today - timedelta(days=TREND_DAYS))
    last = person.get("last_contact_date")
    latest = timeline[0] if timeline else None
    late = sum(bool(t.get("due")) and t["due"] < today.isoformat() for t in tasks)
    nxt = min((t["due"] for t in tasks if t.get("due") and t["due"] >= today.isoformat()), default=None)
    layout.stat_tiles([
        {"label": f"Warmth · {person['warmth_band']}", "value": person["warmth"],
         "trend": person["warmth"] - before, "since": f"in {TREND_DAYS} days",
         "help": "0 (frozen) to 100 (hot), from how recently and how often you've been in touch, "
                 "their importance, and whether it goes both ways."},
        {"label": "Last contact", "value": cards.days_ago(last, today),
         "hint": INTERACTION_LABELS.get(latest["type"], ("", "Contact"))[1] if latest and latest["date"][:10] == (last or "")[:10]
         else cards.short_date(date.fromisoformat(last[:10]), today) if last else "not yet"},
        {"label": "Touchpoints", "value": person.get("interactions_90d") or 0,
         "hint": f"{len(timeline)} in all", "help": "Chats, emails, messages and events in the last 90 days."},
        {"label": "Open tasks", "value": len(tasks),
         "hint": f"{late} overdue" if late else
         f"next due {cards.short_date(date.fromisoformat(nxt), today)}" if nxt else "nothing due",
         "color": "red" if late else "gray"},
    ])


def _warmth_chart(person, timeline, today):
    """Warmth week by week, from when you first had contact (at most HISTORY_DAYS back)."""
    dates = [date.fromisoformat(i["date"][:10]) for i in timeline]
    if person.get("last_contact_date"):
        dates.append(date.fromisoformat(person["last_contact_date"][:10]))
    with layout.panel("Warmth over time", f"Week by week, the last {HISTORY_DAYS // 30} months.",
                      key="person_warmth"):
        if not dates:
            st.caption("No contact logged yet. Log a chat and this fills in.")
            return
        start = max(min(dates), today - timedelta(days=HISTORY_DAYS))
        days = [today - timedelta(weeks=w) for w in range((today - start).days // 7, -1, -1)]
        df = pd.DataFrame({"day": [f"{d.month}/{d.day}" for d in days],
                           "warmth": [warmth.warmth_score(person, timeline, d) for d in days]})
        st.echarts_chart({
            "dataset": {"source": df},
            "grid": {"left": 4, "right": 12, "top": 12, "bottom": 4, "containLabel": True},
            "xAxis": {"type": "category", "boundaryGap": False, "axisTick": {"show": False}},
            "yAxis": {"type": "value", "min": 0, "max": 100, "interval": 25,
                      "splitLine": {"lineStyle": {"opacity": 0.25}}},
            "tooltip": {"trigger": "axis"},
            "series": [{"type": "line", "name": "Warmth", "encode": {"x": "day", "y": "warmth"},
                        "smooth": True, "showSymbol": False, "color": person.get("warmth_color"),
                        "areaStyle": {"opacity": 0.15}}],
        }, height=180, key="person_warmth_chart",
            alt=f"{person['name']}'s warmth went from {df['warmth'].iloc[0]} on {df['day'].iloc[0]} "
                f"to {df['warmth'].iloc[-1]} today")


def _company_card(person, company, today):
    """Their company: who else you know there, and your applications there."""
    cid = person.get("company_id")
    with layout.panel(cards.safe(company) if company else "Company", key="person_company"):
        if not cid:
            st.caption("No company linked yet. It comes from their email domain or LinkedIn.")
            return
        info = data.companies_by_id().get(cid) or {}
        tags = ([f":gray-badge[{re.sub(BADGE_UNSAFE, '', info['industry'])}]"] if info.get("industry") else []) \
            + ([":green-badge[Target company]"] if info.get("is_target") else [])
        if tags:
            st.markdown(" ".join(tags))
        others = sorted((p for p in data.people() if p.get("company_id") == cid and p["id"] != person["id"]),
                        key=lambda p: -p["warmth"])
        st.caption(f"Others you know there ({len(others)})" if others else "No one else you know there yet.")
        for p in others[:OTHERS_MAX]:     # a link to this same page would show as "current"
            st.button(p["name"], key=f"person_other_{p['id']}", icon=":material/person:", type="tertiary",
                      on_click=st.query_params.update, kwargs={"id": str(p["id"])})
            st.caption(" · ".join(x for x in (cards.safe(p.get("role")) if p.get("role") else None,
                                              cards.warmth_dot(p)) if x))
        if len(others) > OTHERS_MAX:
            st.caption(f"…and {len(others) - OTHERS_MAX} more in People.")
        apps = [a for a in data.applications() if a.get("company_id") == cid]
        if apps:
            st.caption(f"Your applications there ({len(apps)})")
            for a in apps:
                due = (f" · next: {cards.safe(a['next_step'])}" if a.get("next_step") and a["status"] != "rejected"
                       else "")
                st.markdown(f":violet[:material/work:] {cards.safe(a['role'])} · {a['status'].title()}{due}")


def _tasks_panel(tasks, today):
    with layout.panel("Their tasks", key="person_tasks"):
        if not tasks:
            st.caption("Nothing open with them.")
            return
        people_by_id = data.people_by_id()
        for t in tasks:
            cards.task_card(t, today, people_by_id, compact=True)
