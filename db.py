"""Everything that talks to Supabase (our Postgres database / long-term memory)."""

import os
import re
from datetime import datetime, timedelta, timezone

from supabase import create_client

PRIORITY_RANK = {"ignore": 0, "low": 1, "medium": 2, "high": 3}
MAX_PREP_NOTES = 4
# Task columns we write. Anything else on a task row (id, status...) is left alone.
TASK_FIELDS = ("title", "description", "action", "merge_key", "source", "gmail_id", "due",
               "event_time", "prep_notes", "priority", "reply_opener", "message_count",
               "person_id")
# What triage says about job applications, saved on each message.
APPLICATION_MESSAGE_FIELDS = ("is_application_update", "application_company", "application_role",
                              "application_status", "next_step", "next_step_due", "portal_link")
# Message columns that people.record_contacts() needs.
CONTACT_COLUMNS = ("gmail_id, source, sender, sender_email, company, received_at, "
                   "priority, action, sender_is_person, sender_role")


def get_db():
    """Connect to Supabase using the SUPABASE_URL and SUPABASE_KEY environment variables."""
    url, key = os.environ.get("SUPABASE_URL"), os.environ.get("SUPABASE_KEY")
    if not url or not key:
        raise SystemExit("Missing SUPABASE_URL or SUPABASE_KEY. Add them to .env.")
    return create_client(url, key)


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------

PAGE_SIZE = 1000  # Supabase returns at most 1,000 rows per request


def _all_rows(build_query):
    """Fetch every row, 1,000 at a time. build_query() must return a fresh query."""
    rows, start = [], 0
    while True:
        page = build_query().range(start, start + PAGE_SIZE - 1).execute().data
        rows += page
        if len(page) < PAGE_SIZE:
            return rows
        start += PAGE_SIZE


def existing_gmail_ids(db, gmail_ids):
    """Return the subset of gmail_ids that are already in the messages table."""
    found = set()
    # Ask in chunks of 100 so the request URL never gets too long.
    for start in range(0, len(gmail_ids), 100):
        chunk = gmail_ids[start:start + 100]
        rows = db.table("messages").select("gmail_id").in_("gmail_id", chunk).execute().data
        found.update(r["gmail_id"] for r in rows)
    return found


def load_open_tasks(db):
    """Every task that isn't done yet."""
    return db.table("tasks").select("*").eq("status", "open").execute().data


def recent_messages(db, hours=24):
    """Messages saved in the last `hours` hours (used for the low-priority summary)."""
    since = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
    return (db.table("messages")
            .select("gmail_id, source, sender, summary, priority, action")
            .gte("created_at", since)
            .execute().data)


# ---------------------------------------------------------------------------
# Writing
# ---------------------------------------------------------------------------

def _normalize(text):
    """'Adamian Tour!' and 'adamian tour' should count as the same thing."""
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def tidy_notes(notes, limit=MAX_PREP_NOTES):
    """Drop repeated or near-repeated notes and keep the first `limit` (most important first).

    Two notes count as repeats when most of the shorter one's words appear in the
    other: "closed-toe shoes required" and "comfortable closed-toe shoes" share
    3 of 4 words, so only the first is kept.
    """
    kept, kept_words = [], []
    for note in notes or []:
        words = set(_normalize(note).split())
        if not words:
            continue
        if any(len(words & w) / min(len(words), len(w)) >= 0.6 for w in kept_words):
            continue
        kept.append(note.strip())
        kept_words.append(words)
    return kept[:limit]


def _from_linkedin_itself(r, e):
    """True for emails written by LinkedIn the company (surveys, promos), not a person."""
    return e["source"] == "linkedin" and _normalize(r["sender_name"]).startswith("linkedin")


