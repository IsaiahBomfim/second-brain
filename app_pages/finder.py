"""FINDER: internships that fit your profile, best first.

Every card: the role, company, location, deadline, Claude's score and one-line reason,
who it's open to (eligibility), and the people you know there. Save adds it to
Applications as "Interested"; Dismiss hides it. Ranking, scores and the network boost
come from matching.py and outreach.py; the listings from listings.py.
"""

from datetime import date

import streamlit as st

import matching
from webapp import cards, data
from webapp.empty import empty_state

PAGE_SIZE = 20
ELIGIBILITY_COLORS = {"Sophomore-friendly": "violet", "Junior+": "blue", "New grad": "orange",
                      "Grad students": "gray", "Unclear": "gray"}
FILTER_KEYS = ("fd_roles", "fd_industries", "fd_locations", "fd_eligibility", "fd_known")

state = st.session_state
today = data.today()
cards.page_header("Finder")
if state.get("fd_toast"):
    st.toast(state.pop("fd_toast"), icon=":material/check_circle:")

profile = data.profile() or {}
if not profile.get("roles"):
    if empty_state("finder", "travel_explore", "Find internships that fit you",
                   "Tell Brewed the roles, locations and class year you're looking for, and it ranks "
                   "open internships from company job boards and student-run lists, with the people "
                   "you know at each company.", "Set up your profile", button_icon=":material/tune:"):
        st.switch_page("app_pages/settings.py")
    st.stop()

plan = data.match_plan()
rows = data.matches(plan)
actions = data.listing_actions()
companies_by_id = data.companies_by_id()
for r in rows:
    r["industry"] = (companies_by_id.get(r.get("company_id")) or {}).get("industry")
    r["action"] = (actions.get(r["id"]) or {}).get("status")


# ---- Actions ----------------------------------------------------------------------

def _save(r):
    _, created = data.save_listing(r)
    state.fd_toast = (f"Saved to Applications as Interested: {r['company']}" if created else
                      f"Linked to your existing {r['company']} application")


def _dismiss(r):
    data.dismiss_listing(r["id"])
    state.fd_toast = f"Dismissed {r['title']} at {r['company']}"


def _restore(r):
    data.restore_listing(r["id"])
    state.fd_toast = f"Back in your matches: {r['title']}"


def _clear_filters():
    for key in FILTER_KEYS:
        state.pop(key, None)


@st.dialog("Reach out first", width="medium")
def reach_out(r):
    st.caption(f"{cards.safe(r['title'])} at {cards.safe(r['company'])}. Brewed drafts a short note asking "
               "about the team; you copy it and send it yourself.")
    with st.container(horizontal=True, vertical_alignment="bottom"):
        to = st.selectbox("To", r["people"], key=f"fd_to_{r['id']}",
                          format_func=lambda p: f"{p['name']} ({p['warmth_band']}, {p['warmth']})")
        if st.button("Draft message", icon=":material/edit_note:", key=f"fd_draft_{r['id']}"):
            with st.spinner("Writing…"):
                message, by = data.draft_reach_out(r, to["id"])
            state["fd_message"] = (r["id"], to["id"], message, by)
    saved = state.get("fd_message")
    if saved and saved[:2] == (r["id"], to["id"]):
        st.code(saved[2], language=None, wrap_lines=True)
        st.caption("Written by Claude from what you know about them." if saved[3] == "claude" else
                   "A template (demo mode doesn't use Claude)." if data.is_demo() else
                   "A template (Claude wasn't available). Make it your own before sending.")
        if to.get("linkedin_url"):
            st.link_button("Open LinkedIn", to["linkedin_url"], icon=":material/open_in_new:")


# ---- Scoring (Claude) --------------------------------------------------------------

notice = state.pop("fd_notice", None)
if notice:
    (st.success if notice[0] == "success" else st.error)(notice[1])
