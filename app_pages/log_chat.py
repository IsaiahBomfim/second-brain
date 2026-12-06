"""LOG A CHAT: a quick, phone-friendly form for coffee chats, calls and events.

Saving logs the interaction and a note, then creates a thank-you task, a follow-up
task, and a task for anything you promised (see chats.py).
"""

import streamlit as st

from chats import CHAT_KINDS
from config import APP_NAME, FOLLOW_UP_DUE_DAYS, THANK_YOU_DUE_DAYS
from webapp import cards, data
from webapp.empty import empty_state, go_import_linkedin

today = data.today()
cards.page_header("Log a chat")

people = sorted(data.people(), key=lambda p: p["name"].lower())
companies_by_id = data.companies_by_id()
by_id = {p["id"]: p for p in people}
state = st.session_state

# Coming from a person page (/log_chat?person=12): start with them picked.
wanted = st.query_params.get("person", "")
if wanted.isdigit() and int(wanted) in by_id and state.get("chat_prefilled") != wanted:
    state.chat_person = int(wanted)
    state.chat_prefilled = wanted


def person_label(choice):
    p = by_id.get(choice)
    if p is None:
        return str(choice)   # a name you just typed
    company = cards.company_name(p, companies_by_id)
    return f"{p['name']} · {company}" if company else p["name"]


def _save():
    """Runs when you tap Save (before the page redraws), so it can clear the form."""
    choice = state.get("chat_person")
    notes = (state.get("chat_notes") or "").strip()
    if choice is None or (isinstance(choice, str) and not choice.strip()) or not notes:
        state.chat_error = "Pick a person and write a few notes first."
        return
    new_name = choice.strip() if isinstance(choice, str) else None
    try:
        with st.spinner("Saving and writing your follow-ups…"):
            person, result = data.log_chat(
                None if new_name else choice, new_name,
                (state.get("chat_company") or "").strip(), (state.get("chat_role") or "").strip(),
                state.chat_kind, state.chat_day, notes, state.chat_thanks, state.chat_follow,
            )
    except Exception as exc:   # show it on the page and keep what you typed
        state.chat_error = f"Couldn't save the chat: {exc}"
        return
    state.chat_result = {"person_id": person["id"], "name": person["name"],
                         "kind": state.chat_kind, **result}
    # Clear the form for the next chat.
    for key in ("chat_person", "chat_company", "chat_role"):
        state.pop(key, None)
    state.chat_notes = ""
    state.chat_day = today


# ---- Result of the last save --------------------------------------------------
if state.get("chat_error"):
    st.error(state.pop("chat_error"))

result = state.get("chat_result")
if result:
    with st.container(border=True):
        made = f"{result['created']} new task{'s' if result['created'] != 1 else ''}"
        if result["updated"]:
            made += f", {result['updated']} updated"
        st.success(f"Logged a {CHAT_KINDS[result['kind']].lower()} with "
                   f"**{cards.safe(result['name'])}** · {made}.")
        if result["warning"]:
            st.warning(result["warning"])
        open_by_id = {t["id"]: t for t in data.open_tasks()}
        people_by_id = data.people_by_id()
        for task_id in result["task_ids"]:
            if task_id in open_by_id:
                cards.task_card(open_by_id[task_id], today, people_by_id)
        with st.container(horizontal=True, vertical_alignment="center"):
            st.page_link("app_pages/person.py", label=f"Open {result['name']}'s page",
                         icon=":material/person:", query_params={"id": str(result["person_id"])})
            if st.button("Dismiss", key="chat_dismiss", type="tertiary"):
                state.pop("chat_result")
                st.rerun()

# ---- First time: no one to pick yet --------------------------------------------
if not people and not result:
    if empty_state("log_chat", "forum", "Log your first chat",
                   "Had a coffee chat, call or event? Type their name and a few notes below. "
                   f"{APP_NAME} saves it and writes your thank-you and follow-up tasks. "
                   "Import LinkedIn first to pick people from a list.",
                   "Import LinkedIn", button_icon=":material/upload_file:", primary=False):
        go_import_linkedin()

# ---- The form -----------------------------------------------------------------
choice = st.selectbox("Who", list(by_id), format_func=person_label, index=None, key="chat_person",
                      placeholder="Pick someone, or type a new name", accept_new_options=True)
if isinstance(choice, str) and choice.strip():
    st.caption(f"New person: **{cards.safe(choice.strip())}**. Add where they work (optional):")
    with st.container(horizontal=True):
        st.text_input("Company", key="chat_company", placeholder="e.g. Fanatics")
        st.text_input("Role", key="chat_role", placeholder="e.g. Data Analyst")

st.segmented_control("Type", list(CHAT_KINDS), format_func=CHAT_KINDS.get, default="coffee_chat",
                     required=True, key="chat_kind")
st.date_input("Date", value=today, max_value=today, key="chat_day", format="MM/DD/YYYY")
st.text_area("Notes", key="chat_notes", height=160,
             placeholder="talked about NBA analytics, send trade dashboard")

st.toggle(f"Thank-you task (due in {THANK_YOU_DUE_DAYS} day{'s' if THANK_YOU_DUE_DAYS != 1 else ''})",
          value=True, key="chat_thanks")
st.toggle(f"Follow-up task (in {FOLLOW_UP_DUE_DAYS // 7} weeks)", value=True, key="chat_follow")
st.caption("Anything you promised in your notes becomes its own task too.")

st.button("Save chat", type="primary", width="stretch", icon=":material/save:", on_click=_save)