def _task_from_result(r, e):
    """Turn one triage result into a task dict, or None if it needs no task."""
    action, name = r["action"], r["sender_name"] or "someone"
    if r["priority"] == "ignore" or action not in ("reply", "accept_connection", "event", "todo"):
        return None
    if _from_linkedin_itself(r, e):  # belt and braces: the prompt already says to ignore these
        return None

    task = {
        "action": action,
        "description": r["summary"],
        "source": e["source"],
        "gmail_id": e["gmail_id"],
        "priority": r["priority"],
        "prep_notes": tidy_notes(r["prep_notes"]),
        "reply_opener": r["suggested_reply_opener"],
        "event_time": None,
        "message_count": 1,
    }
    if action in ("reply", "accept_connection"):
        # Same person = same email address, or the same name when there's no address.
        person = _normalize(r["sender_email"]) or _normalize(name) or e["gmail_id"]
        task["merge_key"] = f"{action}:{person}"
        task["title"] = f"Reply to {name}" if action == "reply" else f"Accept {name}'s connection request"
        task["due"] = r["reply_by"]
    else:
        task["merge_key"] = f"{action}:{_normalize(r['task_title'])}"
        task["title"] = r["task_title"].strip()
        task["due"] = r["event_date"] if action == "event" else r["due_date"]
        task["event_time"] = r["event_time"] if action == "event" else None
    return task


def _merge_into(existing, new):
    """Fold a newer email's task into an existing open task (changes `existing`)."""
    existing["message_count"] = (existing.get("message_count") or 1) + 1
    existing["description"] = new["description"]          # newest summary wins
    existing["reply_opener"] = new["reply_opener"] or existing.get("reply_opener")
    if PRIORITY_RANK[new["priority"]] > PRIORITY_RANK.get(existing.get("priority"), 0):
        existing["priority"] = new["priority"]
    # Claude was shown the existing notes and returns the complete merged list, most
    # important first, so a non-empty new list replaces the old one. tidy_notes is a
    # safety net that removes repeats and caps the list at 4.
    existing["prep_notes"] = tidy_notes(new["prep_notes"] or existing.get("prep_notes"))

    if new["action"] == "event":
        # The newer email has the latest info (it may be a reschedule).
        existing["due"] = new["due"] or existing.get("due")
        existing["event_time"] = new["event_time"] or existing.get("event_time")
    else:
        # Replies and to-dos: keep the EARLIER due date.
        dues = [d for d in (existing.get("due"), new["due"]) if d]
        existing["due"] = min(dues) if dues else None


def save_messages(db, emails, results):
    """Store each email with its triage result. Returns the saved rows.

    ignore_duplicates + the UNIQUE gmail_id column make saving twice harmless.
    """
    email_by_id = {e["gmail_id"]: e for e in emails}
    rows = []
    for r in results:
        e = email_by_id[r["gmail_id"]]
        rows.append({
            "gmail_id": e["gmail_id"],
            "source": e["source"],
            "sender": r["sender_name"],
            "sender_email": r["sender_email"],
            "company": r["company"],
            "sender_is_person": r["sender_is_person"],
            "sender_role": r["sender_role"],
            "subject": e["subject"],
            "received_at": e["received_at"],
            "raw_text": e["raw_text"],
            "summary": r["summary"],
            "action": r["action"],
            "needs_reply": r["needs_reply"],
            "reply_by": r["reply_by"],
            "priority": r["priority"],
            "suggested_reply_opener": r["suggested_reply_opener"],
            "task_title": r["task_title"],
            "event_date": r["event_date"],
            "event_time": r["event_time"],
            "due_date": r["due_date"],
            "prep_notes": tidy_notes(r["prep_notes"]),
            **{f: r.get(f) for f in APPLICATION_MESSAGE_FIELDS},
        })
    if rows:
        db.table("messages").upsert(rows, on_conflict="gmail_id", ignore_duplicates=True).execute()
    return rows


