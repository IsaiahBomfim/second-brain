"""Entry point: fetch -> skip already-seen emails -> triage -> save -> email the briefing.

    python main.py               # the real thing: saves to Supabase and emails you
    python main.py --dry-run     # same, but prints the briefing instead of emailing it
    python main.py --days 7      # look back 7 days instead of the configured window
    python main.py --verbose     # also print Claude's triage JSON
    python main.py --list        # show open tasks with their IDs
    python main.py --done "Debayan"   # mark matching open tasks done (asks first)
    python main.py --done 12          # ...or pick one by its ID from --list
"""

import argparse
import json
import re
from datetime import date, datetime
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

from briefing import build_briefing, fmt_day, fmt_time
from config import SOURCES, TIMEZONE
from db import (
    existing_gmail_ids, get_db, load_open_tasks, mark_done, recent_messages, save_triaged,
)
from gmail_source import fetch_all, get_gmail_service, send_to_self
from triage import triage


def parse_args():
    parser = argparse.ArgumentParser(description="Second brain morning briefing")
    parser.add_argument("--dry-run", action="store_true",
                        help="print the briefing instead of emailing it (still saves to the database)")
    parser.add_argument("--days", type=int,
                        help="override how many days back to search (e.g. 7 to backfill)")
    parser.add_argument("--verbose", action="store_true", help="print Claude's triage JSON")
    parser.add_argument("--list", action="store_true", help="show open tasks with their IDs, then exit")
    parser.add_argument("--done", metavar="NAME_OR_ID",
                        help="mark open tasks matching a name/title (or an ID) done, then exit")
    return parser.parse_args()


def _sort_key(task):
    return (task.get("due") or "9999", task.get("event_time") or "99:99")


def _task_row(task, today):
    """One line per task: '#12  Mon 12/7 3:30pm  Adamian tour (school)'."""
    when = "no date"
    if task.get("due"):
        due = date.fromisoformat(task["due"])
        when = f"OVERDUE {(today - due).days}d" if due < today else fmt_day(due)
    if task.get("event_time"):
        when += f" {fmt_time(task['event_time'])}"
    return f"#{task['id']:<5} {when:<16} {task['title']} ({task['source']})"


def list_tasks(db, today):
    tasks = sorted(load_open_tasks(db), key=_sort_key)
    if not tasks:
        print("No open tasks.")
    for t in tasks:
        print(_task_row(t, today))


def done_tasks(db, query, today):
    """Find open tasks by ID ('12' or '#12') or by words in the title, confirm, then close them."""
    tasks = sorted(load_open_tasks(db), key=_sort_key)
    if re.fullmatch(r"#?\d+", query.strip()):
        matches = [t for t in tasks if t["id"] == int(query.strip().lstrip("#"))]
    else:
        matches = [t for t in tasks if query.strip().lower() in t["title"].lower()]

    if not matches:
        print(f'No open tasks match "{query}". Try --list to see them.')
        return
    print(f"Open tasks matching \"{query}\":")
    for t in matches:
        print("  " + _task_row(t, today))
    try:
        answer = input(f"Mark {len(matches)} task(s) done? [y/N] ")
    except EOFError:  # no keyboard attached (e.g. running in GitHub Actions)
        answer = ""
    if answer.strip().lower() in ("y", "yes"):
        mark_done(db, [t["id"] for t in matches])
        print("Done.")
    else:
        print("Nothing changed.")


def main():
    args = parse_args()
    load_dotenv()  # reads .env into environment variables (does nothing on GitHub Actions)
    db = get_db()
    today = datetime.now(ZoneInfo(TIMEZONE)).date()

    # Task commands only touch the database, then stop.
    if args.list:
        return list_tasks(db, today)
    if args.done:
        return done_tasks(db, args.done, today)

    service = get_gmail_service()

    # 1. Fetch, and drop emails we've already processed.
    emails, counts = fetch_all(service, SOURCES, days=args.days)
    seen = existing_gmail_ids(db, [e["gmail_id"] for e in emails])
    new_emails = [e for e in emails if e["gmail_id"] not in seen]

    print("\nPer-source counts:")
    for name, total in counts.items():
        new = sum(e["source"] == name for e in new_emails)
        print(f"  {name:<10} fetched {total:>3}   already seen {total - new:>3}   new {new:>3}")

    # 2. Triage the new ones and save them.
    failed = 0
    if new_emails:
        known = [t for t in load_open_tasks(db) if t.get("action") in ("event", "todo")]
        results, failed = triage(new_emails, known)
        if args.verbose:
            print(json.dumps(results, indent=2))
        triaged_ids = {r["gmail_id"] for r in results}
        saved, created, updated = save_triaged(
            db, [e for e in new_emails if e["gmail_id"] in triaged_ids], results)
        print(f"\nSaved {saved} message(s); created {created} task(s), updated {updated}.")
    else:
        print("\nNothing new to triage.")

    # 3. Build the briefing from everything still open in the database.
    subject, body = build_briefing(load_open_tasks(db), recent_messages(db), today, failed=failed)

    if args.dry_run:
        print("\n" + "=" * 60 + f"\nSubject: {subject}\n" + "=" * 60 + "\n" + body)
    else:
        send_to_self(service, subject, body)
        print(f"\nBriefing emailed: {subject}")


if __name__ == "__main__":
    main()
