"""SETTINGS: a link to your internship-search profile, your weekly networking goal,
and where internship listings come from.

Opened from the sidebar. The profile itself lives on the Finder page (one form to
maintain: webapp/profile_form.py). The sources section shows what the morning run
found (listings.py) and can read every source again right away.
"""

from collections import Counter
from datetime import date

import pandas as pd
import streamlit as st

from config import INTERNSHIP_LISTS, USE_ADZUNA
from webapp import access, cards, data

cards.page_header("Settings")
if not access.is_owner():      # app.py doesn't even list this page for viewers
    st.error("Settings are only for the app's owner.")
    st.stop()

with st.container(border=True, horizontal=True, vertical_alignment="center", key="settings_profile"):
    with st.container(gap="xsmall", width="stretch"):
        st.markdown("**Internship profile**")
        st.caption("Your roles, locations, skills and resume live on the Finder page. Brewed uses "
                   "them to find and rank internships, and to spot people you know at each company.")
    if st.button("Edit in Finder", icon=":material/explore:", key="settings_edit_profile"):
        st.session_state["fd_edit"] = True       # opens the form on the Finder page
        st.switch_page("app_pages/finder.py")

with st.container(border=True, key="settings_goal"):
    st.markdown("**Weekly networking goal**")
    st.caption("How many coffee chats, calls or events you want to log each week. Today shows "
               "your progress." + (" In demo mode the change lasts until you reload." if data.is_demo() else ""))
    with st.container(horizontal=True, vertical_alignment="bottom"):
        goal = st.number_input("Chats per week", min_value=1, max_value=20, step=1,
                               value=data.chat_goal(), key="settings_goal_n")
        if st.button("Save goal", icon=":material/flag:", key="settings_goal_save"):
            try:
                data.set_chat_goal(goal)
                st.toast(f"Weekly goal: {goal} chats", icon=":material/check_circle:")
            except Exception as exc:     # e.g. schema.sql not re-run yet
                st.error(f"Couldn't save the goal: {exc}. Re-run schema.sql, then try again.")

# ---------------------------------------------------------------------------
# Internship sources
# ---------------------------------------------------------------------------

open_rows = data.listings()
boards = [b for b in data.job_boards() if b.get("ats")]
today = data.today().isoformat()
feeds = Counter(f.split(":")[0] if not f.startswith("github:") else f for r in open_rows for f in r["feeds"])

with st.container(border=True, key="sources"):
    st.subheader("Internship sources", anchor=False)
    st.caption("Every morning Brewed reads public company job boards (Greenhouse and Lever) and "
               "community internship lists on GitHub, merges duplicates and closes listings that "
               "are gone. Never LinkedIn, Indeed or Handshake."
               + (" In demo mode the listings are made up and nothing is fetched." if data.is_demo() else ""))

    with st.container(horizontal=True):
        st.metric("Open listings", f"{len(open_rows):,}", border=True)
        st.metric("New today", sum(r["first_seen"] == today for r in open_rows), border=True)
        st.metric("Job boards found", len(boards), border=True)

    sources = [{"Source": "Company job boards",
                "Details": f"{len(boards)} {'company' if len(boards) == 1 else 'companies'} on Greenhouse or Lever",
                "Open listings": feeds["greenhouse"] + feeds["lever"]}]
    sources += [{"Source": f"{name} list (GitHub)", "Details": "Community-kept README table",
                 "Open listings": feeds[f"github:{name}"]} for name in INTERNSHIP_LISTS]
    sources.append({"Source": "Adzuna", "Details": "On" if USE_ADZUNA else "Off (turn on with USE_ADZUNA in config.py)",
                    "Open listings": feeds["adzuna"]})
    st.dataframe(pd.DataFrame(sources), hide_index=True,
                 alt="Where listings come from and how many open listings each one has. "
                     "A listing can come from more than one source.")

    seen = max((r["last_seen"] for r in open_rows if r.get("last_seen")), default=None)
    with st.container(horizontal=True, vertical_alignment="center"):
        when = "today" if seen == today else f"on {date.fromisoformat(seen):%a %b %-d}" if seen else None
        st.caption(f"Last refreshed {when}." if seen else "Not refreshed yet.", width="stretch")
        refresh = st.button("Refresh now", icon=":material/refresh:", key="sources_refresh")
    if refresh:
        if data.is_demo():
            st.info("Demo mode doesn't read any sources. The listings here are made up.")
        else:
            with st.spinner("Reading job boards and lists (about a minute)…"):
                try:
                    stats = data.refresh_listings()
                except Exception as exc:      # show it, keep the listings as they were
                    st.error(f"Couldn't refresh: {exc}")
                    stats = None
            if stats:
                st.success(f"{stats['listings']:,} open listings ({stats['new']:,} new, "
                           f"{stats['closed']:,} closed) from {stats['sources'] - len(stats['failed'])} "
                           f"of {stats['sources']} sources.")
                if stats["failed"]:
                    st.warning("Couldn't read: " + ", ".join(stats["failed"][:10])
                               + ". Their listings stay as they were.")
    st.page_link("app_pages/finder.py", label="See your matches in the Finder", icon=":material/explore:")
