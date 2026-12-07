"""APPLICATIONS: every job application on one board, grouped by status.

The morning run fills this in from recruiting emails (see applications.py); you can
also add one by hand, move it to another status, or add a note. Listings you Save in
the Finder show up under Interested until you apply. Stat tiles on top; a side panel
with the pipeline funnel, applications waiting 2+ weeks, and upcoming deadlines.
"""

from datetime import date, timedelta

import pandas as pd
import streamlit as st

from applications import ACTIVE, CLOSED, SAVED, STATUSES, stats
from config import GHOSTED_AFTER_DAYS, WAITING_DAYS
from webapp import cards, data, layout
from webapp.empty import empty_state


LABELS = {s: s.title() for s in STATUSES}
FUNNEL = ["applied", "assessment", "interview", "offer"]   # stages, in order
DEADLINE_DAYS = 21          # upcoming deadlines this far ahead
SIDE_MAX = 6                # rows per side-panel list
ICONS = {"interested": ":material/bookmark:", "applied": ":material/send:", "assessment": ":material/quiz:",
         "interview": ":material/record_voice_over:", "offer": ":material/celebration:",
         "rejected": ":material/block:", "withdrawn": ":material/undo:",
         "ghosted": ":material/visibility_off:"}

today = data.today()
cards.page_header("Applications")
state = st.session_state
if state.get("app_toast"):
    st.toast(state.pop("app_toast"), icon=":material/check_circle:")

apps = data.applications()
companies_by_id = data.companies_by_id()
notes_by_app = data.application_notes()
# Interested ones came from a Finder listing, which may have a deadline.
deadlines = ({r["id"]: r.get("deadline") for r in data.listings()}
             if any(a["status"] in SAVED for a in apps) else {})
for a in apps:
    a["company_name"] = (companies_by_id.get(a["company_id"]) or {}).get("name") or "Unknown company"


# ---- Actions ------------------------------------------------------------------

@st.dialog("Add application", width="medium")
def add_dialog():
    with st.form("app_add_form", border=False):
        company = st.text_input("Company", placeholder="e.g. Fidelity")
        role = st.text_input("Role", placeholder="e.g. Data Analyst Intern")
        with st.container(horizontal=True):
            status = st.selectbox("Status", ACTIVE + CLOSED + SAVED, format_func=LABELS.get)
            applied = st.date_input("Applied", value=today, max_value=today, format="MM/DD/YYYY")
        location = st.text_input("Location (optional)", placeholder="e.g. Boston, MA")
        with st.container(horizontal=True):
            next_step = st.text_input("Next step (optional)", placeholder="e.g. HireVue interview")
            due = st.date_input("Due (optional)", value=None, format="MM/DD/YYYY")
        link = st.text_input("Portal link (optional)", placeholder="https://...")
        if st.form_submit_button("Save", type="primary", width="stretch", icon=":material/save:"):
            if not company.strip() or not role.strip():
                st.error("Company and role are required.")
                return
            if link.strip() and not link.strip().startswith("https://"):
                st.error("The portal link must start with https://")
                return
            _, created = data.add_application(company.strip(), role.strip(), status, applied,
                                              location=location.strip(), next_step=next_step.strip(),
                                              next_step_due=due, portal_link=link.strip())
            state.app_toast = (f"Added {company.strip()} · {role.strip()}" if created
                               else f"Updated your existing {company.strip()} application")
            st.rerun()


def _move(app):
    """Status menu picked (runs before the page redraws)."""
    status = state.get(f"app_move_{app['id']}")
    if status:
        data.set_application_status(app, status)
        st.toast(f"{app['company_name']} → {LABELS[status]}", icon=":material/check_circle:")


def _save_note(app):
    key = f"app_note_{app['id']}"
    text = (state.get(key) or "").strip()
    if text:
        data.add_application_note(app, text)
        state[key] = ""
        st.toast("Note saved", icon=":material/check_circle:")


