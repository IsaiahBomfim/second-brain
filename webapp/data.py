"""Reading and writing Supabase from the app.

Reads are cached for 60 seconds (st.cache_data), so flipping between pages is fast
and Supabase isn't hit on every click. Every write clears the cache, so you see
your change right away. The 🔄 button calls refresh().
"""

import os
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import anthropic
import streamlit as st
from dotenv import load_dotenv
from supabase import create_client

import actions
import applications as apps
import chats
import db as dbmod
import linkedin
import people as people_mod
from config import TIMEZONE
from warmth import score_people

CACHE_SECONDS = 60


@st.cache_resource
def client():
    """One Supabase connection for the whole app, using Streamlit secrets."""
    return create_client(st.secrets["SUPABASE_URL"], st.secrets["SUPABASE_KEY"])


# Locally, the app can use the same ANTHROPIC_API_KEY as the terminal commands (.env).
# On Streamlit Cloud there's no .env, so the key must be in the app's Secrets.
load_dotenv(Path(__file__).resolve().parent.parent / ".env")


def claude():
    """Claude client for LOG A CHAT, or None if there's no ANTHROPIC_API_KEY in
    .streamlit/secrets.toml or .env (then the messages fall back to simple templates).
    Looked up on every save, so adding the key works without restarting the app."""
    key = st.secrets.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_API_KEY")
    return _claude_client(key) if key else None


@st.cache_resource
def _claude_client(key):
    return anthropic.Anthropic(api_key=key)


def today():
    return datetime.now(ZoneInfo(TIMEZONE)).date()


def refresh():
    st.cache_data.clear()


# ---------------------------------------------------------------------------
# Cached reads (never include raw email text)
# ---------------------------------------------------------------------------

@st.cache_data(ttl=CACHE_SECONDS, show_spinner=False)
def open_tasks():
    return dbmod.load_open_tasks(client())


@st.cache_data(ttl=CACHE_SECONDS, show_spinner=False)
def people():
    """People with warmth scores added."""
    rows = dbmod.load_people(client())
    return score_people(rows, interactions(), today())


@st.cache_data(ttl=CACHE_SECONDS, show_spinner=False)
def interactions():
    return dbmod.load_interactions(client())


@st.cache_data(ttl=CACHE_SECONDS, show_spinner=False)
def companies():
    return dbmod.load_companies(client())


@st.cache_data(ttl=CACHE_SECONDS, show_spinner=False)
def latest_briefing():
    """The most recent saved briefing, or None."""
    rows = (client().table("briefings").select("date, subject, text, reconnect")
            .order("date", desc=True).limit(1).execute().data)
    return rows[0] if rows else None


@st.cache_data(ttl=CACHE_SECONDS, show_spinner=False)
def applications():
    return dbmod.load_applications(client())


@st.cache_data(ttl=CACHE_SECONDS, show_spinner=False)
def application_notes():
    """{application_id: [notes, newest first]}."""
    notes = {}
    for n in dbmod.load_application_notes(client()):
        notes.setdefault(n["application_id"], []).append(n)
    return notes


@st.cache_data(ttl=CACHE_SECONDS, show_spinner=False)
def person_notes(person_id):
    return dbmod.load_notes(client(), person_id)


@st.cache_data(ttl=CACHE_SECONDS, show_spinner=False)
def people_raw():
    """People rows without warmth (the Brain page scores them as of a past date)."""
    return dbmod.load_people(client())


@st.cache_data(ttl=CACHE_SECONDS, show_spinner=False)
def all_notes():
    return dbmod.load_all_notes(client())


@st.cache_data(ttl=CACHE_SECONDS, show_spinner=False)
def event_tasks():
    return dbmod.load_event_tasks(client())


@st.cache_data(ttl=CACHE_SECONDS, show_spinner=False)
def topics():
    """(topics, person_topics). Empty until schema.sql has been re-run for Brain v2."""
    try:
        return dbmod.load_topics(client()), dbmod.load_person_topics(client())
    except Exception:    # noqa: BLE001 - the tables don't exist yet: show the graph without topics
        return [], []


def person_topic_names(person_id):
    """Topic names for one person, e.g. ["Data analytics", "Sports"]."""
    all_topics, links = topics()
    names = {t["id"]: t["name"] for t in all_topics}
    return sorted(names[pt["topic_id"]] for pt in links
                  if pt["person_id"] == person_id and pt["topic_id"] in names)