def save_tasks(db, emails, results, person_by_gmail=None):
    """Create or update tasks for the triaged emails. Returns (created, updated).

    person_by_gmail: {gmail_id: person_id} from people.record_contacts(), so each
    task is linked to the person it's about.
    """
    email_by_id = {e["gmail_id"]: e for e in emails}
    person_by_gmail = person_by_gmail or {}

    # Match each new task against open tasks (and against each other) by merge_key.
    open_by_key = {t["merge_key"]: t for t in load_open_tasks(db) if t.get("merge_key")}
    created, updated_ids = {}, set()
    # Oldest email first, so "newest info wins" really means the newest email.
    for r in sorted(results, key=lambda r: email_by_id[r["gmail_id"]]["received_at"]):
        task = _task_from_result(r, email_by_id[r["gmail_id"]])
        if task is None:
            continue
        task["person_id"] = person_by_gmail.get(r["gmail_id"])
        key = task["merge_key"]
        if key in created:
            target = created[key]
        elif key in open_by_key:
            target = open_by_key[key]
            updated_ids.add(target["id"])
        else:
            created[key] = task
            continue
        _merge_into(target, task)
        target["person_id"] = target.get("person_id") or task["person_id"]

    if created:
        db.table("tasks").insert(list(created.values())).execute()
    for task in open_by_key.values():
        if task["id"] in updated_ids:
            changes = {k: task.get(k) for k in TASK_FIELDS if k not in ("gmail_id", "source")}
            db.table("tasks").update(changes).eq("id", task["id"]).execute()
    return len(created), len(updated_ids)


def update_application_fields(db, results):
    """Save the application fields on messages that were already in the database
    (the applications backfill re-reads old emails)."""
    for r in results:
        db.table("messages").update({f: r.get(f) for f in APPLICATION_MESSAGE_FIELDS}) \
            .eq("gmail_id", r["gmail_id"]).execute()


def application_checked_ids(db, gmail_ids):
    """The subset of gmail_ids already saved AND already checked for application news
    (so re-running the applications backfill doesn't pay Claude twice)."""
    found = set()
    for start in range(0, len(gmail_ids), 100):
        chunk = gmail_ids[start:start + 100]
        rows = (db.table("messages").select("gmail_id, is_application_update")
                .in_("gmail_id", chunk).execute().data)
        found.update(r["gmail_id"] for r in rows if r.get("is_application_update") is not None)
    return found


def link_tasks_to_applications(db, app_by_gmail):
    """Point tasks made from application emails (assessments, interviews) at their application."""
    for gmail_id, app_id in app_by_gmail.items():
        db.table("tasks").update({"application_id": app_id}).eq("gmail_id", gmail_id).execute()


def upsert_task(db, row):
    """Insert a task, or update the open task with the same merge_key.
    Returns (task_id, created)."""
    existing = (db.table("tasks").select("id").eq("merge_key", row["merge_key"])
                .eq("status", "open").execute().data)
    if existing:
        db.table("tasks").update(row).eq("id", existing[0]["id"]).execute()
        return existing[0]["id"], False
    return db.table("tasks").insert(row).execute().data[0]["id"], True


def mark_done(db, task_ids):
    """Set status = 'done' on the given task ids."""
    if task_ids:
        db.table("tasks").update({"status": "done"}).in_("id", list(task_ids)).execute()


# ---------------------------------------------------------------------------
# People
# ---------------------------------------------------------------------------

def load_people(db):
    return _all_rows(lambda: db.table("people").select("*").order("id"))


def insert_person(db, row):
    """Insert one person and return the saved row (with its new id)."""
    return db.table("people").insert(row).execute().data[0]


def update_person(db, person_id, changes):
    db.table("people").update(changes).eq("id", person_id).execute()


def set_last_contact(db, person_ids, day):
    """Record that you were in touch with these people on `day` (an ISO date)."""
    if person_ids:
        db.table("people").update({"last_contact_date": day}).in_("id", list(person_ids)).execute()


