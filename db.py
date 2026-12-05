"""Everything that talks to Supabase (our Postgres database / long-term memory)."""

import os
import re
from datetime import datetime, timedelta, timezone

from supabase import create_client

PRIORITY_RANK = {"ignore": 0, "low": 1, "medium": 2, "high": 3}
MAX_PREP_NOTES = 4
# Task columns we write. Anything else on a task row (id, status...) is left alone.
TASK_FIELDS = ("title", "description", "action", "merge_key", "source", "gmail_id", "due",
               "event_time", "prep_notes", "priority", "reply_opener", "message_count")


def get_db():
    """Connect to Supabase using the SUPABASE_URL and SUPABASE_KEY environment variables."""
    url, key = os.environ.get("SUPABASE_URL"), os.environ.get("SUPABASE_KEY")
    if not url or not key:
        raise SystemExit("Missing SUPABASE_URL or SUPABASE_KEY. Add them to .env.")
    return create_client(url, key)


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------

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


def save_triaged(db, emails, results):
    """Store each email with its triage result, then create or update tasks.

    Returns (messages_saved, tasks_created, tasks_updated).
    """
    email_by_id = {e["gmail_id"]: e for e in emails}

    message_rows = []
    for r in results:
        e = email_by_id[r["gmail_id"]]
        message_rows.append({
            "gmail_id": e["gmail_id"],
            "source": e["source"],
            "sender": r["sender_name"],
            "sender_email": r["sender_email"],
            "company": r["company"],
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
        })
    # Messages first: each task points at its message, so the message must exist.
    # ignore_duplicates + the UNIQUE gmail_id column make saving twice harmless.
    if message_rows:
        db.table("messages").upsert(message_rows, on_conflict="gmail_id", ignore_duplicates=True).execute()

    # Tasks: match each new one against open tasks (and against each other) by merge_key.
    open_by_key = {t["merge_key"]: t for t in load_open_tasks(db) if t.get("merge_key")}
    created, updated_ids = {}, set()
    # Oldest email first, so "newest info wins" really means the newest email.
    for r in sorted(results, key=lambda r: email_by_id[r["gmail_id"]]["received_at"]):
        task = _task_from_result(r, email_by_id[r["gmail_id"]])
        if task is None:
            continue
        key = task["merge_key"]
        if key in created:
            _merge_into(created[key], task)
        elif key in open_by_key:
            _merge_into(open_by_key[key], task)
            updated_ids.add(open_by_key[key]["id"])
        else:
            created[key] = task

    if created:
        db.table("tasks").insert(list(created.values())).execute()
    for task in open_by_key.values():
        if task["id"] in updated_ids:
            changes = {k: task.get(k) for k in TASK_FIELDS if k not in ("gmail_id", "source")}
            db.table("tasks").update(changes).eq("id", task["id"]).execute()

    return len(message_rows), len(created), len(updated_ids)


def mark_done(db, task_ids):
    """Set status = 'done' on the given task ids."""
    if task_ids:
        db.table("tasks").update({"status": "done"}).in_("id", list(task_ids)).execute()
