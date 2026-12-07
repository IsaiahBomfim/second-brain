"""FINDER: internships that fit your profile, best first. Also the home of that profile.

No profile yet: a short intro and the profile form (the first-visit set-up lands here
too). With one: a compact summary with Edit profile, then the matches. Every card: the role, company, location, deadline, Claude's score and one-line reason,
who it's open to (eligibility), and the people you know there. Save adds it to
Applications as "Interested"; Dismiss hides it. Ranking, scores and the network boost
come from matching.py and outreach.py; the listings from listings.py.

Dashboard: stat tiles on top, the matches on the left, and a side panel with how
complete your profile is, your target companies (and who you know at each), and your
watchlist (listings you saved, soonest deadline first).
"""

from datetime import date, timedelta

import streamlit as st

import matching
import outreach
from listings import same_company
from network import company_key
from webapp import cards, data, layout, profile_form

PAGE_SIZE = 20
ELIGIBILITY_COLORS = {"Sophomore-friendly": "violet", "Junior+": "blue", "New grad": "orange",
                      "Grad students": "gray", "Unclear": "gray"}
FILTER_KEYS = ("fd_roles", "fd_industries", "fd_locations", "fd_eligibility", "fd_known")
EDIT_KEY = "fd_edit"      # the profile form is open (Edit profile, or Settings sent you here)
SETUP_KEY = "fd_setup"    # came straight from the welcome screen: offer Skip for now
SOON_DAYS = 7             # "closing soon" = a deadline this close
SIDE_MAX = 6              # rows per side-panel list
# How complete the profile is: (field, weight, what to add, why it helps). Weights add to
# 100 and follow how much each one changes matching (matching.prefilter, profile_text).
PROFILE_CHECKS = [
    ("roles", 25, "roles", "so we know what to look for"),
    ("locations", 15, "locations", "so matches are where you want to be"),
    ("grad_year", 15, "your grad year", "so we skip internships you can't apply to yet"),
    ("skills", 15, "skills", "to get better matches"),
    ("industries", 10, "industries", "so companies you care about rank higher"),
    ("target_companies", 10, "target companies", "so their internships rank higher"),
    ("experience", 5, "experience", "so Claude can judge how well you fit"),
    ("majors", 5, "your major", "so Claude can judge how well you fit"),
]

state = st.session_state
today = data.today()
cards.page_header("Finder")
if state.get("fd_toast"):
    st.toast(state.pop("fd_toast"), icon=":material/check_circle:")



def _intro(key, icon, title, text):
    """A centered card in the empty-state style (webapp/styles.css), without a button."""
    with st.container(border=True, key=f"empty_{key}", horizontal_alignment="center", gap="small"):
        st.markdown(f":material/{icon}:", width="content")
        st.subheader(title, anchor=False, text_alignment="center")
        st.markdown(text, text_alignment="center")


def narrow():
    """A centered column at the old page width, for the form and intro cards (the width is
    in webapp/styles.css: an aligned or sized container would get the card background)."""
    return st.container(key="fd_narrow")


def _cancel_edit():
    state.pop(EDIT_KEY, None)
    profile_form.reset()          # drop unsaved changes; the form reloads what's saved


def profile_summary(p):
    """Roles, industries, locations and grad year on one compact card."""
    with st.container(border=True, horizontal=True, vertical_alignment="center", key="fd_profile"):
        with st.container(gap="xsmall", width="stretch"):
            roles = " · ".join(cards.safe(r) for r in matching.effective_roles(p))
            guessed = "" if p.get("roles") else "  \n:gray[From your major and industries. Pick roles to choose.]"
            st.markdown(f":material/person_search: **{roles}**{guessed}")
            places = [cards.safe(x) for x in p.get("locations") or []] + (["Remote"] if p.get("remote_ok") else [])
            parts = [", ".join(cards.safe(i) for i in p.get("industries") or []) or None,
                     " / ".join(places) or None,
                     f"Class of {p['grad_year']}" if p.get("grad_year") else None]
            st.caption(" · ".join(x for x in parts if x) or "Add industries, locations and your grad year "
                       "for better matches.")
        st.button("Edit profile", icon=":material/edit:", key="fd_edit_btn",
                  on_click=lambda: state.update({EDIT_KEY: True}))


