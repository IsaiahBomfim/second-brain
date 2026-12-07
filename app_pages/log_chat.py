"""LOG A CHAT: a quick, phone-friendly form for coffee chats, calls and events.

Saving logs the interaction and a note, then creates a thank-you task, a follow-up
task, and a task for anything you promised (see chats.py).

Dashboard: stat tiles on top, the form on the left, and a side panel with the picked
person's mini profile, the chats you logged recently, and a few good coffee chat questions.
"""

from datetime import date, timedelta

import streamlit as st

from chats import CHAT_KINDS
from config import APP_NAME, FOLLOW_UP_DUE_DAYS, THANK_YOU_DUE_DAYS
from webapp import cards, data, layout
from webapp.empty import empty_state, go_import_linkedin

CHAT_TYPES = {"coffee_chat", "call", "event"}   # what counts as a chat (same as Today's goal)
RECENT_MAX = 5
STREAK_WEEKS = 52          # look back at most this many weeks for the streak
# Open-ended questions that get people talking about their work (the tip card).
QUESTIONS = [
    "What does a normal week look like for you?",
    "What's a project you're proud of, and how did it start?",
    "What do you wish you'd known when you were in my spot?",
    "What skills matter most on your team right now?",
    "Is there anyone else you think I should talk to?",
]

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


# ---- Stat tiles ------------------------------------------------------------------
chats = sorted((i for i in data.interactions() if i.get("type") in CHAT_TYPES and i.get("person_id")),
               key=lambda i: (i["date"], i.get("id") or 0), reverse=True)
chat_days = [date.fromisoformat(i["date"][:10]) for i in chats]
week_start = today - timedelta(days=today.weekday())
goal = data.chat_goal()
this_week = sum(week_start <= d <= today for d in chat_days)
month = [i for i, d in zip(chats, chat_days) if today - timedelta(days=30) < d <= today]
streak = 0                                    # full weeks before this one that met the goal
for w in range(1, STREAK_WEEKS + 1):
    start = week_start - timedelta(weeks=w)
    if sum(start <= d < start + timedelta(days=7) for d in chat_days) < goal:
        break
    streak += 1
chat_tasks = [t for t in data.open_tasks() if t.get("source") == "chat"]
late = sum(bool(t.get("due")) and t["due"] < today.isoformat() for t in chat_tasks)
layout.stat_tiles([
    {"label": "This week", "value": this_week,
     "hint": "goal met" if this_week >= goal else f"goal {goal}", "color": "green" if this_week >= goal else "gray",
     "help": "Coffee chats, calls and events since Monday. Change the goal in Settings."},
    {"label": "Last 30 days", "value": len(month),
     "hint": f"with {len({i['person_id'] for i in month})} people" if month else "none yet"},
    {"label": "Goal streak", "value": f"{streak} wk",
     "hint": "weeks in a row" if streak else f"{goal} in a week starts one",
     "color": "green" if streak else "gray",
     "help": f"Full weeks in a row, before this one, with at least {goal} chats."},
    {"label": "Follow-ups open", "value": len(chat_tasks),
     "hint": f"{late} overdue" if late else "all on time", "color": "red" if late else "gray",
     "help": "Thank-yous, follow-ups and promises from chats you logged, not done yet."},
])

main, side = layout.split()


# ---- Side panel ------------------------------------------------------------------

def person_panel():
    """Whoever is picked in Who: warmth, last contact, notes and open tasks."""
    choice = state.get("chat_person")
    p = by_id.get(choice) if not isinstance(choice, str) else None
    with layout.panel("Who you're logging", key="chat_who"):
        if isinstance(choice, str) and choice.strip():
            st.caption(f"**{cards.safe(choice.strip())}** is new. Saving adds them to People.")
            return
        if not p:
            st.caption("Pick someone in Who to see their warmth, last contact, notes and open tasks here.")
            return
        st.markdown(f"**{cards.safe(p['name'])}** {cards.stars(p.get('importance'))}")
        who = " · ".join(cards.safe(x) for x in (p.get("role"), cards.company_name(p, companies_by_id)) if x)
        if who:
            st.caption(who)
        st.caption(f"Warmth {p['warmth']} {cards.warmth_dot(p)} · last contact "
                   f"{cards.days_ago(p.get('last_contact_date'), today)}")
        notes = data.person_notes(p["id"])[:2]
        for n in notes:
            text = " ".join((n.get("text") or "").split())
            st.caption(f":material/sticky_note_2: {cards.safe(text[:140])}{'…' if len(text) > 140 else ''}")
        tasks = sorted((t for t in data.open_tasks() if t.get("person_id") == p["id"]),
                       key=lambda t: t.get("due") or "9999")
        for t in tasks[:3]:
            due = ""
            if t.get("due"):
                due = f" · due {cards.short_date(date.fromisoformat(t['due']), today)}"
                due = f":red[{due}]" if t["due"] < today.isoformat() else due
            st.caption(f":material/check_box_outline_blank: {cards.safe(t['title'])}{due}")
        if not notes and not tasks:
            st.caption("No notes or open tasks yet.")
        st.page_link("app_pages/person.py", label="Open their page", icon=":material/person:",
                     query_params={"id": str(p["id"])})


def recent_panel():
    """The last few chats you logged, newest first."""
    with layout.panel("Recent chats", key="chat_recent"):
        if not chats:
            st.caption("Chats you log show up here.")
            return
        for i in chats[:RECENT_MAX]:
            p = by_id.get(i["person_id"])
            name = p["name"] if p else "Someone"
            st.markdown(f"**{cards.safe(name)}** · {CHAT_KINDS.get(i['type'], i['type'])}")
            summary = " ".join((i.get("summary") or "").split())
            when = cards.short_date(date.fromisoformat(i["date"][:10]), today)
            st.caption(f"{when}" + (f" · {cards.safe(summary[:90])}{'…' if len(summary) > 90 else ''}"
                                    if summary else ""))


def tips_panel():
    with layout.panel("Good coffee chat questions", "Open questions get people talking about their "
                      "work. Pick two or three.", key="chat_tips"):
        st.markdown("\n".join(f"- {q}" for q in QUESTIONS))


with main:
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

with side:
    person_panel()
    recent_panel()
    tips_panel()
