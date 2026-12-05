"""Second brain web app: run with  streamlit run app.py

This file is the front door: it sets up the page, makes sure the visitor is YOU
(Google login + ALLOWED_EMAIL), then hands off to the page you picked.
"""

import streamlit as st

st.set_page_config(page_title="Second Brain", page_icon="🧠", layout="centered")


def require_login():
    """Stop the app unless the visitor is logged in as ALLOWED_EMAIL."""
    if not st.user.get("is_logged_in", False):   # missing = treat as logged out
        st.title("🧠 Second Brain")
        st.write("Your private home base. Log in to continue.")
        st.button("Log in with Google", on_click=st.login, type="primary", width="stretch")
        st.stop()

    allowed = st.secrets.get("ALLOWED_EMAIL", "").strip().lower()
    email = (st.user.get("email") or "").strip().lower()
    # email_verified guards against accounts that claim an address they don't own.
    if not allowed or email != allowed or not st.user.get("email_verified", False):
        st.title("🧠 Second Brain")
        st.error("Access denied.")
        st.button("Log out", on_click=st.logout)
        st.stop()


require_login()

pages = [
    st.Page("pages/today.py", title="Today", icon="🏠", default=True),
    # Parts c-f add: Calendar, People, Log a chat, Applications, Brain.
]
nav = st.navigation(pages, position="top")

with st.sidebar:
    st.caption(f"Logged in as {st.user.get('email')}")
    st.button("Log out", on_click=st.logout)

nav.run()
