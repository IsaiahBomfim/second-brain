"""Small terminal commands for managing tasks and people (they only touch the database).

    python main.py --list                     open tasks with IDs
    python main.py --done "Debayan"           mark matching tasks done (asks first)
    python main.py --people                   everyone you're tracking
    python main.py --importance "Debayan" 3   set someone's importance (1-3)
    python main.py --contacted "Debayan"      log that you talked today (coffee chat, call...)
    python main.py --backfill-people          build people from messages already saved
    python main.py --backfill-network         people + companies + interactions from saved data
"""

import re
from datetime import date

import db as dbmod
from briefing import fmt_day, fmt_time
from network import backfill_network, log_interaction
from people import all_contacts_backfill, days_since
from warmth import score_people


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _confirm(question):
    try:
        answer = input(f"{question} [y/N] ")
    except EOFError:  # no keyboard attached (e.g. running in GitHub Actions)
        answer = ""
    return answer.strip().lower() in ("y", "yes")


def _find(rows, query, text_field):
    """Match rows by ID ('12' or '#12') or by text contained in `text_field`."""
    query = query.strip()
    if re.fullmatch(r"#?\d+", query):
        return [r for r in rows if r["id"] == int(query.lstrip("#"))]
    return [r for r in rows if query.lower() in (r.get(text_field) or "").lower()]


# ---------------------------------------------------------------------------
# Tasks
# ---------------------------------------------------------------------------

def _task_sort_key(task):
    return (task.get("due") or "9999", task.get("event_time") or "99:99")


def _task_row(task, today):
    """'#12    Mon 12/7 3:30pm      Adamian tour (school)'"""
    when = "no date"
    if task.get("due"):
        due = date.fromisoformat(task["due"])
        when = f"OVERDUE {(today - due).days}d" if due < today else fmt_day(due)
    if task.get("event_time"):
        when += f" {fmt_time(task['event_time'])}"
    snoozed = ""
    if task.get("snoozed_until") and date.fromisoformat(task["snoozed_until"]) > today:
        snoozed = f"  [snoozed until {fmt_day(date.fromisoformat(task['snoozed_until']))}]"
    return f"#{task['id']:<5} {when:<16} {task['title']} ({task['source']}){snoozed}"


def list_tasks(db, today):
    tasks = sorted(dbmod.load_open_tasks(db), key=_task_sort_key)
    if not tasks:
        print("No open tasks.")
    for t in tasks:
        print(_task_row(t, today))


def done_tasks(db, query, today):
    """Find open tasks by ID or title words, confirm, then close them.

    Finishing a reply or a connection request also counts as contact with that
    person, so their last_contact_date moves to today.
    """
    matches = _find(sorted(dbmod.load_open_tasks(db), key=_task_sort_key), query, "title")
    if not matches:
        print(f'No open tasks match "{query}". Try --list to see them.')
        return
    print(f'Open tasks matching "{query}":')
    for t in matches:
        print("  " + _task_row(t, today))
    if not _confirm(f"Mark {len(matches)} task(s) done?"):
        print("Nothing changed.")
        return
    dbmod.mark_done(db, [t["id"] for t in matches])
    replied = {t["person_id"] for t in matches if t.get("person_id") and t.get("action") == "reply"}
    connected = {t["person_id"] for t in matches
                 if t.get("person_id") and t.get("action") == "accept_connection"}
    contacted = replied | connected
    dbmod.set_last_contact(db, contacted, today.isoformat())
    log_interaction(db, replied, "reply_sent", "Replied", today.isoformat())
    log_interaction(db, connected, "connection", "Accepted connection request", today.isoformat())
    print("Done." + (f" Logged today as last contact for {len(contacted)} person(s)." if contacted else ""))


# ---------------------------------------------------------------------------
# People
# ---------------------------------------------------------------------------

def _person_row(p, today):
    silent = days_since(p, today)
    last = f"{silent}d ago" if silent is not None else "never"
    company = f" ({p['company']})" if p.get("company") else ""
    warmth = f"{p['warmth']:>3} {p['warmth_band']:<7}" if "warmth" in p else ""
    return f"#{p['id']:<5} {'★' * (p.get('importance') or 1):<4} {warmth} {last:<10} {p['name']}{company}"


def list_people(db, today):
    people = dbmod.load_people(db)
    if not people:
        print("No people yet. Run --backfill-people, or wait for the next briefing.")
        return
    score_people(people, dbmod.load_interactions(db), today)
    people.sort(key=lambda p: (-(p.get("importance") or 1), -p["warmth"]))
    print("ID     IMP  WARMTH      LAST       NAME")
    for p in people:
        print(_person_row(p, today))


def _pick_person(db, query, today):
    """Find exactly one person by ID or name; print help and return None otherwise."""
    matches = _find(dbmod.load_people(db), query, "name")
    if len(matches) == 1:
        return matches[0]
    if not matches:
        print(f'No one matches "{query}". Try --people to see everyone.')
    else:
        print(f'"{query}" matches {len(matches)} people. Use an ID instead:')
        for p in matches:
            print("  " + _person_row(p, today))
    return None


def set_importance(db, query, level, today):
    if level not in (1, 2, 3):
        print("Importance must be 1, 2 or 3.")
        return
    person = _pick_person(db, query, today)
    if person and _confirm(f"Set {person['name']}'s importance to {level}?"):
        dbmod.update_person(db, person["id"], {"importance": level})
        print("Done.")


def log_contact(db, query, today):
    person = _pick_person(db, query, today)
    if person and _confirm(f"Log today as your last contact with {person['name']}?"):
        dbmod.set_last_contact(db, [person["id"]], today.isoformat())
        log_interaction(db, [person["id"]], "other", "Logged contact (terminal)", today.isoformat())
        print("Done.")


def backfill_people(db):
    people_count, linked = all_contacts_backfill(db)
    print(f"Matched messages to {people_count} people; linked {linked} task(s).")


def backfill_network_cmd(db):
    print("Building people, companies and interactions from saved data...")
    for label, count in backfill_network(db).items():
        print(f"  {label:<28} {count}")
