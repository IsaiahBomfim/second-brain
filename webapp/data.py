"""Reading and writing Supabase from the app.

Reads are cached for 60 seconds (st.cache_data), so flipping between pages is fast
and Supabase isn't hit on every click. Every write clears the cache, so you see
your change right away. The 🔄 button calls refresh().

DEMO MODE: every read and write goes through client(). In demo mode that's an
in-memory copy of fake data (demo.py) kept in this browser session only, so the
pages and buttons work exactly the same but never touch Supabase or Claude.
"""

import copy
import functools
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
import demo
import linkedin
import listings as listings_mod
import matching
import outreach
import people as people_mod
import student_profile
from config import TIMEZONE, WEEKLY_CHAT_GOAL
from warmth import score_people
from webapp import access

CACHE_SECONDS = 60


# ---------------------------------------------------------------------------
# First-time welcome (per login email; works the same in demo mode)
# ---------------------------------------------------------------------------

WELCOMED_KEY = "welcomed"


def seen_welcome(email):
    """Has this login seen the welcome screen before? Asks Supabase once per session.
    If the user_state table is missing (schema.sql not re-run) or the database can't be
    reached, says no: the welcome then shows once per browser session instead."""
    state = st.session_state
    if WELCOMED_KEY not in state:
        try:
            rows = (_supabase().table("user_state").select("email")
                    .eq("email", (email or "").lower()).limit(1).execute().data)
            state[WELCOMED_KEY] = bool(rows) and bool(email)
        except Exception:
            state[WELCOMED_KEY] = False
    return state[WELCOMED_KEY]


def mark_welcomed(email):
    """Remember that this login has seen the welcome (in Supabase if possible)."""
    st.session_state[WELCOMED_KEY] = True
    if not email:
        return
    try:
        _supabase().table("user_state").upsert({"email": email.lower()}, on_conflict="email",
                                                 ignore_duplicates=True).execute()
    except Exception:
        pass   # no table yet: the session flag above still hides it until the next visit


# ---------------------------------------------------------------------------
# Feedback (the 💬 button). Always the real database, even in demo mode: viewers are
# always in the demo, and their feedback is the point. Only the owner can read it.
# ---------------------------------------------------------------------------

FEEDBACK_FIELDS = ("good", "confusing", "other")
FEEDBACK_MAX = 2000           # characters per box (schema.sql checks it too)


def send_feedback(page, **answers):
    """Save one feedback form: good / confusing / other (any can be empty, not all)."""
    row = {f: (answers.get(f) or "").strip()[:FEEDBACK_MAX] or None for f in FEEDBACK_FIELDS}
    if not any(row.values()):
        raise ValueError("Write something in at least one box first.")
    email = (st.user.get("email") or "").strip().lower()
    _supabase().table("feedback").insert({"email": email, "page": page, **row}).execute()


def feedback_list(limit=500):
    """Everything sent, newest first. Owner only."""
    if not access.is_owner():
        raise PermissionError("Only the app's owner can read feedback.")
    return (_supabase().table("feedback").select("*").order("created_at", desc=True)
            .limit(limit).execute().data)



# ---------------------------------------------------------------------------
# Error log (webapp/errors.py writes it when a page breaks). Real database even in demo
# mode, like feedback: viewers' errors are the ones worth knowing about.
# ---------------------------------------------------------------------------

ERROR_MAX = 8000              # characters of traceback kept per error


def log_error(page, error, details=None):
    """Save one error: the page, "Type: message", and the traceback text."""
    email = (st.user.get("email") or "").strip().lower() or None
    _supabase().table("errors").insert({
        "page": page, "error": error[:1000], "details": (details or "")[-ERROR_MAX:] or None,
        "email": email, "demo": is_demo(),
    }).execute()


def error_list(limit=500):
    """Logged errors, newest first. Owner only."""
    if not access.is_owner():
        raise PermissionError("Only the app's owner can read the error log.")
    return (_supabase().table("errors").select("*").order("created_at", desc=True)
            .limit(limit).execute().data)

