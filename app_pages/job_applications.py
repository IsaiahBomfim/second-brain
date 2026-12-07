"""APPLICATIONS: every job application on one board, grouped by status.

The morning run fills this in from recruiting emails (see applications.py); you can
also add one by hand, move it to another status, or add a note. Listings you Save in
the Finder show up under Interested until you apply.
"""

from datetime import date

import streamlit as st

from applications import ACTIVE, CLOSED, SAVED, STATUSES, stats
from config import GHOSTED_AFTER_DAYS, WAITING_DAYS
from webapp import cards, data
from webapp.empty import empty_state


LABELS = {s: s.title() for s in STATUSES}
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


if not apps:
    if empty_state("applications", "work", "Track your job applications",
                   "Every application on one board, from Applied to Offer. The morning run adds "
                   "them from recruiting emails, or you can add one yourself.",
                   "Add an application", button_icon=":material/add:"):
        add_dialog()
    st.stop()

# ---- Stats --------------------------------------------------------------------
s = stats(apps, today)
rate = f"{round(100 * s['interviews'] / s['counted'])}%" if s["counted"] else "–"
with st.grid(3, gap="small", min_column_width=90):
    st.metric("Active", s["active"], border=True)
    st.metric("Interviews", rate, border=True)
    st.metric("Waiting", s["waiting"], border=True)
st.caption(f"Interviews: {s['interviews']} of {s['counted']} applications got one (withdrawn don't count). "
           f"Waiting: still at Applied with no news for {WAITING_DAYS}+ days.")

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