todo = plan["to_score"]
if todo:
    with st.container(border=True, horizontal=True, vertical_alignment="center", key="fd_scorebar"):
        _, _, dollars = plan["estimate"]
        cost = "free in demo mode (made-up scores)" if data.is_demo() else matching.cost_text(dollars)
        st.markdown(f"**{len(todo)} new match{'es' if len(todo) != 1 else ''} to score** with Claude, "
                    f"{cost}.", width="stretch")
        if st.button(f"Score {len(todo)}", icon=":material/auto_awesome:", key="fd_score"):
            try:
                with st.spinner("Making up scores…" if data.is_demo() else "Scoring with Claude…"):
                    stats = data.score_matches()
                state.fd_notice = ("success", f"Scored {stats['scored']}."
                                   + (f" {stats['failed']} failed; tap Score again to retry." if stats["failed"] else ""))
            except Exception as exc:          # show it; nothing is lost
                state.fd_notice = ("error", f"Couldn't score: {exc}")
            st.rerun()


# ---- Toolbar: view, search, filters ----------------------------------------------

counts = {"Matches": sum(not r["action"] for r in rows), "Saved": sum(r["action"] == "saved" for r in rows),
          "Dismissed": sum(r["action"] == "dismissed" for r in rows)}
active = sum(bool(state.get(k)) for k in FILTER_KEYS)
with st.container(horizontal=True, vertical_alignment="center"):
    view = st.segmented_control("Show", list(counts), default="Matches", key="fd_view",
                                format_func=lambda v: f"{v} ({counts[v]})", label_visibility="collapsed")
    with st.popover(f"Filters ({active})" if active else "Filters", icon=":material/filter_list:"):
        roles = list(dict.fromkeys(profile.get("roles") or []))
        st.multiselect("Role", roles, key="fd_roles", placeholder="Any role")
        industries = sorted({r["industry"] for r in rows if r["industry"]})
        st.multiselect("Industry", industries, key="fd_industries", placeholder="Any industry",
                       help="The company's industry, when it's in your network.")
        places = list(dict.fromkeys((profile.get("locations") or []) + ["Remote"]))
        st.multiselect("Location", places, key="fd_locations", placeholder="Anywhere you picked")
        st.pills("Eligibility", matching.ELIGIBILITY, selection_mode="multi", key="fd_eligibility",
                 help="Sophomore-friendly: open to current freshmen or sophomores. Unclear: the post "
                      "doesn't say.")
        st.toggle("Only where I know someone", key="fd_known")
        st.button("Clear filters", on_click=_clear_filters, type="tertiary", key="fd_clear")
search = st.text_input("Search matches", placeholder="Search role, company or location", type="search",
                       live="300ms", key="fd_search", label_visibility="collapsed", icon=":material/search:")


def _in_place(r, place):
    if place == "Remote":
        return r.get("remote") or any("remote" in (p or "").lower() for p in r.get("locations") or [])
    points, ok, _ = matching.location_fit(r, {"locations": [place]})
    return ok and points >= 8          # the city, or the same state


view = view or "Matches"
wanted = {"Matches": None, "Saved": "saved", "Dismissed": "dismissed"}[view]
words = (search or "").lower().split()
shown = [r for r in rows if r["action"] == wanted
         and all(w in f"{r['title']} {r['company']} {' '.join(r.get('locations') or [])}".lower() for w in words)
         and (not state.get("fd_roles") or (r["why"] or [None])[0] in state.fd_roles)
         and (not state.get("fd_industries") or r["industry"] in state.fd_industries)
         and (not state.get("fd_locations") or any(_in_place(r, p) for p in state.fd_locations))
         and (not state.get("fd_eligibility") or r["eligibility"] in state.fd_eligibility)
         and (not state.get("fd_known") or r["people"])]


# ---- Cards -----------------------------------------------------------------------------

def _deadline(day_iso):
    day = date.fromisoformat(day_iso)
    left = (day - today).days
    text = f"apply by {cards.short_date(day, today)}"
    return f":red[{text}]" if left <= 7 else text