def mark_nudged(db, person_ids, day):
    """Remember these people were in today's reconnect list, so they don't repeat daily."""
    if person_ids:
        db.table("people").update({"last_nudged": day}).in_("id", list(person_ids)).execute()


def link_messages_to_people(db, person_by_gmail):
    """Fill in messages.person_id (one request per person)."""
    by_person = {}
    for gmail_id, person_id in person_by_gmail.items():
        by_person.setdefault(person_id, []).append(gmail_id)
    for person_id, gmail_ids in by_person.items():
        db.table("messages").update({"person_id": person_id}).in_("gmail_id", gmail_ids).execute()


def link_tasks_to_people(db, person_by_gmail):
    """Fill in tasks.person_id where it's missing (used by --backfill-people)."""
    linked = 0
    for t in db.table("tasks").select("id, gmail_id, person_id").execute().data:
        person_id = person_by_gmail.get(t["gmail_id"])
        if person_id and not t.get("person_id"):
            db.table("tasks").update({"person_id": person_id}).eq("id", t["id"]).execute()
            linked += 1
    return linked


def all_messages_for_contacts(db):
    """Every saved message, with just the columns people.record_contacts() needs."""
    return _all_rows(lambda: db.table("messages").select(CONTACT_COLUMNS + ", person_id, summary").order("id"))


def last_message_summaries(db, person_ids):
    """{person_id: summary of their most recent message}."""
    if not person_ids:
        return {}
    rows = (db.table("messages").select("person_id, summary, received_at")
            .in_("person_id", list(person_ids)).execute().data)
    latest = {}
    for r in sorted(rows, key=lambda r: r["received_at"]):
        latest[r["person_id"]] = r["summary"]
    return latest


# ---------------------------------------------------------------------------
# Companies, interactions, briefings
# ---------------------------------------------------------------------------

def load_companies(db):
    return _all_rows(lambda: db.table("companies").select("*").order("id"))


def insert_company(db, row):
    return db.table("companies").insert(row).execute().data[0]


def update_company(db, company_id, changes):
    db.table("companies").update(changes).eq("id", company_id).execute()


def load_interactions(db):
    return _all_rows(lambda: db.table("interactions")
                     .select("id, person_id, company_id, type, date, summary").order("id"))


APPLICATION_COLUMNS = ("id, company_id, role, location, status, applied_date, last_update_date, "
                       "next_step, next_step_due, portal_link, furthest_status, listing_id")


def load_applications(db):
    return _all_rows(lambda: db.table("applications").select(APPLICATION_COLUMNS).order("id"))


def load_notes(db, person_id):
    """A person's notes, newest first."""
    return (db.table("notes").select("id, text, created_at").eq("person_id", person_id)
            .order("created_at", desc=True).execute().data)


def load_application_notes(db):
    """Every note attached to an application, newest first."""
    return _all_rows(lambda: db.table("notes").select("id, application_id, text, created_at")
                     .not_.is_("application_id", "null").order("created_at", desc=True))


def load_all_notes(db):
    """Every note (for the Brain graph)."""
    return _all_rows(lambda: db.table("notes")
                     .select("id, person_id, company_id, application_id, text, created_at").order("id"))


def load_event_tasks(db):
    """Every event task, open or done (for the Brain graph)."""
    return _all_rows(lambda: db.table("tasks").select("id, title, due, event_time, person_id, status")
                     .eq("action", "event").order("id"))


def insert_note(db, person_id, company_id, text):
    db.table("notes").insert({"person_id": person_id, "company_id": company_id, "text": text}).execute()


def existing_interaction_sources(db, gmail_ids):
    """Which of these Gmail ids already have an interaction."""
    found = set()
    for start in range(0, len(gmail_ids), 100):
        chunk = gmail_ids[start:start + 100]
        rows = (db.table("interactions").select("source_message_id")
                .in_("source_message_id", chunk).execute().data)
        found.update(r["source_message_id"] for r in rows)
    return found


