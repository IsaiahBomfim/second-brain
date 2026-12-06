"""One person: who they are, how warm you are, notes, every touchpoint, tasks and applications.

Opened from the People page as /person?id=123 (hidden from the top menu).
The details themselves live in webapp/person_view.py (the Brain page shows them too).
"""

import streamlit as st

from webapp import data, person_view
from webapp.empty import empty_state

st.page_link("app_pages/people.py", label="People", icon=":material/arrow_back:")

person_id = st.query_params.get("id", "")
person = data.people_by_id().get(int(person_id)) if person_id.isdigit() else None
if not person:
    if empty_state("person", "person_search", "Couldn't find that person",
                   "This page shows one person: notes, every chat and email, tasks and applications. "
                   "The link may be old, or they were removed. Pick someone from People.",
                   "Go to People", button_icon=":material/group:"):
        st.switch_page("app_pages/people.py")
    st.stop()

person_view.render(person)
