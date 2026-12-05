"""PEOPLE: everyone you've been in touch with. Search, filter, then open someone's page."""

from collections import Counter

import streamlit as st

from webapp import cards, data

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

people = data.people()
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