def _step_done(app):
    data.finish_next_step(app["id"])
    st.toast(f"Done: {app.get('next_step') or 'next step'}", icon=":material/check_circle:")


# ---- Cards --------------------------------------------------------------------

def short(day_iso):
    return cards.short_date(date.fromisoformat(day_iso[:10]), today)


def app_card(a):
    with st.container(border=True, gap="xsmall"):
        st.markdown(f"**{cards.safe(a['company_name'])}**")
        st.caption(" · ".join(cards.safe(x) for x in (a["role"], a.get("location")) if x))
        if a["status"] in SAVED:
            due = deadlines.get(a.get("listing_id"))
            st.caption(f"Saved {cards.days_ago(a.get('last_update_date'), today)}"
                       + (f" · apply by {short(due)}" if due else "") + " · not applied yet")
        else:
            applied = short(a["applied_date"]) if a.get("applied_date") else "?"
            st.caption(f"Applied {applied} · updated {cards.days_ago(a.get('last_update_date'), today)}")
        if a["status"] in ACTIVE and (a.get("next_step") or a.get("next_step_due")):
            step = cards.safe(a.get("next_step") or "Next step")
            due = a.get("next_step_due")
            when = ""
            if due:
                late = date.fromisoformat(due) < today
                when = f" · {'overdue, ' if late else ''}due {short(due)}"
                when = f":red[{when}]" if late else when
            st.markdown(f":violet[:material/flag:] {step}{when}")

        notes = notes_by_app.get(a["id"], [])
        with st.container(horizontal=True, gap="xsmall"):
            st.menu_button("Status", [s for s in STATUSES if s != a["status"]], format_func=LABELS.get,
                           key=f"app_move_{a['id']}", on_click=_move, args=(a,),
                           icon=":material/swap_horiz:", type="tertiary")
            with st.popover(f"Notes ({len(notes)})" if notes else "Note", icon=":material/edit_note:",
                            type="tertiary"):
                for n in notes[:5]:
                    st.caption(f"{short(n['created_at'])}: {cards.safe(n['text'])}")
                st.text_area("New note", key=f"app_note_{a['id']}", height=90,
                             placeholder="e.g. recruiter said decisions by mid-Jan")
                st.button("Save note", key=f"app_note_save_{a['id']}", on_click=_save_note, args=(a,),
                          type="primary")
            if a.get("next_step") and a["status"] in ACTIVE:
                st.button("Step done", key=f"app_step_{a['id']}", on_click=_step_done, args=(a,),
                          icon=":material/check:", type="tertiary")
            if (a.get("portal_link") or "").startswith("https://"):
                st.link_button("Portal", a["portal_link"], icon=":material/open_in_new:", type="tertiary")


if not apps:
    if empty_state("applications", "work", "Track your job applications",
                   "Every application on one board, from Applied to Offer. The morning run adds "
                   "them from recruiting emails, or you can add one yourself.",
                   "Add an application", button_icon=":material/add:"):
        add_dialog()
    st.stop()

# ---- Stat tiles -----------------------------------------------------------------
s = stats(apps, today)
counted = [a for a in apps if a["status"] not in ("withdrawn", "interested")]
offers = sum(a.get("furthest_status") == "offer" for a in counted)
# Heard back: got past Applied, or a rejection. Ghosted and still-waiting ones didn't.
heard = sum(a.get("furthest_status") in FUNNEL[1:] or a["status"] == "rejected" for a in counted)


def pct(n, d):
    return f"{round(100 * n / d)}%" if d else "–"


