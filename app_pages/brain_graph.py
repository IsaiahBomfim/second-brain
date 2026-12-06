"""BRAIN: your network as an Obsidian-style 3D graph. Orbit around it, tap a node for
details, filter, search, time-travel, or ask "Who should I reach out to?".

brain.py decides what's in the graph; webapp/graph_component.py draws it.
"""

from datetime import date

import streamlit as st

import brain
from webapp import cards, data, person_view
from webapp.empty import empty_state, go_import_linkedin
from webapp.graph_component import brain_graph


GRAPH_KEY = "brain_graph"
GRAPH_HEIGHT = 560
MAX_MARKED = 40
GROUP_SHOWN = 60     # people listed in a topic or school panel
state = st.session_state
today = data.today()

cards.page_header("Brain")

people_raw = data.people_raw()
if not people_raw:
    if empty_state("brain", "hub", "See your network as a map",
                   "The Brain draws everyone you know as a 3D graph, linked to their companies, "
                   "topics and your applications, and suggests who to reach out to. It needs people first.",
                   "Import LinkedIn", button_icon=":material/upload_file:"):
        go_import_linkedin()
    st.stop()
people_now = data.people()            # scored as of today (for the panel and reach-out)
people_by_id = {p["id"]: p for p in people_now}
companies = data.companies()
companies_by_id = {c["id"]: c for c in companies}
interactions = data.interactions()
applications = data.applications()
notes = data.all_notes()
events = data.event_tasks()


# ---- Callbacks (run before the page redraws) -------------------------------------
def _fly(ids, why):
    state.brain_fly_n = state.get("brain_fly_n", 0) + 1
    state.brain_fly = {"token": f"{why}:{state.brain_fly_n}", "ids": ids}


def _clicked():
    state.brain_selected = state[GRAPH_KEY].clicked or None   # the graph already flew there


def _select(node_id):
    state.brain_selected = node_id
    if node_id:
        _fly([node_id], "select")


def _toggle_reach():
    state.brain_reach = not state.get("brain_reach", False)
    state.brain_selected = None
    if state.brain_reach:
        state.brain_search = ""                 # the top 5 get the highlight, not an old search
        _fly([f"p{p['id']}" for p in brain.reach_out(data.people())], "reach")


# ---- Toolbar ------------------------------------------------------------------
search = st.text_input("Search the graph", placeholder="Search people, companies, roles",
                       type="search", live="300ms", key="brain_search",
                       label_visibility="collapsed", icon=":material/search:")
with st.container(horizontal=True, vertical_alignment="center"):
    reaching = state.get("brain_reach", False)
    st.button("Done reaching out" if reaching else "Who should I reach out to?",
              icon=":material/close:" if reaching else ":material/campaign:",
              type="secondary" if reaching else "primary", key="brain_reach_btn", on_click=_toggle_reach)
    active = sum(bool(x) for x in (
        len(state.get("brain_kinds") or brain.KINDS) != len(brain.KINDS),
        tuple(state.get("brain_warmth") or (0, 100)) != (0, 100),
        state.get("brain_companies"),
        state.get("brain_show_me"),
    ))
    with st.popover(f"Filters ({active})" if active else "Filters", icon=":material/filter_list:"):
        st.caption("Filtered-out nodes fade instead of disappearing, so the graph keeps its shape.")
        kinds = st.pills("Show", list(brain.KINDS), format_func=brain.KINDS.get,
                         selection_mode="multi", default=list(brain.KINDS), key="brain_kinds")
        warmth_range = st.slider("People's warmth", 0, 100, (0, 100), key="brain_warmth",
                                 help="0 = frozen, 100 = hot")
        names = sorted((c["name"] for c in companies), key=str.lower)
        chosen = st.multiselect("Companies", names, key="brain_companies", placeholder="All companies")
        show_me = st.toggle("Show me", key="brain_show_me",
                            help="Add a node for you, linked to people you've talked to in the last 90 days.")

with st.container(horizontal=True, vertical_alignment="center"):
    dims = st.segmented_control("View", [3, 2], format_func=lambda d: f"{d}D", default=3, required=True,
                                key="brain_dims", label_visibility="collapsed")
    mode = st.segmented_control("Color by", list(brain.COLOR_MODES), format_func=brain.COLOR_MODES.get,
                                default="warmth", required=True, key="brain_mode",
                                label_visibility="collapsed")

start = brain.earliest_date(people_raw, interactions, applications, today)
if start < today:
    as_of = st.slider("Time travel", min_value=start, max_value=today, value=today,
                      format="MMM D, YYYY", key="brain_as_of",
                      help="Drag back to see your network as it was on that date.")
else:
    as_of = today

# ---- Build the graph (structure is cached; style is cheap) ---------------------------
structure = data.brain_structure(show_me=bool(show_me))
people_then = people_now if as_of == today else brain.people_as_of(people_raw, interactions, as_of)
name_to_id = {c["name"]: c["id"] for c in companies}
look = brain.style(structure, people_then, as_of, mode=mode, kinds=tuple(kinds or ()),
                   warmth_range=tuple(warmth_range),
                   company_ids=tuple(name_to_id[n] for n in chosen if n in name_to_id))
