"""Entry point: fetch -> skip already-seen emails -> triage -> save -> people -> briefing.

    python main.py               # the real thing: saves to Supabase and emails you
    python main.py --dry-run     # same, but prints the briefing instead of emailing it
    python main.py --days 7      # look back 7 days instead of the configured window
    python main.py --verbose     # also print Claude's triage JSON

Task and people commands (database only, no email or Claude): see commands.py.
"""

import argparse
import json
from datetime import datetime
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

import commands
from briefing import build_briefing
from config import SOURCES, TIMEZONE
from db import (
    existing_gmail_ids, get_db, load_open_tasks, mark_nudged, recent_messages,
    save_briefing, save_messages, save_tasks,
)
from network import record_message_interactions, refresh_companies
from gmail_source import fetch_all, get_gmail_service, send_to_self
from people import reconnect_list, record_contacts
from triage import triage


def parse_args():
    parser = argparse.ArgumentParser(description="Second brain morning briefing")
    run = parser.add_argument_group("daily run")
    run.add_argument("--dry-run", action="store_true",
                     help="print the briefing instead of emailing it (still saves to the database)")
    run.add_argument("--days", type=int,
                     help="override how many days back to search (e.g. 7 to backfill)")
    run.add_argument("--verbose", action="store_true", help="print Claude's triage JSON")

    cmds = parser.add_argument_group("tasks and people (run one, then exit)")
    cmds.add_argument("--list", action="store_true", help="show open tasks with their IDs")
    cmds.add_argument("--done", metavar="NAME_OR_ID",
                      help="mark open tasks matching a title (or an ID) done")
    cmds.add_argument("--people", action="store_true", help="show everyone you're tracking")
    cmds.add_argument("--importance", nargs=2, metavar=("NAME_OR_ID", "LEVEL"),
                      help="set a person's importance: 1 (default), 2 (keep warm), 3 (key contact)")
    cmds.add_argument("--contacted", metavar="NAME_OR_ID",
                      help="log that you were in touch with someone today")
    cmds.add_argument("--backfill-people", action="store_true",
                      help="build the people table from messages already saved")
    cmds.add_argument("--backfill-network", action="store_true",
                      help="build people, companies and interactions from saved data (safe to re-run)")
    return parser.parse_args()


def run_command(args, db, today):
    """Run a task/people command if one was given. Returns True if it did."""
    if args.list:
        commands.list_tasks(db, today)
    elif args.done:
        commands.done_tasks(db, args.done, today)
    elif args.people:
        commands.list_people(db, today)
    elif args.importance:
        name, level = args.importance
        commands.set_importance(db, name, int(level) if level.isdigit() else 0, today)
    elif args.contacted:
        commands.log_contact(db, args.contacted, today)
    elif args.backfill_people:
        commands.backfill_people(db)
    elif args.backfill_network:
        commands.backfill_network_cmd(db)
    else:
        return False
    return True


def main():
    args = parse_args()
    load_dotenv()  # reads .env into environment variables (does nothing on GitHub Actions)
    db = get_db()
    today = datetime.now(ZoneInfo(TIMEZONE)).date()

    if run_command(args, db, today):
        return

    service = get_gmail_service()

    # 1. Fetch, and drop emails we've already processed.
    emails, counts = fetch_all(service, SOURCES, days=args.days)
    seen = existing_gmail_ids(db, [e["gmail_id"] for e in emails])
    new_emails = [e for e in emails if e["gmail_id"] not in seen]

    print("\nPer-source counts:")
    for name, total in counts.items():
        new = sum(e["source"] == name for e in new_emails)
        print(f"  {name:<10} fetched {total:>3}   already seen {total - new:>3}   new {new:>3}")

    # 2. Triage the new ones, save them, update people, then tasks (linked to people).
    failed = 0
    if new_emails:
        known = [t for t in load_open_tasks(db) if t.get("action") in ("event", "todo")]
        results, failed = triage(new_emails, known)
        if args.verbose:
            print(json.dumps(results, indent=2))
        triaged_ids = {r["gmail_id"] for r in results}
        triaged_emails = [e for e in new_emails if e["gmail_id"] in triaged_ids]

        saved_rows = save_messages(db, triaged_emails, results)
        person_by_gmail = record_contacts(db, saved_rows)
        refresh_companies(db)                                     # new companies + industries
        record_message_interactions(db, saved_rows, person_by_gmail)
        created, updated = save_tasks(db, triaged_emails, results, person_by_gmail)
        print(f"\nSaved {len(saved_rows)} message(s) from {len(set(person_by_gmail.values()))} "
              f"person(s); created {created} task(s), updated {updated}.")
    else:
        print("\nNothing new to triage.")

    # 3. Build the briefing from everything still open in the database.
    reconnect = reconnect_list(db, today)
    subject, body = build_briefing(load_open_tasks(db), recent_messages(db), today,
                                   failed=failed, reconnect=reconnect)

    if args.dry_run:
        print("\n" + "=" * 60 + f"\nSubject: {subject}\n" + "=" * 60 + "\n" + body)
        save_briefing(db, today.isoformat(), subject, body, emailed=False, reconnect=reconnect)
    else:
        send_to_self(service, subject, body)
        save_briefing(db, today.isoformat(), subject, body, emailed=True, reconnect=reconnect)
        # Only after a real send: don't show these people again for a week.
        mark_nudged(db, [p["id"] for p in reconnect], today.isoformat())
        print(f"\nBriefing emailed: {subject}")


if __name__ == "__main__":
    main()