layout.stat_tiles([
    {"label": "Active", "value": s["active"],
     "hint": f"{s['waiting']} to follow up" if s["waiting"] else "none waiting long",
     "color": "orange" if s["waiting"] else "gray",
     "help": f"Applied, Assessment, Interview and Offer. To follow up = still at Applied with no news "
             f"for {WAITING_DAYS}+ days (see Waiting {WAITING_DAYS}+ days)."},
    {"label": "Interviews", "value": s["interviews"],
     "hint": f"{pct(s['interviews'], s['counted'])} of applied" if s["counted"] else "none applied yet",
     "help": "Applications that reached an interview (or an offer). Withdrawn ones don't count."},
    {"label": "Offers", "value": offers,
     "hint": f"from {s['interviews']} interview{'s' if s['interviews'] != 1 else ''}" if s["interviews"]
     else "no interviews yet", "color": "green" if offers else "gray"},
    {"label": "Response rate", "value": pct(heard, len(counted)),
     "hint": f"{heard} of {len(counted)} heard back" if counted else "none applied yet",
     "help": "Heard back = an assessment, interview, offer or rejection. Ghosted and still-waiting "
             "applications haven't."},
])

main, side = layout.split()

with main:
    # ---- Toolbar ------------------------------------------------------------------
    with st.container(horizontal=True, vertical_alignment="center"):
        search = st.text_input("Search applications", placeholder="Search company or role",
                               type="search", live="300ms", key="app_search",
                               label_visibility="collapsed", icon=":material/search:")
        if st.button("Add", icon=":material/add:", type="primary", key="app_add"):
            add_dialog()

    words = search.lower().split()
    shown = [a for a in apps
             if all(w in f"{a['company_name']} {a['role']} {a.get('location') or ''}".lower() for w in words)]
    shown.sort(key=lambda a: a.get("last_update_date") or a.get("applied_date") or "", reverse=True)

    if not shown:
        st.info("Nothing matches your search.")

    # Saved from the Finder (not applied yet) first, then the active statuses side by side;
    # closed ones tucked into expanders below.
    interested = [a for a in shown if a["status"] in SAVED]
    if interested:
        with st.expander(f"Interested ({len(interested)})", icon=ICONS["interested"], expanded=True):
            st.caption("Saved from the Finder. Move one to Applied once you've applied (or it moves by "
                       "itself when the application email arrives).")
            with st.grid(2, gap="small", min_column_width=260):
                for a in interested:
                    app_card(a)
    if shown:
        for col, status in zip(st.columns(len(ACTIVE), gap="small"), ACTIVE):
            group = [a for a in shown if a["status"] == status]
            with col:
                st.markdown(f"{ICONS[status]} **{LABELS[status]}** ({len(group)})")
                for a in group:
                    app_card(a)
        for status in CLOSED:
            group = [a for a in shown if a["status"] == status]
            if group:
                with st.expander(f"{LABELS[status]} ({len(group)})", icon=ICONS[status]):
                    for a in group:
                        app_card(a)

    st.caption(f"Showing {len(shown)} of {len(apps)}. Ghosted = no news for {GHOSTED_AFTER_DAYS}+ days.")


# ---- Side panel ------------------------------------------------------------------

def funnel_panel():
    """How many applications reached each stage (or further)."""
    reached = [sum(a.get("furthest_status") in FUNNEL[k:] for a in counted) for k in range(len(FUNNEL))]
    reached[0] = len(counted)          # everything counted was applied to
    with layout.panel("Pipeline", "How far your applications got. Each bar counts those that "
                      "reached that stage or further.", key="app_funnel"):
        if not counted:
            st.caption("Nothing applied to yet. Saved listings start counting once you apply.")
            return
        df = pd.DataFrame({"stage": [LABELS[f] for f in FUNNEL], "count": reached,
                           "label": [f"{n} ({pct(n, reached[0])})" for n in reached]})
        st.echarts_chart({
            "dataset": {"source": df},
            "grid": {"left": 8, "right": 64, "top": 4, "bottom": 4, "containLabel": True},
            "xAxis": {"type": "value", "show": False, "max": max(reached[0], 1)},
            "yAxis": {"type": "category", "inverse": True, "axisTick": {"show": False},
                      "axisLine": {"show": False}},
            "tooltip": {"trigger": "item", "formatter": "{@stage}: {@label}"},
            "series": [{"type": "bar", "encode": {"x": "count", "y": "stage"}, "barWidth": "60%",
                        "label": {"show": True, "position": "right", "formatter": "{@label}"}}],
        }, height=160, key="app_funnel_chart",
            alt=f"Pipeline: {reached[0]} applied, {reached[1]} reached assessment, "
                f"{reached[2]} reached interview, {reached[3]} got an offer")


