"""SETTINGS: your internship-search profile, where internship listings come from, and
how they match your profile.

Opened from the sidebar. The profile is the same form as the onboarding screen
(webapp/profile_form.py). The sources section shows what the morning run found
(listings.py) and can read every source again right away.
"""

from collections import Counter
from datetime import date

import pandas as pd
import streamlit as st

from config import INTERNSHIP_LISTS, MATCH_TOP_N, USE_ADZUNA
import matching
import outreach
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

# ---------------------------------------------------------------------------
# Matches: the free filter, then Claude's scores (matching.py)
# ---------------------------------------------------------------------------

state = st.session_state
plan = data.match_plan()
rows = data.matches(plan)
todo = plan["to_score"]

with st.container(border=True, key="matching"):
    st.subheader("Your matches", anchor=False)
    st.caption(f"A free filter keeps listings that fit your roles, locations and class year. Claude then "
               f"scores the best {MATCH_TOP_N} from 0 to 100 with a one-line reason. Scores are saved, so "
               "only new listings are scored, plus everything again after you change your profile."
               + (" In demo mode the scores are made up and nothing is sent to Claude." if data.is_demo() else ""))

    with st.container(horizontal=True):
        st.metric("Pass your filter", f"{len(plan['candidates']):,}", border=True)
        st.metric("Scored", sum(r["score"] is not None for r in rows), border=True)
        st.metric("To score", len(todo), border=True)

    notice = state.pop("match_notice", None)
    if notice:
        (st.success if notice[0] == "success" else st.error)(notice[1])

    if not (data.profile() or {}).get("roles"):
        st.info("Add the roles you're looking for to your profile above, then Save. Matching starts from them.")
    elif todo:
        tokens_in, tokens_out, dollars = plan["estimate"]
        cost = "free (made-up scores)" if data.is_demo() else (
            f"{matching.cost_text(dollars)} ({tokens_in:,} input + {tokens_out:,} output tokens, estimate)")
        with st.container(horizontal=True, vertical_alignment="center"):
            st.markdown(f"**{len(todo)} listing{'s' if len(todo) != 1 else ''} to score** with Claude: {cost}.",
                        width="stretch")
            go = st.button(f"Score {len(todo)}", icon=":material/auto_awesome:", key="match_score")
        if go:
            try:
                with st.spinner("Scoring with Claude…" if not data.is_demo() else "Making up scores…"):
                    stats = data.score_matches()
                state["match_notice"] = ("success", f"Scored {stats['scored']} listing"
                                         f"{'s' if stats['scored'] != 1 else ''}."
                                         + (f" {stats['failed']} failed; tap Score again to retry."
                                            if stats["failed"] else ""))
            except Exception as exc:          # show it; nothing is lost
                state["match_notice"] = ("error", f"Couldn't score: {exc}")
            st.rerun()

    if rows:
        table = pd.DataFrame([{
            "Score": r["score"], "Boost": f"+{r['boost']}" if r["boost"] else "", "Company": r["company"],
            "Role": r["title"],
            "Location": ", ".join(r["locations"][:2]) + (f" +{len(r['locations']) - 2}" if len(r["locations"]) > 2 else ""),
            "People you know": outreach.people_label(r["people"]),
            "Why": r["reason"] or "Not scored yet", "Link": r["url"],
        } for r in rows[:MATCH_TOP_N]])
        st.dataframe(
            table, hide_index=True, height=360,
            column_config={"Score": st.column_config.ProgressColumn("Score", min_value=0, max_value=100, format="%d"),
                           "Boost": st.column_config.TextColumn("Boost", help="Extra ranking points for people you "
                                                                "know there (warmer = more)"),
                           "Why": st.column_config.TextColumn("Why", width="large"),
                           "Link": st.column_config.LinkColumn("Link", display_text="Open")},
            alt="Your best-matching internship listings, ranked by Claude's 0 to 100 score plus a boost for "
                "people you know there, with the warmest person you know and the reason.")
        st.caption("Ranked by score plus boost. A preview: the finder page with filters and saving comes next.")

        # Reach out first: a message to the warmest person you know at that company.
        known = [r for r in rows[:MATCH_TOP_N] if r["people"]]
        if known:
            st.markdown("**Reach out first**")
            st.caption("Before applying, ask someone you know there about the team. Brewed drafts the message "
                       "to your warmest connection there (or whoever you pick); you copy it and send it yourself.")
            with st.container(horizontal=True, vertical_alignment="bottom"):
                pick = st.selectbox("Listing", known, key="reach_listing",
                                    format_func=lambda r: f"{r['company']} · {r['title']}")
                to = st.selectbox("To", pick["people"], key=f"reach_to_{pick['id']}",
                                  format_func=lambda p: f"{p['name']} ({p['warmth_band']}, {p['warmth']})")
                if st.button("Draft message", icon=":material/edit_note:", key="reach_draft"):
                    with st.spinner("Writing…"):
                        message, by = data.draft_reach_out(pick, to["id"])
                    state["reach_message"] = (pick["id"], to["id"], message, by)
            saved = state.get("reach_message")
            if saved and saved[:2] == (pick["id"], to["id"]):
                st.code(saved[2], language=None, wrap_lines=True)
                note = ("Written by Claude from what you know about them." if saved[3] == "claude" else
                        "A template (demo mode doesn't use Claude)." if data.is_demo() else
                        "A template (Claude wasn't available). Make it your own before sending.")
                with st.container(horizontal=True, vertical_alignment="center"):
                    st.caption(note + " Copy it with the button in the corner.", width="stretch")
                    if to.get("linkedin_url"):
                        st.link_button("Open LinkedIn", to["linkedin_url"], icon=":material/open_in_new:")
    elif data.profile():
        st.info("Nothing passes your filter yet. Try more roles or locations, or turn on remote.")