def insert_interactions(db, rows):
    for start in range(0, len(rows), 500):
        db.table("interactions").insert(rows[start:start + 500]).execute()


def save_briefing(db, day, subject, text, emailed, reconnect=(), matches=()):
    """One row per day; running again the same day replaces it.

    reconnect: the going-cold list (names, companies, check-in lines) for the app.
    matches: the TOP MATCHES listings (so they aren't announced again).
    """
    db.table("briefings").upsert(
        {"date": day, "subject": subject, "text": text, "emailed": emailed,
         "reconnect": list(reconnect), "matches": list(matches)},
        on_conflict="date",
    ).execute()


# One briefing per day, however many times the workflow is started (two crons, the
# cron-job.org backup, a delayed run, a manual click). A run claims the day before doing
# anything; a second run finds the claim and stops. See main.py's morning_run.
CLAIM_STALE_MINUTES = 20      # a run that claimed but never sent (crashed, timed out)


def claim_briefing(db, day, run, now=None):
    """Claim today's briefing for this run. Returns "claimed" (go ahead), "sent" (already
    sent today), "busy" (another run is on it right now) or "no table" (schema.sql's
    briefing_sends table is missing: go ahead, but nothing stops a second send)."""
    now = now or datetime.now(timezone.utc)
    try:
        db.table("briefing_sends").insert({"date": day, "run": run}).execute()
        return "claimed"
    except Exception as exc:                      # noqa: BLE001 - sorted out below
        code = getattr(exc, "code", None)
        if code in ("PGRST205", "42P01"):         # the table doesn't exist yet
            return "no table"
        if code != "23505":                       # anything but "already claimed"
            raise
    row = db.table("briefing_sends").select("*").eq("date", day).execute().data[0]
    if row.get("sent_at"):
        return "sent"
    started = datetime.fromisoformat(row["started_at"].replace("Z", "+00:00"))
    if now - started < timedelta(minutes=CLAIM_STALE_MINUTES):
        return "busy"
    # The run that claimed it died without sending: take over. The match on started_at
    # means only one of two runs taking over at the same moment wins.
    taken = (db.table("briefing_sends").update({"started_at": now.isoformat(), "run": run})
             .eq("date", day).eq("started_at", row["started_at"]).is_("sent_at", "null")
             .execute().data)
    return "claimed" if taken else "busy"


def mark_briefing_sent(db, day):
    """The briefing went out: no other run may send one today."""
    db.table("briefing_sends").update({"sent_at": datetime.now(timezone.utc).isoformat()}) \
        .eq("date", day).execute()


def release_briefing(db, day):
    """This run failed before sending: let a later run (the next cron or the backup) try."""
    db.table("briefing_sends").delete().eq("date", day).is_("sent_at", "null").execute()


def announced_listing_ids(db, since, before):
    """Listings already in a briefing between these dates (not counting `before`, today,
    so re-running today's briefing can show them again)."""
    rows = (db.table("briefings").select("date, matches").gte("date", since).lt("date", before)
            .execute().data)
    return {m["id"] for r in rows for m in (r.get("matches") or []) if m.get("id")}


# ---------------------------------------------------------------------------
# Topics (Brain graph)
# ---------------------------------------------------------------------------

def load_topics(db):
    return _all_rows(lambda: db.table("topics").select("id, name, name_key").order("id"))


def load_person_topics(db):
    return _all_rows(lambda: db.table("person_topics").select("person_id, topic_id").order("person_id"))


def insert_topics(db, rows):
    """Insert new topics; returns the saved rows (with ids)."""
    return db.table("topics").insert(rows).execute().data if rows else []


def replace_person_topics(db, person_ids, rows):
    """Set these people's topics to exactly `rows` ({"person_id", "topic_id"})."""
    for start in range(0, len(person_ids), 100):
        db.table("person_topics").delete().in_("person_id", person_ids[start:start + 100]).execute()
    for start in range(0, len(rows), 500):
        db.table("person_topics").insert(rows[start:start + 500]).execute()


