"""PEOPLE: everyone you've been in touch with. Search, filter, then open someone's page.

Dashboard: stat tiles on top, the list on the left, and a side panel with how your
network splits by warmth, who drops a warmth level this week if you don't reach out,
the companies where you know the most people, and who you added most recently.
"""

from collections import Counter
from datetime import date, timedelta

import pandas as pd
import streamlit as st

import linkedin
import warmth
from config import COLD_AFTER_DAYS, COLD_MIN_IMPORTANCE, WARMTH_BANDS
from design import WARMTH
from webapp import access, cards, data, layout
from webapp.empty import LINKEDIN_FLAG, empty_state

PAGE_SIZE = 20
SIDE_MAX = 5              # rows per side-panel list
COOLING_DAYS = 7          # "cooling this week": drops a warmth level within this many days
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
    if access.is_viewer():      # viewer access never imports anything
        st.info("Importing is turned off for viewer access. The demo network is already loaded.")
        return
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


def _days_since(day_iso):
    return (today - date.fromisoformat(day_iso[:10])).days if day_iso else None


# ---- Stat tiles ------------------------------------------------------------------
# Going cold: the people the briefing's reconnect list watches (important, and quiet).
going_cold = [p for p in people if (p.get("importance") or 1) >= COLD_MIN_IMPORTANCE
              and (_days_since(p.get("last_contact_date")) or 10**6) >= COLD_AFTER_DAYS]
warm = [p for p in people if p["warmth_band"] in ("hot", "warm")]
key_people = [p for p in people if (p.get("importance") or 1) == 3]
added = sum((_days_since(p.get("created_at")) or 10**6) < 30 for p in people)
key_warm = sum(p["warmth_band"] in ("hot", "warm") for p in key_people)
layout.stat_tiles([
    {"label": "People", "value": f"{len(people):,}",
     "hint": f"+{added:,} this month" if added else "none added this month",
     "color": "green" if added else "gray"},
    {"label": "Warm", "value": len(warm), "hint": f"{round(100 * len(warm) / len(people))}% of everyone",
     "help": "Warmth 55 or more (warm or hot)."},
    {"label": "Going cold", "value": len(going_cold),
     "hint": f"{COLD_AFTER_DAYS}+ days quiet" if going_cold else "none right now",
     "color": "orange" if going_cold else "green",
     "help": f"People you marked ★★☆ or ★★★ with no contact for {COLD_AFTER_DAYS}+ days. The "
             "morning briefing suggests who to reach out to."},
    {"label": "Key contacts", "value": len(key_people),
     "hint": (f"{key_warm} warm or hot" if key_warm else "none warm right now") if key_people
     else "star your top people",
     "help": "People you marked ★★★. Set it on someone's page."},
])

main, side = layout.split()


# ---- Side panel ------------------------------------------------------------------

def warmth_panel():
    """One bar split by warmth band, hot to frozen."""
    counts = Counter(p["warmth_band"] for p in people)
    bands = [name for name, *_ in WARMTH_BANDS if counts.get(name)]
    with layout.panel("Warmth", "How warm your network is right now.", key="people_warmth"):
        df = pd.DataFrame({"all": ["Everyone"], **{b: [counts[b]] for b in bands}})
        st.echarts_chart({
            "dataset": {"source": df},
            "grid": {"left": 0, "right": 0, "top": 0, "bottom": 28},
            "xAxis": {"type": "value", "show": False, "max": len(people)},
            "yAxis": {"type": "category", "show": False},
            "legend": {"bottom": 0, "icon": "circle", "itemWidth": 8, "itemHeight": 8},
            "tooltip": {"trigger": "item"},
            "series": [{"type": "bar", "name": b.title(), "stack": "all", "barWidth": 28,
                        "encode": {"x": b, "y": "all"}, "color": WARMTH[b],
                        "label": {"show": counts[b] / len(people) >= 0.06, "color": "#111",
                                  "formatter": "{@" + b + "}"}} for b in bands],
        }, height=80, key="people_warmth_chart",
            alt="Warmth: " + ", ".join(f"{counts[b]} {b}" for b in bands))


def cooling_panel():
    """People who drop a warmth level within COOLING_DAYS if nobody reaches out."""
    by_person = warmth.group_by_person(data.interactions())
    soon = []
    for p in people:
        if p["warmth_band"] == "frozen":
            continue
        mine = by_person.get(p["id"], [])
        later = warmth.warmth_band(warmth.warmth_score(p, mine, today + timedelta(days=COOLING_DAYS)))[0]
        if later == p["warmth_band"]:
            continue
        for d in range(1, COOLING_DAYS + 1):             # the day it drops
            band = warmth.warmth_band(warmth.warmth_score(p, mine, today + timedelta(days=d)))[0]
            if band != p["warmth_band"]:
                soon.append((p, d, band))
                break
    soon.sort(key=lambda x: (-(x[0].get("importance") or 1), x[1], -x[0]["warmth"]))
    with layout.panel("Cooling this week", "These drop a warmth level in the next "
                      f"{COOLING_DAYS} days unless you reach out.", key="people_cooling"):
        if not soon:
            st.caption("No one drops a level this week. 👍")
            return
        for p, d, band in soon[:SIDE_MAX]:
            st.page_link("app_pages/person.py", label=p["name"], icon=":material/person:",
                         query_params={"id": str(p["id"])})
            when = "tomorrow" if d == 1 else cards.short_date(today + timedelta(days=d), today)
            st.caption(f"{cards.warmth_dot(p)} → {cards.warmth_dot({'warmth_band': band})} {when}"
                       + (f" · {cards.stars(p.get('importance'))}" if (p.get("importance") or 1) > 1 else ""))
        if len(soon) > SIDE_MAX:
            st.caption(f"…and {len(soon) - SIDE_MAX} more.")


def _filter_company(name):
    st.session_state.people_company = [name]
    st.session_state.people_page = 1


def companies_panel():
    """Where you know the most people. Tap one to filter the list."""
    top = Counter(p["company_name"] for p in people if p["company_name"]).most_common(SIDE_MAX)
    with layout.panel("Top companies", "Where you know the most people. Tap one to filter the list.",
                      key="people_companies"):
        if not top:
            st.caption("No companies yet. People's companies come from their email domain or LinkedIn.")
            return
        for name, n in top:
            st.button(f"{name} · {n}", key=f"people_co_{name}", on_click=_filter_company, args=(name,),
                      icon=":material/apartment:", type="tertiary")


def recent_panel():
    """The people you added most recently."""
    recent = sorted((p for p in people if p.get("created_at")), key=lambda p: p["created_at"],
                    reverse=True)[:SIDE_MAX]
    with layout.panel("Recently added", key="people_recent"):
        if not recent:
            st.caption("No one yet.")
        for p in recent:
            st.page_link("app_pages/person.py", label=p["name"], icon=":material/person_add:",
                         query_params={"id": str(p["id"])})
            st.caption(" · ".join(x for x in (cards.safe(p["company_name"]) if p["company_name"] else None,
                                              f"added {cards.days_ago(p['created_at'][:10], today)}") if x))


with side:
    warmth_panel()
    cooling_panel()
    companies_panel()
    recent_panel()


with main:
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
        if access.is_owner() and st.button("Import LinkedIn", icon=":material/upload_file:",
                                           key="people_import"):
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