profile = data.profile() or {}
if not matching.effective_roles(profile):     # no roles, and no major or industry to go on
    with narrow():
        _intro("finder", "explore", "Find internships that fit you",
               "Tell us what you're looking for and we'll find internships that fit, plus who you "
               "know there. It takes about two minutes, and you can change it any time.")
        if profile_form.render(save_label="Save and find matches"):
            state.pop(SETUP_KEY, None)
            state.fd_toast = "Profile saved"
            st.rerun()
        if state.get(SETUP_KEY) and st.button("Skip for now", type="tertiary", key="fd_skip",
                                              width="stretch"):
            state.pop(SETUP_KEY, None)
            st.switch_page("app_pages/today.py")
    st.stop()

state.pop(SETUP_KEY, None)
if state.get(EDIT_KEY):
    with narrow():
        st.subheader("Edit your profile", anchor=False)
        st.caption("Brewed uses it to find and rank internships, and to spot people you know at each "
                   "company. Changing roles, locations or skills means matches get scored again.")
        if profile_form.render():
            state.pop(EDIT_KEY, None)
            state.fd_toast = "Profile saved"
            st.rerun()
        st.button("Cancel", type="tertiary", key="fd_edit_cancel", on_click=_cancel_edit, width="stretch")
    st.stop()

companies_by_id = data.companies_by_id()
network = outreach.index_people(data.people(), list(companies_by_id.values()))
has_listings = bool(data.listings())
rows = []
if has_listings:
    plan = data.match_plan()
    rows = data.matches(plan)
    actions = data.listing_actions()
    for r in rows:
        r["industry"] = (companies_by_id.get(r.get("company_id")) or {}).get("industry")
        r["action"] = (actions.get(r["id"]) or {}).get("status")


# ---- Side panel --------------------------------------------------------------------

def completeness_panel():
    """A meter for how complete the profile is, and the most useful thing to add next."""
    done = {f: bool(profile.get(f)) for f, *_ in PROFILE_CHECKS}
    done["locations"] = done["locations"] or bool(profile.get("remote_ok"))
    score = sum(w for f, w, *_ in PROFILE_CHECKS if done[f])
    missing = [(what, why) for f, _, what, why in PROFILE_CHECKS if not done[f]]
    with layout.panel("Your profile", key="fd_complete"):
        st.markdown(f"**{score}%** complete")
        st.progress(score / 100)
        if missing:
            what, why = missing[0]
            st.caption(f"Add {what} {why}."
                       + (f" Also missing: {', '.join(w for w, _ in missing[1:])}." if missing[1:] else ""))
            st.button("Edit profile", icon=":material/edit:", type="tertiary", key="fd_complete_edit",
                      on_click=lambda: state.update({EDIT_KEY: True}))
        else:
            st.caption("Everything's filled in. Keep your skills up to date as you learn new ones.")


def targets_panel():
    """Each target company: open matches there and who you know."""
    targets = profile.get("target_companies") or []
    with layout.panel("Target companies", "Their internships rank higher. Who you know at each:",
                      key="fd_targets"):
        if not targets:
            st.caption("No target companies yet. Add a few in your profile and their internships rank "
                       "higher.")
            return
        for t in targets[:SIDE_MAX]:
            people = outreach.people_at({"company": t}, network)
            n = sum(r["action"] != "dismissed" and same_company(r["company"], t) for r in rows)
            badge = f" :green-badge[{n} match{'es' if n != 1 else ''}]" if n else ""
            st.markdown(f"**{cards.safe(t)}**{badge}")
            if people:
                p = people[0]
                more = f" and {len(people) - 1} more" if len(people) > 1 else ""
                st.caption(f"You know {cards.safe(p['name'])} {cards.warmth_dot(p)}{more}")
            else:
                st.caption("No one yet. A chat with someone there helps.")
        if len(targets) > SIDE_MAX:
            st.caption(f"…and {len(targets) - SIDE_MAX} more in your profile.")


