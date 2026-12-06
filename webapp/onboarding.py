"""Profile onboarding: right after the first-time welcome screen, Brewed asks for your
internship-search profile (you can skip it and fill it in later in Settings).

It shows once, the first time the welcome does, and only if there's no profile yet
(demo mode has one, so "Try demo mode" goes straight to the demo).
"""

import streamlit as st

import student_profile as sp
from config import APP_NAME
from webapp import data, profile_form

PENDING = "onboard_pending"   # the welcome just opened for the first time
OPEN_KEY = "onboard_open"     # the page it's showing on, or None when closed


def queue():
    """Called by the welcome screen on a first visit: onboarding comes next."""
    st.session_state[PENDING] = True


def should_show(page_path):
    """True while onboarding is open. Opens once the welcome closes (wherever it sent
    you); closes on Save, Skip, or picking another page from the top menu."""
    state = st.session_state
    if state.pop(PENDING, False) and not sp.is_started(data.profile()):
        state[OPEN_KEY] = page_path
    if state.get(OPEN_KEY) is not None and state[OPEN_KEY] != page_path:
        state[OPEN_KEY] = None
    return state.get(OPEN_KEY) is not None


def _close():
    st.session_state[OPEN_KEY] = None


def render():
    st.title("Set up your internship search", anchor=False)
    st.markdown(f"{APP_NAME} uses this to find internships that fit you and to spot people you "
                "already know at each company. It takes about two minutes, and you can change "
                "it any time in **Settings**.")
    if profile_form.render(save_label="Save and continue"):
        _close()
        st.toast("Profile saved", icon=":material/check_circle:")
        st.rerun()
    st.button("Skip for now", type="tertiary", key="onboard_skip", on_click=_close,
              width="stretch")
