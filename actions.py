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
    # Finishing "Fidelity assessment" also finishes that application's next step.
    for app_id in {t["application_id"] for t in tasks if t.get("application_id")}:
        finish_next_step(db, app_id, today)
    return len(replied | connected)


def snooze_task(db, task_id, until):
    """Hide a task until `until` (a date). Pass None to wake it up now."""
    db.table("tasks").update(
        {"snoozed_until": until.isoformat() if until else None}
    ).eq("id", task_id).execute()


def log_contact(db, person_id, day, kind="other", summary="Logged contact"):
    """Record that you were in touch with someone on `day` (usually today).
    Logging an older contact never moves last_contact_date backwards."""
    row = db.table("people").select("last_contact_date").eq("id", person_id).execute().data
    current = row[0]["last_contact_date"] if row else None
    if not current or current < day.isoformat():
        dbmod.set_last_contact(db, [person_id], day.isoformat())
    log_interaction(db, [person_id], kind, summary, day.isoformat())


def set_importance(db, person_id, level):
    """1 = normal, 2 = important, 3 = key contact."""
    dbmod.update_person(db, person_id, {"importance": int(level)})


def add_note(db, person_id, company_id, text):
    dbmod.insert_note(db, person_id, company_id, text.strip())


def finish_next_step(db, application_id, today):
    """Clear an application's next step once you've done it (it leaves the calendar)."""
    db.table("applications").update(
        {"next_step": None, "next_step_due": None, "last_update_date": today.isoformat()}
    ).eq("id", application_id).execute()