def waiting_panel():
    """Still at Applied with no news for WAITING_DAYS+ days, longest first."""
    cutoff = (today - timedelta(days=WAITING_DAYS)).isoformat()
    waiting = sorted((a for a in apps if a["status"] == "applied"
                      and (a.get("last_update_date") or a.get("applied_date") or "9999") <= cutoff),
                     key=lambda a: a.get("last_update_date") or a.get("applied_date"))
    with layout.panel(f"Waiting {WAITING_DAYS}+ days", "No news since you applied. A short, polite "
                      "follow-up to the recruiter often gets an answer.", key="app_waiting"):
        if not waiting:
            st.caption("Nothing waiting that long. 👍")
            return
        for a in waiting[:SIDE_MAX]:
            last = a.get("last_update_date") or a.get("applied_date")
            quiet = (today - date.fromisoformat(last[:10])).days
            with st.container(horizontal=True, vertical_alignment="center", gap="small"):
                with st.container(gap=None, width="stretch"):
                    st.markdown(f"**{cards.safe(a['company_name'])}**")
                    st.caption(f"{cards.safe(a['role'])} · {quiet} days quiet")
                with st.popover("Follow up", icon=":material/mail:", type="tertiary"):
                    applied = date.fromisoformat(a["applied_date"]) if a.get("applied_date") else None
                    when = f" on {applied:%B} {applied.day}" if applied else ""
                    st.caption("A follow-up you can copy and send to the recruiter or hiring team:")
                    st.code(f"Hi, I applied for the {a['role']} role{when} and wanted to check in on the "
                            f"timeline. I'm still very interested in {a['company_name']} and happy to "
                            "share anything else that would help. Thank you!",
                            language=None, wrap_lines=True)
        if len(waiting) > SIDE_MAX:
            st.caption(f"…and {len(waiting) - SIDE_MAX} more.")


def deadlines_panel():
    """Next steps due soon (and overdue ones), plus deadlines of listings you saved."""
    horizon = today + timedelta(days=DEADLINE_DAYS)
    rows = []
    for a in apps:
        if a["status"] in ACTIVE and a.get("next_step_due"):
            due = date.fromisoformat(a["next_step_due"])
            if due <= horizon:
                rows.append((due, a["company_name"], a.get("next_step") or "Next step"))
        elif a["status"] in SAVED and deadlines.get(a.get("listing_id")):
            due = date.fromisoformat(deadlines[a["listing_id"]])
            if today <= due <= horizon:
                rows.append((due, a["company_name"], f"Apply: {a['role']}"))
    rows.sort()
    with layout.panel("Upcoming deadlines", f"Next steps and saved-listing deadlines in the next "
                      f"{DEADLINE_DAYS} days.", key="app_deadlines"):
        if not rows:
            st.caption("No deadlines coming up.")
            return
        for due, company, what in rows[:SIDE_MAX]:
            left = (due - today).days
            when = ("overdue" if left < 0 else "today" if left == 0 else "tomorrow" if left == 1
                    else cards.short_date(due, today))
            color = "red" if left <= 2 else "gray"
            st.markdown(f":{color}[{when}] · **{cards.safe(company)}** · {cards.safe(what)}")
        if len(rows) > SIDE_MAX:
            st.caption(f"…and {len(rows) - SIDE_MAX} more (Calendar shows them all).")


with side:
    funnel_panel()
    waiting_panel()
    deadlines_panel()
