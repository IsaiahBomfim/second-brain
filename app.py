"""Second brain web app: run with  streamlit run app.py

This file is the front door: it sets up the page, makes sure the visitor is YOU
(Google login + ALLOWED_EMAIL), then hands off to the page you picked.
"""

import streamlit as st

from webapp import theme

# No global page_title: each page's title (below) names the browser tab.
st.set_page_config(page_icon="🧠")
theme.apply()   # the design system's CSS (design.py + webapp/styles.css), on every page

# Pages that need the full window width; the rest use the narrower centered layout.
WIDE_PAGES = {"applications", "brain"}


def require_login():
    """Stop the app unless the visitor is logged in as ALLOWED_EMAIL."""
    if not st.user.get("is_logged_in", False):   # missing = treat as logged out
        st.set_page_config(page_title="Second Brain")
        st.title("🧠 Second Brain")
        st.write("Your private home base. Log in to continue.")
        st.button("Log in with Google", on_click=st.login, type="primary", width="stretch")
        st.stop()

    allowed = st.secrets.get("ALLOWED_EMAIL", "").strip().lower()
    email = (st.user.get("email") or "").strip().lower()
    # email_verified guards against accounts that claim an address they don't own.
    if not allowed or email != allowed or not st.user.get("email_verified", False):
        st.set_page_config(page_title="Second Brain")
        st.title("🧠 Second Brain")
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
    st.Page("app_pages/people.py", title="People", icon=":material/group:",
            help="Everyone you're in touch with: search, filter, and see who's going cold."),
    st.Page("app_pages/log_chat.py", title="Log a chat", icon=":material/forum:",
            help="Quick form for a coffee chat, call or event. Creates thank-you and follow-up tasks."),
    st.Page("app_pages/brain_graph.py", title="Brain", icon=":material/hub:", url_path="brain",
            help="Your network as a graph: people, companies, applications, events and notes."),
    # Opened from People with ?id=...; not in the top menu.
    st.Page("app_pages/person.py", title="Person", icon=":material/person:", visibility="hidden"),
]
nav = st.navigation(pages, position="top")
# Set the layout exactly once per run, here: two different layouts in one run (say
# centered here and wide in the page) can leave the page flipping between them.
st.set_page_config(layout="wide" if nav.url_path in WIDE_PAGES else "centered")

with st.sidebar:
    st.caption(f"Logged in as {st.user.get('email')}")
    st.button("Log out", on_click=st.logout)

nav.run()
