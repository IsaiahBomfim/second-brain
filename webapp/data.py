"""Reading and writing Supabase from the app.

Reads are cached for 60 seconds (st.cache_data), so flipping between pages is fast
and Supabase isn't hit on every click. Every write clears the cache, so you see
your change right away. The 🔄 button calls refresh().
"""

from datetime import datetime
from zoneinfo import ZoneInfo

import streamlit as st
from supabase import create_client

import actions
import db as dbmod
from config import TIMEZONE
from warmth import score_people

CACHE_SECONDS = 60


@st.cache_resource
def client():
    """One Supabase connection for the whole app, using Streamlit secrets."""
    return create_client(st.secrets["SUPABASE_URL"], st.secrets["SUPABASE_KEY"])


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


def log_contact(person_id, summary="Logged contact (app)"):
    actions.log_contact(client(), person_id, today(), summary=summary)
    refresh()
