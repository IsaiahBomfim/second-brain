"""PEOPLE: everyone you've been in touch with. Search, filter, then open someone's page."""

from collections import Counter

import streamlit as st

import linkedin
from webapp import cards, data
from webapp.empty import LINKEDIN_FLAG, empty_state

PAGE_SIZE = 20
SORTS = {
    "Importance": lambda p: (-(p.get("importance") or 1), p["warmth"]),
    "Coldest first": lambda p: (p["warmth"], -(p.get("importance") or 1)),
    "Warmest first": lambda p: (-p["warmth"], -(p.get("importance") or 1)),
    "Longest since contact": lambda p: (p.get("last_contact_date") or "0000-00-00"),
    "Name": lambda p: p["name"].lower(),
}

today = data.today()
cards.page_header("People")
if st.session_state.get("people_toast"):
    st.toast(st.session_state.pop("people_toast"), icon=":material/check_circle:")


@st.dialog("Import LinkedIn connections", width="medium")
def linkedin_dialog():
    with st.expander("How to get the file from LinkedIn", icon=":material/help:"):
        st.markdown(
            "1. On LinkedIn, click your photo (**Me**) → **Settings & Privacy**.\n"
            "2. Open **Data privacy** → **Get a copy of your data**.\n"
            "3. Choose **Want something in particular?**, tick only **Connections**, then "
            "**Request archive** (you may need to enter your password).\n"
            "4. LinkedIn emails you when it's ready, usually within 10 minutes. Download the "
            "zip from that email (or the same settings page) and unzip it.\n"
            "5. Upload **Connections.csv** here.\n\n"
            "Emails are only included for connections who allow it, so many will be blank."
        )
    upload = st.file_uploader("Connections.csv", type="csv", key="li_file")
    if upload is None:
        st.caption("Nothing is saved until you press **Import**. Re-importing a newer export is "
                   "safe: people you already have are updated, never duplicated.")
        return
    try:
        plan = data.plan_linkedin_import(upload.getvalue())
    except ValueError as exc:
        st.error(str(exc))
        return
    s = linkedin.summarize(plan)
    if not s["total"]:
        st.warning("That file has no connections in it.")
        return
    st.markdown(f"**{s['total']:,}** connections: **{s['new']:,}** new people and **{s['matched']:,}** "
                "you already have (for those, only blank details get filled in).")
    st.caption("New people start at importance ★☆☆ with “LinkedIn connection, <date>” as how you met. "
               "Their topics are added by the next morning run (or run `python main.py --topics`).")
    if st.button("Import", type="primary", icon=":material/upload:", key="li_import", width="stretch"):
        with st.spinner("Saving your connections…"):
            stats = data.import_linkedin(plan)
        st.session_state.people_toast = (
            f"Imported: {stats['added']:,} new, {stats['updated']:,} updated, "
            f"{stats['connections']:,} connections logged")
        st.rerun()


# Sent here by "Import LinkedIn" on the welcome screen or another page's empty state.
if st.session_state.pop(LINKEDIN_FLAG, False):
    linkedin_dialog()

people = data.people()
if not people:
    if empty_state("people", "group", "Everyone you know, in one place",
                   "People shows who you've talked to, how warm each connection is, and who's going "
                   "cold. Start by importing your LinkedIn connections (takes about a minute).",
                   "Import LinkedIn", button_icon=":material/upload_file:"):
        linkedin_dialog()
    st.stop()
companies_by_id = data.companies_by_id()
open_tasks = Counter(t["person_id"] for t in data.open_tasks() if t.get("person_id"))
for p in people:
    p["company_name"] = cards.company_name(p, companies_by_id)

# ---- Search and filters ------------------------------------------------------
search = st.text_input("Search people", placeholder="Search name, company, role or email",
                       type="search", live="300ms", key="people_search",
                       label_visibility="collapsed", icon=":material/search:")

active_filters = sum(bool(st.session_state.get(k)) for k in ("people_imp", "people_company"))
with st.container(horizontal=True, vertical_alignment="center"):
    cold_only = st.toggle("Cold only", key="people_cold", help="Warmth under 35 (cold or frozen)")
    with st.popover(f"Filters ({active_filters})" if active_filters else "Filters",
                    icon=":material/filter_list:"):
        levels = st.pills("Importance", [3, 2, 1], selection_mode="multi", format_func=cards.stars,
                          key="people_imp")
        company_options = sorted({p["company_name"] for p in people if p["company_name"]}, key=str.lower)
        companies = st.multiselect("Company", company_options, key="people_company")
        sort = st.selectbox("Sort by", list(SORTS), key="people_sort")
    if st.button("Import LinkedIn", icon=":material/upload_file:", key="people_import"):
        linkedin_dialog()

# Cheap filtering on the cached list (no database calls).
words = search.lower().split()
shown = [
    p for p in people
    if all(w in " ".join(str(p.get(f) or "") for f in ("name", "company_name", "role", "email")).lower()
           for w in words)
    and (not cold_only or p["warmth_band"] in ("cold", "frozen"))
    and (not levels or (p.get("importance") or 1) in levels)
    and (not companies or p["company_name"] in companies)
]
shown.sort(key=SORTS[sort])

st.caption(f"{len(shown)} of {len(people)} people")
if not shown:
    st.info("No one matches. Try clearing the search or filters.")

# ---- List (paged, so long lists stay fast on a phone) -----------------------------
pages = max(1, -(-len(shown) // PAGE_SIZE))
page_slot = st.container()
page = st.pagination(pages, key="people_page") if pages > 1 else 1
start = (page - 1) * PAGE_SIZE

with page_slot:
    for p in shown[start:start + PAGE_SIZE]:
        with st.container(border=True, gap="xsmall"):
            with st.container(horizontal=True, vertical_alignment="center"):
                st.markdown(f"**{cards.safe(p['name'])}** {cards.stars(p.get('importance'))}",
                            width="stretch")
                st.page_link("app_pages/person.py", label="Open", icon=":material/chevron_right:",
                             icon_position="right", query_params={"id": str(p["id"])})
            who = " · ".join(cards.safe(x) for x in (p.get("role"), p["company_name"]) if x)
            if who:
                st.caption(who)
            tasks = open_tasks.get(p["id"], 0)
            st.caption(
                f"Last contact {cards.days_ago(p.get('last_contact_date'), today)} · "
                f"warmth {p['warmth']} {cards.warmth_dot(p)}"
                + (f" · {tasks} open task{'s' if tasks != 1 else ''}" if tasks else "")
            )
