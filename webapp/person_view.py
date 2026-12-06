"""One person's details and buttons, shared by the person page and the Brain side panel."""

import re
from datetime import date

import streamlit as st

from briefing import fmt_day
from people import _fallback_line
from webapp import cards, data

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

    with st.container(horizontal=True):
        st.metric("Warmth", person["warmth"], delta=person["warmth_band"], delta_color="off",
                  delta_arrow="off", border=True)
        st.metric("Last contact", cards.days_ago(person.get("last_contact_date"), today), border=True)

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

    # ---- Open tasks -------------------------------------------------------------
    tasks = sorted((t for t in data.open_tasks() if t.get("person_id") == pid),
                   key=lambda t: cards.priority_key(t, today))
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

    # ---- Notes --------------------------------------------------------------------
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

    # ---- Interactions timeline ------------------------------------------------------
    timeline = sorted((i for i in data.interactions() if i.get("person_id") == pid),
                      key=lambda i: (i["date"], i["id"]), reverse=True)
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
