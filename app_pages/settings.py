"""SETTINGS: your internship-search profile, and where internship listings come from.

Opened from the sidebar. The profile is the same form as the onboarding screen
(webapp/profile_form.py). The sources section shows what the morning run found
(listings.py) and can read every source again right away.
"""

from collections import Counter
from datetime import date

import pandas as pd
import streamlit as st

from config import INTERNSHIP_LISTS, USE_ADZUNA
from webapp import cards, data, profile_form

cards.page_header("Settings")
st.caption("Your internship-search profile. Brewed uses it to find and rank internships, "
           "and to spot people you know at each company.")

if profile_form.render():
    st.toast("Profile saved", icon=":material/check_circle:")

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

    if open_rows:
        st.markdown("**Newest listings**")
        preview = pd.DataFrame([{
            "Company": r["company"], "Role": r["title"], "Location": ", ".join(r["locations"][:3])
            + (f" +{len(r['locations']) - 3}" if len(r["locations"]) > 3 else ""),
            "Level": "Internship" if r["level"] == "internship" else "Entry level",
            "Found": r["first_seen"], "Deadline": r["deadline"], "Link": r["url"],
        } for r in open_rows[:200]])
        for col in ("Found", "Deadline"):
            preview[col] = pd.to_datetime(preview[col]).dt.date
        st.dataframe(
            preview, hide_index=True, height=320,
            column_config={"Link": st.column_config.LinkColumn("Link", display_text="Open"),
                           "Found": st.column_config.DateColumn("Found"),
                           "Deadline": st.column_config.DateColumn("Deadline")},
            alt="The newest open internship listings: company, role, location, level, "
                "date found, deadline and link.")
        st.caption("A preview. Ranking and the full finder page come next.")
