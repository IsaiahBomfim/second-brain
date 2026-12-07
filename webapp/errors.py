"""Friendly errors: when a page breaks, show a short "something went wrong" card with a
refresh hint instead of a traceback, and save the real error to the errors table
(data.log_error) for the owner's Error log page.

app.py wraps nav.run() with show(). st.stop() and st.rerun() aren't errors (they're
BaseException, not Exception), so they pass straight through. Errors outside a page
(a button's on_click, say) get Streamlit's own short message instead: config.toml sets
showErrorDetails = "none" so nobody sees a traceback there either.
"""

import traceback

import streamlit as st

from webapp import access, data

LOGGED_KEY = "errors_logged"   # (page, error) pairs already saved this session


def describe(exc):
    """'KeyError: 'name'' style text: the type and the message."""
    msg = str(exc).strip()
    return f"{type(exc).__name__}: {msg}" if msg else type(exc).__name__


def log(page, exc):
    """Save the error once per session (a broken page reruns a lot). Never raises."""
    error = describe(exc)
    seen = st.session_state.setdefault(LOGGED_KEY, set())
    if (page, error) in seen:
        return
    seen.add((page, error))
    details = "".join(traceback.format_exception(exc))
    print(f"Error on {page}:\n{details}", flush=True)   # the terminal / Streamlit Cloud logs
    try:
        data.log_error(page, error, details)
    except Exception:
        pass   # no database (or it's down): the card still shows, and the logs have it


def show(page, exc):
    """Log the error, then draw the friendly card in its place."""
    log(page, exc)
    with st.container(border=True, key="error_card"):
        st.subheader(":material/sentiment_dissatisfied: Something went wrong")
        st.write("Part of this page didn't load. **Refresh the page** to try again. "
                 "If it keeps happening, tell us with the 💬 Feedback button.")
        st.button("Try again", icon=":material/refresh:", type="primary", key="error_retry")
        if access.is_owner():
            with st.expander("Details (only you see this)"):
                st.code(describe(exc), language=None, wrap_lines=True)
                st.caption("The full traceback is on the Error log page (sidebar) and in the terminal.")
