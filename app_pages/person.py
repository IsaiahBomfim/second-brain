"""One person: who they are, how warm you are, notes, every touchpoint, tasks and applications.

Opened from the People page as /person?id=123 (hidden from the top menu).
The details themselves live in webapp/person_view.py (the Brain page shows them too).
"""

import streamlit as st

from webapp import data, person_view

st.page_link("app_pages/people.py", label="People", icon=":material/arrow_back:")

person_id = st.query_params.get("id", "")
person = data.people_by_id().get(int(person_id)) if person_id.isdigit() else None
if not person:
    st.warning("Couldn't find that person. Pick someone from the People page.")
    st.stop()

person_view.render(person)