def listing_card(r):
    with st.container(border=True, gap="xsmall"):
        with st.container(horizontal=True, vertical_alignment="top", gap="small"):
            st.markdown(f"**{cards.safe(r['title'])}**", width="stretch")
            if r["score"] is not None:
                color = "green" if r["score"] >= 80 else "blue" if r["score"] >= 60 else "gray"
                boost = f" :gray-badge[+{r['boost']} network]" if r["boost"] else ""
                st.markdown(f":{color}-badge[{r['score']}]{boost}", width="content")
        where = " / ".join(cards.safe(p) for p in (r.get("locations") or [])[:3])
        more = f" +{len(r['locations']) - 3}" if len(r.get("locations") or []) > 3 else ""
        meta = [cards.safe(r["company"]), where + more if where else None,
                _deadline(r["deadline"]) if r.get("deadline") else None,
                f"found {cards.days_ago(r['first_seen'], today)}" if r.get("first_seen") else None]
        st.caption(" · ".join(m for m in meta if m))
        st.markdown(cards.safe(r["reason"]) if r["reason"] else ":gray[Not scored yet]")

        tags = [f":{ELIGIBILITY_COLORS[r['eligibility']]}-badge[{r['eligibility']}]"]
        if r.get("industry"):
            tags.append(f":gray-badge[{cards.safe(r['industry'])}]")
        if r.get("remote"):
            tags.append(":gray-badge[Remote]")
        st.markdown(" ".join(tags))

        if r["people"]:
            p = r["people"][0]
            others = f" and {len(r['people']) - 1} more" if len(r["people"]) > 1 else ""
            st.markdown(f":material/group: You know **{cards.safe(p['name'])}** "
                        f"{cards.warmth_dot(p)}{others}")

        with st.container(horizontal=True, gap="xsmall"):
            if r["action"] == "saved":
                st.page_link("app_pages/job_applications.py", label="Saved: in Applications",
                             icon=":material/bookmark_added:")
            elif r["action"] == "dismissed":
                st.button("Restore", key=f"fd_restore_{r['id']}", on_click=_restore, args=(r,),
                          icon=":material/undo:", type="tertiary")
            else:
                st.button("Save", key=f"fd_save_{r['id']}", on_click=_save, args=(r,),
                          icon=":material/bookmark_add:", type="tertiary")
                st.button("Dismiss", key=f"fd_dismiss_{r['id']}", on_click=_dismiss, args=(r,),
                          icon=":material/close:", type="tertiary")
            if r["people"] and r["action"] != "dismissed":
                if st.button("Reach out first", key=f"fd_reach_{r['id']}", icon=":material/waving_hand:",
                             type="tertiary"):
                    reach_out(r)
            if (r.get("url") or "").startswith("https://"):
                st.link_button("Apply", r["url"], icon=":material/open_in_new:", type="tertiary")


if not rows:
    st.info("Nothing passes your filter yet. Try more roles or locations in your profile "
            "(Settings), or turn on remote. New listings arrive every morning.")
elif not shown:
    st.info("Nothing here with these filters." if (active or words) else
            {"Matches": "You've saved or dismissed every match. New ones arrive every morning.",
             "Saved": "Nothing saved yet. Tap Save on a match to add it to Applications.",
             "Dismissed": "Nothing dismissed."}[view])
else:
    limit = state.get("fd_limit", PAGE_SIZE)
    for r in shown[:limit]:
        listing_card(r)
    with st.container(horizontal=True, vertical_alignment="center"):
        st.caption(f"Showing {min(limit, len(shown))} of {len(shown)}. Ranked by Claude's score plus a boost "
                   "for people you know there.", width="stretch")
        if len(shown) > limit:
            if st.button("Show more", key="fd_more", icon=":material/expand_more:"):
                state.fd_limit = limit + PAGE_SIZE
                st.rerun()
