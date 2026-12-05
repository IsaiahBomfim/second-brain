"""Things you DO to your data, shared by the terminal commands and the web app,
so ✅ Done in the app and --done in the terminal behave exactly the same."""

import db as dbmod
from network import log_interaction


def complete_tasks(db, tasks, today):
    """Mark tasks done. Finishing a reply or a connection request also counts as
    contact with that person: last_contact_date moves to today and an interaction
    is logged. Returns how many people got a contact logged."""
    dbmod.mark_done(db, [t["id"] for t in tasks])
    replied = {t["person_id"] for t in tasks if t.get("person_id") and t.get("action") == "reply"}
    connected = {t["person_id"] for t in tasks
                 if t.get("person_id") and t.get("action") == "accept_connection"}
    day = today.isoformat()
    dbmod.set_last_contact(db, replied | connected, day)
    log_interaction(db, replied, "reply_sent", "Replied", day)
    log_interaction(db, connected - replied, "connection", "Accepted connection request", day)
    return len(replied | connected)


def snooze_task(db, task_id, until):
    """Hide a task until `until` (a date). Pass None to wake it up now."""
    db.table("tasks").update(
        {"snoozed_until": until.isoformat() if until else None}
    ).eq("id", task_id).execute()


def log_contact(db, person_id, today, kind="other", summary="Logged contact"):
    """Record that you were in touch with someone today."""
    dbmod.set_last_contact(db, [person_id], today.isoformat())
    log_interaction(db, [person_id], kind, summary, today.isoformat())
