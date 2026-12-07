"""Brewed web app: run with  streamlit run app.py

This file is the front door: it sets up the page, checks who the visitor is (Google
login: OWNER_EMAIL gets real data, everyone else the demo if OPEN_DEMO is on, otherwise
only VIEWER_EMAILS; see webapp/access.py),
then hands off to the page you picked.
"""

import streamlit as st

from config import APP_EMOJI, APP_NAME, APP_TAGLINE
from webapp import access, data, errors, feedback, theme, welcome

# The browser tab says "Today · Brewed" (set below, once the page is known).
st.set_page_config(page_icon=APP_EMOJI)
theme.apply()   # the design system's CSS (design.py + webapp/styles.css), on every page
st.logo(theme.wordmark())   # "Brewed" in the top-left corner (tap it to go to Today)

# Pages that need the full window width; dashboard pages (a main column plus a side
# panel, webapp/layout.py) are wide up to ~1200px; the rest use the centered layout.
WIDE_PAGES = {"applications", "brain"}
DASHBOARD_PAGES = {"", "calendar", "applications", "finder", "people", "log_chat", "person"}   # url paths ("" is Today): stat tiles + side panel, capped at 1200px


def require_login():
    """Stop the app unless the visitor is the owner or a viewer (webapp/access.py)."""
    if not st.user.get("is_logged_in", False):   # missing = treat as logged out
        st.set_page_config(page_title=APP_NAME)
        st.title(f"{APP_EMOJI} {APP_NAME}")
        st.subheader(APP_TAGLINE)
        st.write("Your private home base. Log in to continue.")
        st.button("Log in with Google", on_click=st.login, type="primary", width="stretch")
        st.stop()

    role = access.role_for(st.user.get("email"), st.user.get("email_verified", False))
    access.set_role(role)
    if role is None:
        st.set_page_config(page_title=APP_NAME)
        st.title(f"{APP_EMOJI} {APP_NAME}")
        st.error("Access denied.")
        st.button("Log out", on_click=st.logout)
        st.stop()


require_login()

pages = [
    st.Page("app_pages/today.py", title="Today", icon=":material/home:", default=True,
            help="Your briefing and everything that needs you, most urgent first."),
    st.Page("app_pages/calendar.py", title="Calendar", icon=":material/calendar_month:",
            help="Month and week views of due dates, events and application deadlines."),
    st.Page("app_pages/job_applications.py", title="Applications", icon=":material/work:",
            url_path="applications",
            help="Every job application by status, with next steps and stats."),
    st.Page("app_pages/finder.py", title="Finder", icon=":material/explore:",
            help="Internships that fit your profile, ranked, with the people you know there."),
    st.Page("app_pages/people.py", title="People", icon=":material/group:",
            help="Everyone you're in touch with: search, filter, and see who's going cold."),
    st.Page("app_pages/log_chat.py", title="Log a chat", icon=":material/forum:",
            help="Quick form for a coffee chat, call or event. Creates thank-you and follow-up tasks."),
    st.Page("app_pages/brain_graph.py", title="Brain", icon=":material/hub:", url_path="brain",
            help="Your network as a graph: people, companies, applications, events and notes."),
    # Opened from People with ?id=...; not in the top menu.
    st.Page("app_pages/person.py", title="Person", icon=":material/person:", visibility="hidden"),
]
if access.is_owner():   # viewers don't get these pages at all (their URLs go to Today)
    pages += [
        st.Page("app_pages/settings.py", title="Settings", icon=":material/settings:", visibility="hidden"),
        st.Page("app_pages/feedback.py", title="Feedback", icon=":material/reviews:", visibility="hidden"),
        st.Page("app_pages/errors.py", title="Error log", icon=":material/bug_report:",
                url_path="errors", visibility="hidden"),
    ]
nav = st.navigation(pages, position="top")
# Set the layout exactly once per run, here: two different layouts in one run (say
# centered here and wide in the page) can leave the page flipping between them.
st.set_page_config(page_title=f"{nav.title} · {APP_NAME}",
                   layout="wide" if nav.url_path in WIDE_PAGES | DASHBOARD_PAGES else "centered")
if nav.url_path in DASHBOARD_PAGES:
    theme.limit_width()

# DEMO MODE (see demo.py). Viewers are always in it (data.is_demo() says so too). For
# the owner: on the first load, a link with ?demo=1 turns it on; after that the sidebar
# toggle decides. While it's on, ?demo=1 stays in the address, so reloading the page
# (a new session) stays in the demo instead of showing real data.
if access.is_viewer():
    st.session_state[data.DEMO_KEY] = True
elif data.DEMO_KEY not in st.session_state:
    st.session_state[data.DEMO_KEY] = st.query_params.get("demo", "").lower() in ("1", "true", "yes", "on")



def _demo_toggled():
    st.session_state[data.DEMO_KEY] = st.session_state.demo_toggle


with st.sidebar:
    st.caption(f"Logged in as {st.user.get('email')}")
    if access.is_owner():
        st.toggle("Demo mode", value=data.is_demo(), key="demo_toggle", on_change=_demo_toggled,
                  help="Swap in a made-up network to show the app without your real data. "
                       "Buttons work, but changes only last until you reload or close the page.")
    else:
        st.caption("Viewer access: you're exploring a demo with made-up data.")
    if data.is_demo():
        st.button("Reset demo data", on_click=data.reset_demo, icon=":material/restart_alt:")
    if access.is_owner():
        st.page_link("app_pages/settings.py", label="Settings", icon=":material/settings:")
        st.page_link("app_pages/feedback.py", label="Feedback", icon=":material/reviews:")
        st.page_link("app_pages/errors.py", label="Error log", icon=":material/bug_report:")
    st.button(f"About {APP_NAME}", on_click=welcome.open_on, args=(nav.url_path,),
              icon=":material/info:")
    st.button("Log out", on_click=st.logout)

if data.is_demo():
    st.query_params["demo"] = "1"
    with st.container(horizontal=True, vertical_alignment="center", gap="small", key="demo_banner"):
        st.badge("DEMO", icon=":material/science:", color="violet")
        st.caption("Made-up people and companies, not your real data. Changes reset when you reload.")
else:
    st.query_params.pop("demo", None)

# The 💬 Feedback button, floating in the bottom-right corner of every page.
feedback.button(nav.title)

# The first time someone logs in, the welcome screen shows instead of the page.
if welcome.should_show(nav.url_path, st.user.get("email")):
    welcome.render()
    st.stop()

# A page that breaks shows a friendly card (and the error is logged for the owner's
# Error log) instead of a traceback. st.stop() and st.rerun() aren't caught.
try:
    nav.run()
except Exception as exc:
    errors.show(nav.title, exc)
