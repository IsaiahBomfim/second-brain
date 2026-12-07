"""Who can use the app, and as what.

- The OWNER (OWNER_EMAIL secret): you. Real data, every page.
- VIEWERS: people trying the app. Always in demo mode (a made-up network); they can't
  turn it off, import anything, or open Settings or the owner-only pages. Who counts:
  - OPEN_DEMO = true: anyone who signs in with Google (a verified email).
  - OPEN_DEMO = false, or not set: only VIEWER_EMAILS (comma-separated, optional).
- Everyone else (invite-only mode, not on the list): access denied.

app.py decides the role once per run (from the Google login) and stores it in session
state; data.is_demo() and the pages read it from here.
"""

import streamlit as st

OWNER, VIEWER = "owner", "viewer"
ROLE_KEY = "access_role"


def _emails(value):
    """'a@x.com, B@y.com' (or a TOML list) -> {'a@x.com', 'b@y.com'}."""
    items = value if isinstance(value, (list, tuple)) else str(value or "").split(",")
    return {e.strip().lower() for e in items if str(e).strip()}


def owner_email():
    return (st.secrets.get("OWNER_EMAIL") or "").strip().lower()


def open_demo():
    """OPEN_DEMO secret: true lets anyone signed in try the demo. Missing means false
    (invite-only), so forgetting it never opens the app up."""
    value = st.secrets.get("OPEN_DEMO", False)
    return value is True or str(value).strip().lower() in ("true", "1", "yes", "on")


def role_for(email, verified):
    """OWNER, VIEWER or None. Needs a verified email (guards against accounts that
    claim an address they don't own). The owner wins if listed as a viewer too."""
    email = (email or "").strip().lower()
    if not email or not verified:
        return None
    if email == owner_email():
        return OWNER
    if open_demo() or email in _emails(st.secrets.get("VIEWER_EMAILS")):
        return VIEWER
    return None


def set_role(role):
    st.session_state[ROLE_KEY] = role


def role():
    return st.session_state.get(ROLE_KEY)


def is_owner():
    return role() == OWNER


def is_viewer():
    return role() == VIEWER
