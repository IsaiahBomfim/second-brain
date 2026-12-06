"""SETTINGS: your internship-search profile (more settings arrive with the finder).

Opened from the sidebar. The same form as the onboarding screen (webapp/profile_form.py).
"""

import streamlit as st

from webapp import cards, profile_form

cards.page_header("Settings")
st.caption("Your internship-search profile. Brewed uses it to find and rank internships, "
           "and to spot people you know at each company.")

if profile_form.render():
    st.toast("Profile saved", icon=":material/check_circle:")