info = structure["info"]
if state.get("brain_selected") not in info:
    state.brain_selected = None
selected = state.get("brain_selected")

top = brain.reach_out(people_now) if reaching else []
matches = brain.search(structure, search)
if search.strip() and matches and state.get("brain_last_search") != search.strip().lower():
    _fly([matches[0]], "search")            # typing a name flies there
state.brain_last_search = search.strip().lower()
if search.strip():
    marked = matches[:MAX_MARKED]
elif reaching:
    marked = [f"p{p['id']}" for p in top]
else:
    marked = []

# ---- Stats bar + notes -------------------------------------------------------------
s = brain.stats(people_then, applications, interactions, as_of)
st.markdown(
    f":material/group: **{s['people']}** people · :orange[●] **{s['warm']}** warm · "
    f":blue[●] **{s['cold']}** cold · :material/work: **{s['active_apps']}** active applications · "
    f":material/forum: **{s['chats']}** chats this month"
)
# These notes come and go, so they live in a container that's always there: if they
# shifted the graph's place on the page, Streamlit would rebuild it (and reset the camera).
with st.container(gap="xsmall"):
    if as_of < today:
        st.caption(f"Showing your network as of **{cards.short_date(as_of, today)}** (newer things are "
                   "faded). Applications show their current status.")
    if search.strip():
        st.caption(f"{len(matches)} match{'es' if len(matches) != 1 else ''} for “{cards.safe(search.strip())}”."
                   if matches else "No matches.")

graph_col, panel_col = st.columns([3, 2], gap="medium")

with graph_col:
    brain_graph(structure, look, key=GRAPH_KEY, height=GRAPH_HEIGHT, dims=dims, selected=selected,
                marked=marked, fly=state.get("brain_fly"), on_click=_clicked)
    if mode == "warmth":
        legend = (":orange[●] hot :yellow[●] warm :green[●] cooling :blue[●] cold :gray[●] frozen people · "
                  "companies, schools, applications, events and notes in muted gray")
    else:
        legend = (":yellow[●] people :green[●] companies :violet[●] topics :blue[●] schools "
                  ":red[●] applications :blue[●] events :gray[●] notes")
    st.caption(("Drag to rotate, scroll or pinch to zoom, right-drag to pan. " if dims == 3 else
                "Drag to pan, scroll or pinch to zoom. ") +
               "Tap a node for details, tap empty space or press Esc to go back. Bigger people = "
               "more important and warmer.  \n" + legend)


# ---- Side panel ------------------------------------------------------------------

def short(day_iso):
    return cards.short_date(date.fromisoformat(str(day_iso)[:10]), today)


def reach_out_panel():
    st.subheader("Who to reach out to", anchor=False)
    st.caption("Your top 5 by importance × how cold you've gone. Copy a line and send it.")
    lines = data.check_in_lines(tuple(p["id"] for p in top), today)
    for rank, p in enumerate(top, 1):
        with st.container(border=True, gap="xsmall"):
            with st.container(horizontal=True, vertical_alignment="center"):
                st.markdown(f"**{rank}. {cards.safe(p['name'])}** {cards.stars(p.get('importance'))}",
                            width="stretch")
                st.button("Show", key=f"brain_show_{p['id']}", on_click=_select, args=(f"p{p['id']}",),
                          icon=":material/my_location:", type="tertiary")
            company = cards.company_name(p, companies_by_id)
            st.caption(" · ".join(x for x in (
                cards.safe(company) if company else None, f"warmth {p['warmth']} {cards.warmth_dot(p)}",
                f"last contact {cards.days_ago(p.get('last_contact_date'), today)}") if x))
            st.code(lines.get(p["id"], ""), language=None, wrap_lines=True)


def company_panel(cid):
    c = companies_by_id[cid]
    st.subheader(cards.safe(c["name"]), anchor=False)
    st.caption(" · ".join(x for x in (c.get("industry"), "🎯 Target company" if c.get("is_target") else None) if x)
               or "Company")
    there = sorted((p for p in people_now if p.get("company_id") == cid), key=lambda p: -p["warmth"])
    st.markdown(f"**People ({len(there)})**")
    if not there:
        st.caption("No one you know here yet.")
    for p in there:
        with st.container(horizontal=True, vertical_alignment="center"):
            st.markdown(f"{cards.safe(p['name'])} {cards.stars(p.get('importance'))} · {cards.warmth_dot(p)}",
                        width="stretch")
            st.button("Show", key=f"brain_show_{p['id']}", on_click=_select, args=(f"p{p['id']}",),
                      icon=":material/my_location:", type="tertiary")
    apps_here = [a for a in applications if a.get("company_id") == cid]
    st.markdown(f"**Applications ({len(apps_here)})**")
    if not apps_here:
        st.caption("None yet.")
    for a in apps_here:
        st.markdown(f"💼 {cards.safe(a['role'])} · {a['status']}")
    company_notes = [n for n in notes if n.get("company_id") == cid and not n.get("person_id")]
    if company_notes:
        st.markdown(f"**Notes ({len(company_notes)})**")
        for n in company_notes:
            st.caption(f"{short(n['created_at'])}: {cards.safe(n['text'])}")