@st.cache_data(ttl=CACHE_SECONDS, show_spinner=False)
def brain_structure(show_me=False):
    """The Brain graph's nodes and links (rebuilt only when the data changes)."""
    import brain   # here, not at the top: only the Brain page needs it
    all_topics, person_topics = topics()
    return brain.build_structure(people_raw(), companies(), interactions(), applications(),
                                 all_notes(), event_tasks(), today(),
                                 topics=all_topics, person_topics=person_topics, show_me=show_me)


@st.cache_data(ttl=6 * 3600, show_spinner="Writing check-in lines…")
def check_in_lines(person_ids, day):
    """{person_id: line} for "Who should I reach out to?". Reuses this morning's
    RECONNECT lines; Claude writes the rest (a simple template if there's no key).
    Cached for 6 hours, so asking again doesn't cost anything."""
    saved = {r["id"]: r.get("check_in_line") for r in (latest_briefing() or {}).get("reconnect") or []}
    lines = {pid: saved[pid] for pid in person_ids if saved.get(pid)}
    missing = [p for p in people() if p["id"] in person_ids and p["id"] not in lines]
    if missing:
        by_company = companies_by_id()
        for p in missing:   # the prompt wants a company name
            p["company"] = (by_company.get(p.get("company_id")) or {}).get("name") or p.get("company")
        summaries = dbmod.last_message_summaries(client(), [p["id"] for p in missing])
        key = claude()
        lines.update(people_mod.check_in_lines(missing, summaries, day, client=key)
                     if key else {p["id"]: people_mod._fallback_line(p) for p in missing})
    return lines


def people_by_id():
    return {p["id"]: p for p in people()}


def companies_by_id():
    return {c["id"]: c for c in companies()}


# ---------------------------------------------------------------------------
# Writes (each one clears the cache)
# ---------------------------------------------------------------------------

def complete_task(task):
    actions.complete_tasks(client(), [task], today())
    refresh()


def snooze_task(task_id, until):
    actions.snooze_task(client(), task_id, until)
    refresh()


def log_contact(person_id, summary="Logged contact (app)", kind="other", day=None):
    actions.log_contact(client(), person_id, day or today(), kind=kind, summary=summary)
    refresh()


def set_importance(person_id, level):
    actions.set_importance(client(), person_id, level)
    refresh()


def add_note(person_id, company_id, text):
    actions.add_note(client(), person_id, company_id, text)
    refresh()


def finish_next_step(application_id):
    actions.finish_next_step(client(), application_id, today())
    refresh()


def add_application(company, role, status, applied_date, location=None, next_step=None,
                    next_step_due=None, portal_link=None):
    """Returns (application_id, created): an existing company + role is updated instead."""
    result = apps.add_application(client(), company, role, status, applied_date, today(),
                                  location=location, next_step=next_step,
                                  next_step_due=next_step_due, portal_link=portal_link)
    refresh()
    return result


def set_application_status(application, status):
    apps.set_status(client(), application, status, today())
    refresh()


def add_application_note(application, text):
    apps.add_note(client(), application, text)
    refresh()


@st.cache_data(ttl=CACHE_SECONDS, show_spinner="Reading your connections…", max_entries=2)
def plan_linkedin_import(file_bytes):
    """What importing this Connections.csv would do (nothing is saved yet).
    Raises ValueError if it isn't LinkedIn's connections file."""
    return linkedin.plan_import(linkedin.parse_connections(file_bytes), dbmod.load_people(client()),
                                dbmod.load_companies(client()))


def import_linkedin(plan):
    """Save a plan from plan_linkedin_import(). Returns linkedin.apply_import()'s counts."""
    stats = linkedin.apply_import(client(), plan)
    refresh()
    return stats


def log_chat(person_id, new_name, company, role, kind, day, notes, thank_you, follow_up):
    """Save a chat (with a new person if new_name is given) and create its follow-up tasks.
    Returns (person, result) where result is what chats.save_chat() returns."""
    db = client()
    if new_name:
        person = chats.find_or_create_person(db, new_name, company, role, kind, day)
    else:
        person = db.table("people").select("*").eq("id", person_id).execute().data[0]
    company_name = (companies_by_id().get(person.get("company_id")) or {}).get("name") \
        or person.get("company")
    result = chats.save_chat(db, claude(), person, company_name, kind, day, notes, today(),
                             thank_you=thank_you, follow_up=follow_up)
    refresh()
    return person, result