def load_topic_sources(db):
    """{person_id: fingerprint of what their topics were based on}."""
    rows = _all_rows(lambda: db.table("topic_sources").select("person_id, fingerprint").order("person_id"))
    return {r["person_id"]: r["fingerprint"] for r in rows}


def save_topic_sources(db, marks):
    """marks: {person_id: fingerprint}."""
    now = datetime.now(timezone.utc).isoformat()
    rows = [{"person_id": pid, "fingerprint": mark, "extracted_at": now} for pid, mark in marks.items()]
    for start in range(0, len(rows), 500):
        db.table("topic_sources").upsert(rows[start:start + 500], on_conflict="person_id").execute()


# ---------------------------------------------------------------------------
# Privacy cleanup
# ---------------------------------------------------------------------------

def clear_old_raw_text(db, days):
    """Erase the full email text of messages older than `days` days (summaries,
    tasks and everything else stay). Returns how many messages were cleared."""
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    response = (db.table("messages").update({"raw_text": None}, count="exact", returning="minimal")
                .lt("received_at", cutoff).not_.is_("raw_text", "null").execute())
    return response.count or 0


# ---------------------------------------------------------------------------
# Internship finder: your profile
# ---------------------------------------------------------------------------

def load_profile(db, email):
    """Your saved profile, or None."""
    rows = db.table("profiles").select("*").eq("email", email.lower()).limit(1).execute().data
    return rows[0] if rows else None


def save_profile(db, row):
    """Insert or replace your profile (row from student_profile.stamp)."""
    db.table("profiles").upsert(row, on_conflict="email").execute()


# ---------------------------------------------------------------------------
# Internship finder: listings
# ---------------------------------------------------------------------------

LISTING_KEY_COLUMNS = "id, dedupe_key, first_seen, last_seen, closed_at, feeds"


def load_job_boards(db):
    return _all_rows(lambda: db.table("job_boards").select("*").order("company_key"))


def save_job_boards(db, rows):
    db.table("job_boards").upsert(rows, on_conflict="company_key").execute()


def load_listing_keys(db):
    """Just enough of every listing (open or closed) to merge today's into."""
    return _all_rows(lambda: db.table("listings").select(LISTING_KEY_COLUMNS).order("id"))


def load_listings(db, include_closed=False):
    def query():
        q = db.table("listings").select("*")
        return (q if include_closed else q.is_("closed_at", "null")).order("id")
    return _all_rows(query)


def upsert_listings(db, rows, batch=200):
    """Insert new listings and refresh existing ones (matched on dedupe_key)."""
    for i in range(0, len(rows), batch):
        db.table("listings").upsert(rows[i:i + batch], on_conflict="dedupe_key").execute()


def close_listings(db, ids, day, batch=200):
    ids = list(ids)
    for i in range(0, len(ids), batch):
        db.table("listings").update({"closed_at": day}).in_("id", ids[i:i + batch]).execute()


def load_listing_scores(db):
    return _all_rows(lambda: db.table("listing_scores").select("*").order("listing_id"))


def save_listing_scores(db, rows, batch=200):
    for i in range(0, len(rows), batch):
        db.table("listing_scores").upsert(rows[i:i + batch], on_conflict="listing_id").execute()


def load_listing_actions(db):
    return _all_rows(lambda: db.table("listing_actions").select("*").order("listing_id"))


def set_listing_action(db, listing_id, status, application_id=None):
    db.table("listing_actions").upsert({"listing_id": listing_id, "status": status,
                                        "application_id": application_id,
                                        "updated_at": datetime.now(timezone.utc).isoformat()},
                                       on_conflict="listing_id").execute()


def clear_listing_action(db, listing_id):
    db.table("listing_actions").delete().eq("listing_id", listing_id).execute()