GOAL_KEY = "weekly_chat_goal"


def chat_goal():
    """Your weekly networking goal (chats a week). Saved per login in user_state; until
    you change it (or in demo mode), config.py's WEEKLY_CHAT_GOAL."""
    state = st.session_state
    if is_demo():
        return state.get("demo_" + GOAL_KEY, WEEKLY_CHAT_GOAL)
    if GOAL_KEY not in state:
        state[GOAL_KEY] = WEEKLY_CHAT_GOAL
        try:
            rows = (_supabase().table("user_state").select(GOAL_KEY)
                    .eq("email", profile_email()).limit(1).execute().data)
            if rows and rows[0].get(GOAL_KEY):
                state[GOAL_KEY] = rows[0][GOAL_KEY]
        except Exception:
            pass   # no column yet (schema.sql not re-run): use the default
    return state[GOAL_KEY]


def set_chat_goal(n):
    """Save a new weekly goal (demo mode: only for this session)."""
    n = max(1, min(20, int(n)))
    if is_demo():
        st.session_state["demo_" + GOAL_KEY] = n
        return
    _supabase().table("user_state").upsert({"email": profile_email(), GOAL_KEY: n},
                                           on_conflict="email").execute()
    st.session_state[GOAL_KEY] = n


def client():
    """The database: your real Supabase, or this session's demo copy in demo mode."""
    return _demo_db() if is_demo() else _supabase()


@st.cache_resource
def _supabase():
    """One Supabase connection for the whole app, using Streamlit secrets."""
    return create_client(st.secrets["SUPABASE_URL"], st.secrets["SUPABASE_KEY"])


# ---------------------------------------------------------------------------
# Demo mode
# ---------------------------------------------------------------------------

DEMO_KEY = "demo_on"        # st.session_state[DEMO_KEY]: True while demo mode is on


def is_demo():
    """Demo mode: always for viewers (webapp/access.py), else the owner's switch."""
    return access.is_viewer() or bool(st.session_state.get(DEMO_KEY, False))


@st.cache_data(show_spinner="Making up a network…", max_entries=2)
def _demo_tables(day):
    """The fake data for a date (made once per day, shared by every session)."""
    return demo.build(day)


def _demo_db():
    """This session's demo database. Buttons change it; nothing else sees it."""
    db = st.session_state.get("_demo_db")
    if db is None or st.session_state.get("_demo_day") != today():
        db = st.session_state["_demo_db"] = demo.MemoryDB(_demo_tables(today()))
        st.session_state["_demo_day"] = today()
        st.session_state["_demo_memo"] = {}
    return db


def reset_demo():
    """Throw away this session's demo changes and start from fresh fake data."""
    for k in ("_demo_db", "_demo_day", "_demo_memo"):
        st.session_state.pop(k, None)


def _cached(**options):
    """st.cache_data for real data; in demo mode, a per-session memo that's redone
    whenever the demo data changes (so demo sessions never share or see real data)."""
    def wrap(func):
        real = st.cache_data(**{"ttl": CACHE_SECONDS, "show_spinner": False, **options})(func)

        @functools.wraps(func)
        def call(*args, **kwargs):
            if not is_demo():
                return real(*args, **kwargs)
            db = _demo_db()
            memo = st.session_state.setdefault("_demo_memo", {})
            key = (func.__name__, repr(args), repr(sorted(kwargs.items())))
            if key not in memo or memo[key][0] != db.version:
                memo[key] = (db.version, func(*args, **kwargs))
            return copy.deepcopy(memo[key][1])
        return call
    return wrap


# Locally, the app can use the same ANTHROPIC_API_KEY as the terminal commands (.env).
# On Streamlit Cloud there's no .env, so the key must be in the app's Secrets.
load_dotenv(Path(__file__).resolve().parent.parent / ".env")


