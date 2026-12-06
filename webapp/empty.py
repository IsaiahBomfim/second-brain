"""Empty states: what a page shows before there's anything on it.

One card in the design system: a big accent icon, what the page is for, and one
button to get started. webapp/styles.css styles it (the .st-key-empty_* rules).
"""

import streamlit as st

LINKEDIN_FLAG = "open_linkedin_import"   # People opens the import pop-up when this is set


def empty_state(key, icon, title, text, button, *, button_icon=None, primary=True):
    """Draw the card. Returns True on the run the button was tapped.

    key: short name, unique per page (also the CSS hook); icon: a Material icon name
    ("group"); button: the one call to action. primary=False when the page already
    has its own main (green) button, so there's only one per screen."""
    with st.container(border=True, key=f"empty_{key}", horizontal_alignment="center", gap="small"):
        st.markdown(f":material/{icon}:", width="content")
        st.subheader(title, anchor=False, text_alignment="center")
        st.markdown(text, text_alignment="center")
        return st.button(button, type="primary" if primary else "secondary", icon=button_icon, key=f"empty_{key}_btn")


def go_import_linkedin():
    """Open the People page with the LinkedIn import pop-up already showing."""
    st.session_state[LINKEDIN_FLAG] = True
    st.switch_page("app_pages/people.py")