def watchlist_panel():
    """Listings you saved, soonest deadline first."""
    saved = sorted((r for r in rows if r["action"] == "saved"),
                   key=lambda r: (r.get("deadline") or "9999", r["title"]))
    with layout.panel("Watchlist", "Listings you saved, soonest deadline first.", key="fd_watch"):
        if not saved:
            st.caption("Nothing saved yet. Tap Save on a match to watch it here (it's added to "
                       "Applications as Interested).")
            return
        for r in saved[:SIDE_MAX]:
            st.markdown(f"**{cards.safe(r['title'])}**")
            st.caption(" · ".join(x for x in (cards.safe(r["company"]),
                                              _deadline(r["deadline"]) if r.get("deadline") else None) if x))
        st.button(f"All saved ({len(saved)})", icon=":material/bookmarks:", type="tertiary",
                  key="fd_watch_all", on_click=lambda: state.update({"fd_view": "Saved"}))


def side_panel():
    completeness_panel()
    targets_panel()
    if has_listings:
        watchlist_panel()


# ---- Stat tiles ----------------------------------------------------------------------

def _deadline(day_iso):
    day = date.fromisoformat(day_iso)
    left = (day - today).days
    text = f"apply by {cards.short_date(day, today)}"
    return f":red[{text}]" if left <= 7 else text


if not has_listings:
    main, side = layout.split()
    with main:
        profile_summary(profile)
        _intro("finder_soon", "hourglass_top", "Matches coming soon",
               "Brewed collects internships from company job boards and student-run lists every "
               "morning. Your first matches show up here after the next morning run.")
    with side:
        side_panel()
    st.stop()

open_rows = [r for r in rows if not r["action"]]
new = sum((r.get("first_seen") or "")[:10] >= (today - timedelta(days=7)).isoformat() for r in open_rows)
strong = sum((r["score"] or 0) >= 80 for r in open_rows)
unscored = sum(r["score"] is None for r in open_rows)
known = [r for r in open_rows if r["people"]]
soon = sorted(date.fromisoformat(r["deadline"]) for r in open_rows
              if r.get("deadline") and 0 <= (date.fromisoformat(r["deadline"]) - today).days <= SOON_DAYS)
layout.stat_tiles([
    {"label": "Matches", "value": len(open_rows),
     "hint": f"{new} new this week" if new else "none new this week", "color": "green" if new else "gray",
     "help": "Internships that fit your profile, not saved or dismissed yet."},
    {"label": "Strong fits", "value": strong,
     "hint": f"{unscored} not scored yet" if unscored else "score 80 or more",
     "color": "orange" if unscored else "gray"},
    {"label": "Know someone", "value": len(known),
     "hint": f"at {len({company_key(r['company']) for r in known})} companies" if known
     else "add people from LinkedIn",
     "help": "Matches at a company where someone in your People works."},
    {"label": "Closing soon", "value": len(soon),
     "hint": f"next: {cards.short_date(soon[0], today)}" if soon else f"none in {SOON_DAYS} days",
     "color": "red" if soon else "gray",
     "help": f"Matches with an application deadline in the next {SOON_DAYS} days."},
])

main, side = layout.split()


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


def _in_place(r, place):
    if place == "Remote":
        return r.get("remote") or any("remote" in (p or "").lower() for p in r.get("locations") or [])
    points, ok, _ = matching.location_fit(r, {"locations": [place]})
    return ok and points >= 8          # the city, or the same state


# ---- Cards -----------------------------------------------------------------------------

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


with main:
    profile_summary(profile)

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
            roles = matching.effective_roles(profile)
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

with side:
    side_panel()
