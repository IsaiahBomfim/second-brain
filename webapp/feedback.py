"""The 💬 Feedback button on every page (app.py draws it) and its short form.

It floats in the bottom-right corner (webapp/styles.css, .st-key-feedback_btn). The form
asks what's good, what's confusing and anything else; data.send_feedback saves it with
the page and the login email. Only the owner reads it, on the Feedback page.
"""

import streamlit as st

from config import APP_NAME
from webapp import access, data

SENT_KEY = "feedback_sent"


@st.dialog("Feedback", width="medium")
def _form(page):
    st.caption(f"Thanks for trying {APP_NAME}! Short answers are perfect. Fill in any of the "
               "boxes, or all three.")
    with st.form("feedback_form", border=False):
        answers = {
            "good": st.text_area("What's good?", max_chars=data.FEEDBACK_MAX, height=90,
                                 placeholder="What worked, or what you'd use again"),
            "confusing": st.text_area("What's confusing?", max_chars=data.FEEDBACK_MAX, height=90,
                                      placeholder="Anything unclear, broken, or hard to find"),
            "other": st.text_area("Anything else?", max_chars=data.FEEDBACK_MAX, height=90,
                                  placeholder="Ideas, wishes, questions"),
        }
        sent = st.form_submit_button("Send feedback", type="primary", icon=":material/send:",
                                     width="stretch")
    st.caption(f"Sent with the page you're on ({page}) and your login email.")
    if not sent:
        return
    try:
        data.send_feedback(page, **answers)
    except ValueError as exc:
        st.warning(str(exc))
        return
    except Exception as exc:          # keep what they typed; the form stays open
        detail = f" ({exc})" if access.is_owner() else ""
        st.error(f"Couldn't send it right now. Please try again in a moment.{detail}")
        return
    st.session_state[SENT_KEY] = True
    st.rerun()


def button(page):
    """The floating button. page: the page's title, saved with the feedback."""
    if st.session_state.pop(SENT_KEY, False):
        st.toast("Thanks! Your feedback was sent.", icon=":material/check_circle:")
    if st.button("Feedback", icon="💬", key="feedback_btn", help="Tell us what's good or confusing"):
        _form(page)