def claude():
    """Claude client for LOG A CHAT, or None if there's no ANTHROPIC_API_KEY in
    .streamlit/secrets.toml or .env (then the messages fall back to simple templates).
    Looked up on every save, so adding the key works without restarting the app."""
    if is_demo():
        return None      # demo mode never calls Claude (no cost, nothing sent anywhere)
    key = st.secrets.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_API_KEY")
    return _claude_client(key) if key else None


@st.cache_resource
def _claude_client(key):
    return anthropic.Anthropic(api_key=key)


def today():
    return datetime.now(ZoneInfo(TIMEZONE)).date()


def refresh():
    if is_demo():
        st.session_state["_demo_memo"] = {}
    else:
        st.cache_data.clear()


# ---------------------------------------------------------------------------
# Cached reads (never include raw email text)
# ---------------------------------------------------------------------------

@_cached()
def open_tasks():
    return dbmod.load_open_tasks(client())


@_cached()
def people():
    """People with warmth scores added."""
    rows = dbmod.load_people(client())
    return score_people(rows, interactions(), today())


@_cached()
def interactions():
    return dbmod.load_interactions(client())


@_cached()
def companies():
    return dbmod.load_companies(client())


@_cached()
def latest_briefing():
    """The most recent saved briefing, or None."""
    rows = (client().table("briefings").select("date, subject, text, reconnect")
            .order("date", desc=True).limit(1).execute().data)
    return rows[0] if rows else None


@_cached()
def applications():
    return dbmod.load_applications(client())


@_cached()
def application_notes():
    """{application_id: [notes, newest first]}."""
    notes = {}
    for n in dbmod.load_application_notes(client()):
        notes.setdefault(n["application_id"], []).append(n)
    return notes


@_cached()
def person_notes(person_id):
    return dbmod.load_notes(client(), person_id)


@_cached()
def people_raw():
    """People rows without warmth (the Brain page scores them as of a past date)."""
    return dbmod.load_people(client())


@_cached()
def all_notes():
    return dbmod.load_all_notes(client())


@_cached()
def event_tasks():
    return dbmod.load_event_tasks(client())


@_cached()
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


@_cached()
def brain_structure(show_me=False):
    """The Brain graph's nodes and links (rebuilt only when the data changes)."""
    import brain   # here, not at the top: only the Brain page needs it
    all_topics, person_topics = topics()
    return brain.build_structure(people_raw(), companies(), interactions(), applications(),
                                 all_notes(), event_tasks(), today(),
                                 topics=all_topics, person_topics=person_topics, show_me=show_me)


@_cached(ttl=6 * 3600, show_spinner="Writing check-in lines…")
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


@_cached(show_spinner="Reading your connections…", max_entries=2)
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
    if is_demo():
        result["warning"] = ("Demo mode doesn't use Claude, so the messages are simple templates "
                             "and promises in your notes aren't turned into tasks.")
    refresh()
    return person, result


# ---------------------------------------------------------------------------
# Internship finder: your profile
# ---------------------------------------------------------------------------

def profile_email():
    """Whose profile: your login, or the made-up student in demo mode."""
    return demo.DEMO_EMAIL if is_demo() else (st.user.get("email") or "").lower()


@_cached()
def _profile(email):
    return dbmod.load_profile(client(), email) if email else None


def profile():
    """Your saved profile (cleaned up), or None if you haven't made one yet."""
    row = _profile(profile_email())
    return student_profile.clean(row) if row else None


def save_profile(fields):
    email = profile_email()
    if not email:
        raise RuntimeError("Log in to save a profile.")
    dbmod.save_profile(client(), student_profile.stamp(fields, email))
    refresh()


def read_resume(pdf_bytes):
    """What your resume says, for the profile form to review. Demo mode never sends the
    file anywhere: it returns a sample instead. Raises with a readable message."""
    problem = student_profile.check_pdf(pdf_bytes)
    if problem:
        raise ValueError(problem)
    if is_demo():
        return copy.deepcopy(student_profile.SAMPLE_RESUME)
    client_ = claude()
    if client_ is None:
        raise RuntimeError("Reading a resume needs ANTHROPIC_API_KEY (in .env or the app's secrets).")
    return student_profile.read_resume(client_, pdf_bytes)