def application_panel(aid):
    a = next(x for x in applications if x["id"] == aid)
    company = (companies_by_id.get(a.get("company_id")) or {}).get("name") or "Unknown company"
    st.subheader(cards.safe(company), anchor=False)
    st.caption(" · ".join(cards.safe(x) for x in (a["role"], a.get("location")) if x))
    st.markdown(f"**Status:** {a['status'].title()}")
    applied = short(a["applied_date"]) if a.get("applied_date") else "?"
    st.caption(f"Applied {applied} · updated {cards.days_ago(a.get('last_update_date'), today)}")
    if a.get("next_step"):
        due = f" · due {short(a['next_step_due'])}" if a.get("next_step_due") else ""
        st.markdown(f":violet[:material/flag:] {cards.safe(a['next_step'])}{due}")
    with st.container(horizontal=True):
        st.page_link("app_pages/job_applications.py", label="Applications board", icon=":material/work:")
        if (a.get("portal_link") or "").startswith("https://"):
            st.link_button("Portal", a["portal_link"], icon=":material/open_in_new:", type="tertiary")


def event_panel(eid):
    e = next(x for x in events if x["id"] == eid)
    open_task = next((t for t in data.open_tasks() if t["id"] == eid), None)
    if open_task:
        cards.task_card(open_task, today, people_by_id, compact=True)
    else:
        st.subheader(cards.safe(e.get("title") or "Event"), anchor=False)
        when = short(e["due"]) + (f" {e['event_time']}" if e.get("event_time") else "")
        st.caption(f"{when} · {e.get('status') or 'done'}")
    if e.get("person_id") in people_by_id:
        p = people_by_id[e["person_id"]]
        st.button(f"With {p['name']}", key="brain_event_person", on_click=_select,
                  args=(f"p{p['id']}",), icon=":material/person:", type="tertiary")


def note_panel(nid):
    n = next(x for x in notes if x["id"] == nid)
    st.subheader("Note", anchor=False)
    st.caption(short(n["created_at"]))
    st.markdown(cards.safe(n["text"]))
    if n.get("person_id") in people_by_id:
        p = people_by_id[n["person_id"]]
        st.button(f"About {p['name']}", key="brain_note_person", on_click=_select,
                  args=(f"p{p['id']}",), icon=":material/person:", type="tertiary")


def group_panel(node_id):
    """A school or topic: the people in it."""
    node = info[node_id]
    st.subheader(cards.safe(node["label"]), anchor=False)
    st.caption("School" if node["kind"] == "school" else "Topic")
    members = sorted((people_by_id[int(x[1:])] for x in brain.neighbors(structure).get(node_id, ())
                      if info[x]["kind"] == "person" and int(x[1:]) in people_by_id),
                     key=lambda p: -p["warmth"])
    st.markdown(f"**People ({len(members)})**")
    for p in members[:GROUP_SHOWN]:
        with st.container(horizontal=True, vertical_alignment="center"):
            st.markdown(f"{cards.safe(p['name'])} {cards.stars(p.get('importance'))} · {cards.warmth_dot(p)}",
                        width="stretch")
            st.button("Show", key=f"brain_show_{p['id']}", on_click=_select, args=(f"p{p['id']}",),
                      icon=":material/my_location:", type="tertiary")
    if len(members) > GROUP_SHOWN:
        st.caption(f"…and {len(members) - GROUP_SHOWN:,} more (the warmest are listed first).")


# Fixed height (same as the graph) and scrolls inside, so opening a node never changes
# the page's height or moves the graph.
with panel_col, st.container(height=GRAPH_HEIGHT, border=False):
    # Node ids are a letter plus a database id: p12 = person 12, c3 = company 3...
    kind, raw_id = (selected[0], selected[1:]) if selected and selected != "me" else (None, "")
    if selected:
        st.button("Close", key="brain_close", on_click=_select, args=(None,),
                  icon=":material/close:", type="tertiary")
    if kind == "p" and raw_id.isdigit() and int(raw_id) in people_by_id:
        person_view.render(people_by_id[int(raw_id)], in_panel=True)
    elif kind == "c" and raw_id.isdigit() and int(raw_id) in companies_by_id:
        company_panel(int(raw_id))
    elif kind == "a" and raw_id.isdigit():
        application_panel(int(raw_id))
    elif kind == "e" and raw_id.isdigit():
        event_panel(int(raw_id))
    elif kind == "n" and raw_id.isdigit():
        note_panel(int(raw_id))
    elif selected and info[selected]["kind"] in ("school", "topic"):
        group_panel(selected)
    elif selected == "me":
        st.subheader("You", anchor=False)
        st.caption(f"{s['people']} people, {len(structure['nodes'])} things in your network.")
    elif reaching:
        reach_out_panel()
    else:
        st.info("Tap any node to see its details here. Or tap **Who should I reach out to?** "
                "for your top 5 people to contact, with a message ready to send.",
                icon=":material/touch_app:")