# ---------------------------------------------------------------------------
# Internship finder: listings (refreshed every morning by the GitHub Action)
# ---------------------------------------------------------------------------

@_cached()
def listings(include_closed=False):
    """Open internship listings (newest first). Demo mode: made-up ones."""
    rows = dbmod.load_listings(client(), include_closed)
    return sorted(rows, key=lambda r: (r["first_seen"] or "", r["id"]), reverse=True)


@_cached()
def job_boards():
    return dbmod.load_job_boards(client())


def refresh_listings():
    """Read every source now (what the morning run does). Returns the stats, or None in
    demo mode, which never fetches anything."""
    if is_demo():
        return None
    stats = listings_mod.refresh(client(), today(), profile(), log=lambda *_: None)
    refresh()
    return stats


# ---------------------------------------------------------------------------
# Internship finder: matching (scores are saved; see matching.py)
# ---------------------------------------------------------------------------

@_cached()
def listing_scores():
    return {s["listing_id"]: s for s in dbmod.load_listing_scores(client())}


def match_plan():
    """What passes your filter, and what still needs a score (with the cost)."""
    return matching.plan(listings(), listing_scores(), profile() or {}, today(), companies(),
                         outreach.index_people(people(), companies()))


def matches(plan=None):
    """Every listing that passes your filter, scored ones first (highest score)."""
    return matching.ranked(plan or match_plan(), listing_scores())


def score_matches():
    """Score what match_plan says needs it. Demo mode makes up scores (no Claude).
    Returns the stats. Raises with a readable message."""
    if is_demo():
        stats = matching.score(client(), profile() or {}, today(), matching.demo_scorer, model="demo",
                               log=lambda *_: None)
    else:
        client_ = claude()
        if client_ is None:
            raise RuntimeError("Scoring needs ANTHROPIC_API_KEY (in .env or the app's secrets).")
        stats = matching.score(client(), profile() or {}, today(), matching.claude_scorer(client_),
                               log=lambda *_: None)
    refresh()
    return stats


def draft_reach_out(listing, person_id):
    """(message, written_by) for "Reach out first": Claude's draft, or a template in demo
    mode, without a key, or if Claude fails. Nothing is sent: you copy it."""
    person = people_by_id().get(person_id)
    if person is None:
        raise RuntimeError("That person isn't in your network any more.")
    key = claude()
    if key is None:
        return outreach.fallback(person, listing, profile()), "template"
    mine = [i for i in interactions() if i.get("person_id") == person_id and i.get("summary")]
    last = max(mine, key=lambda i: i["date"])["summary"] if mine else None
    try:
        return outreach.draft(key, person, listing, profile(), last, today()), "claude"
    except Exception:            # noqa: BLE001 - the template is good enough
        return outreach.fallback(person, listing, profile()), "template"


# ---------------------------------------------------------------------------
# Internship finder: Save and Dismiss
# ---------------------------------------------------------------------------

@_cached()
def listing_actions():
    """{listing_id: {"status": "saved" | "dismissed", "application_id"}}."""
    return {a["listing_id"]: a for a in dbmod.load_listing_actions(client())}


def save_listing(listing):
    """Add a listing to Applications as "interested". Returns (application_id, created)."""
    app_id, created = apps.save_listing(client(), listing, today())
    dbmod.set_listing_action(client(), listing["id"], "saved", app_id)
    refresh()
    return app_id, created


def dismiss_listing(listing_id):
    dbmod.set_listing_action(client(), listing_id, "dismissed")
    refresh()


def restore_listing(listing_id):
    """Undo a dismiss (a saved listing stays in Applications)."""
    dbmod.clear_listing_action(client(), listing_id)
    refresh()
