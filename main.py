"""Entry point: fetch -> skip already-seen emails -> triage -> save -> people -> briefing.

    python main.py               # the real thing: saves to Supabase and emails you
                                 # (once per day: a second run the same day stops early)
    python main.py --dry-run     # same, but prints the briefing instead of emailing it
    python main.py --days 7      # look back 7 days instead of the configured window
    python main.py --verbose     # also print Claude's triage JSON
    python main.py --backfill-applications --days 120   # one-time: find past applications
    python main.py --topics      # tag everyone with topics now (after a LinkedIn import)
    python main.py --test-push   # send a test notification to your phone (ntfy)

The morning run: if any step fails, it sends a high-priority phone push naming the
step and exits with an error (so GitHub shows the run in red).

Task and people commands (database only, no email or Claude): see commands.py.
"""

import argparse
import json
import math
import os
import sys
import traceback
from datetime import datetime
from zoneinfo import ZoneInfo

import anthropic
from dotenv import load_dotenv

import commands
import listings
import matching
import notify
import topics
import triage as triage_mod
from applications import mark_ghosted, record_applications
from briefing import application_line, briefing_html, build_briefing
from config import (
    APPLICATIONS_QUERY, BACKFILL_MAX_EMAILS, EMAIL_BRIEFING, PRICE_INPUT_PER_M, PRICE_OUTPUT_PER_M,
    RAW_TEXT_KEEP_DAYS, SOURCES, TIMEZONE, TRIAGE_BATCH_SIZE,
)
from db import (
    APPLICATION_MESSAGE_FIELDS, application_checked_ids, claim_briefing, clear_old_raw_text,
    existing_gmail_ids, get_db, mark_briefing_sent, release_briefing,
    link_tasks_to_applications, load_companies, load_listing_scores, load_listings, load_open_tasks,
    load_profile, mark_nudged, recent_messages, save_briefing,
    save_messages, save_tasks, update_application_fields,
)
from network import record_message_interactions, refresh_companies
from gmail_source import fetch_all, fetch_source, get_gmail_service, send_to_self
from people import reconnect_list, record_contacts
from triage import triage


def parse_args():
    parser = argparse.ArgumentParser(description="Brewed morning briefing")
    run = parser.add_argument_group("daily run")
    run.add_argument("--dry-run", action="store_true",
                     help="print the briefing and phone push instead of sending them "
                          "(still saves to the database)")
    run.add_argument("--days", type=int,
                     help="override how many days back to search (e.g. 7 to backfill)")
    run.add_argument("--verbose", action="store_true", help="print Claude's triage JSON")
    run.add_argument("--test-push", action="store_true",
                     help="send a test notification to your phone (NTFY_TOPIC), then exit")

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
    cmds.add_argument("--backfill-applications", action="store_true",
                      help="one-time: find job applications in the last --days days "
                           "(default 120); shows the Claude cost and asks first")
    cmds.add_argument("--topics", action="store_true",
                      help="tag new and changed people with topics for the Brain graph "
                           "(no daily cap); shows the Claude cost and asks first")

    finder = parser.add_argument_group("internship finder (run one, then exit)")
    finder.add_argument("--refresh-listings", action="store_true",
                        help="read every internship source now (the morning run does this daily)")
    finder.add_argument("--match", action="store_true",
                        help="score the best-matching listings with Claude; shows the cost and asks first")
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
    elif args.backfill_applications:
        backfill_applications(db, today, args.days or 120)
    elif args.topics:
        tag_topics(db)
    elif args.refresh_listings:
        refresh_listings(db, today)
    elif args.match:
        match_listings(db, today)
    else:
        return False
    return True


COMMAND_FLAGS = ("list", "done", "people", "importance", "contacted", "backfill_people",
                 "backfill_network", "backfill_applications", "topics", "refresh_listings", "match")


def main():
    args = parse_args()
    load_dotenv()  # reads .env into environment variables (does nothing on GitHub Actions)
    today = datetime.now(ZoneInfo(TIMEZONE)).date()

    if args.test_push:
        notify.send_test()
        return
    if any(getattr(args, flag) for flag in COMMAND_FLAGS):
        run_command(args, get_db(), today)
        return

    # The morning run. If any step fails: a high-priority phone push naming the
    # step, then exit with an error so GitHub shows the run in red.
    try:
        morning_run(args, today)
    except KeyboardInterrupt:
        raise
    except BaseException as exc:                   # noqa: BLE001 - report every failure
        if isinstance(exc, SystemExit) and exc.code in (None, 0):
            raise
        traceback.print_exc()
        print(f"\nFAILED at step: {_step}")
        if notify.send_failure(_step, exc):
            print("Failure alert sent to your phone.")
            _tell_github("alerted", "true")        # so the workflow doesn't alert twice
        sys.exit(1)


_step = "starting up"


def step(name):
    """Remember which step is running, for the failure alert."""
    global _step
    _step = name


def _tell_github(key, value):
    """Set a step output in GitHub Actions (does nothing elsewhere)."""
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a") as f:
            f.write(f"{key}={value}\n")


def _run_label():
    """Which run this is, saved with the day's claim: the GitHub run's link, or "local"."""
    server, repo, run = (os.environ.get(k) for k in ("GITHUB_SERVER_URL", "GITHUB_REPOSITORY", "GITHUB_RUN_ID"))
    event = os.environ.get("GITHUB_EVENT_NAME") or "local"
    return f"{event}: {server}/{repo}/actions/runs/{run}" if run else event


def morning_run(args, today):
    """The daily run, at most one real briefing per day. The workflow starts several
    times a day on purpose (two crons, the cron-job.org backup); the first run claims the
    day in Supabase and the others stop here, before Gmail or Claude. Dry runs don't
    claim anything (they don't send)."""
    step("Connecting to Supabase")
    db = get_db()
    day = today.isoformat()
    claim = None
    if not args.dry_run:
        step("Checking today's briefing")
        claim = claim_briefing(db, day, _run_label())
        if claim == "sent":
            print(f"Today's briefing ({day}) was already sent by an earlier run. Nothing to do.")
            return
        if claim == "busy":
            print(f"Another run is sending today's briefing ({day}) right now. Nothing to do.")
            return
        if claim == "no table":
            print("WARNING: the briefing_sends table is missing, so nothing stops a second "
                  "briefing today. Re-run schema.sql in Supabase.")
    delivered = {"done": False, "claim": claim}
    try:
        _morning_run(args, today, db, delivered)
    except BaseException:
        if claim == "claimed" and not delivered["done"]:
            try:
                release_briefing(db, day)          # a later run today can try again
                print("Released today's claim, so the next run can retry.")
            except Exception as exc:               # noqa: BLE001 - the claim expires anyway
                print(f"Couldn't release today's claim ({exc}); it expires in 20 minutes.")
        raise


def _morning_run(args, today, db, delivered):
    step("Gmail login")
    service = get_gmail_service()

    # 1. Fetch, and drop emails we've already processed.
    step("Fetching emails")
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
        step("Triage with Claude")
        known = [t for t in load_open_tasks(db) if t.get("action") in ("event", "todo")]
        results, failed = triage(new_emails, known)
        if args.verbose:
            print(json.dumps(results, indent=2))
        triaged_ids = {r["gmail_id"] for r in results}
        triaged_emails = [e for e in new_emails if e["gmail_id"] in triaged_ids]

        step("Saving messages")
        saved_rows = save_messages(db, triaged_emails, results)
        step("Updating people")
        person_by_gmail = record_contacts(db, saved_rows)
        step("Updating applications")
        app_by_gmail, company_by_gmail, app_changes = record_applications(db, saved_rows)
        step("Updating companies")
        refresh_companies(db)                                     # new companies + industries
        step("Saving interactions")
        record_message_interactions(db, saved_rows, person_by_gmail, company_by_gmail)
        step("Saving tasks")
        created, updated = save_tasks(db, triaged_emails, results, person_by_gmail)
        link_tasks_to_applications(db, app_by_gmail)
        print(f"\nSaved {len(saved_rows)} message(s) from {len(set(person_by_gmail.values()))} "
              f"person(s); created {created} task(s), updated {updated}; "
              f"{len(set(app_by_gmail.values()))} application(s) updated.")
    else:
        app_changes = []
        print("\nNothing new to triage.")

    # Applications with no news for a month count as ghosted.
    step("Checking for ghosted applications")
    app_changes += mark_ghosted(db, today)
    for c in app_changes:
        print(f"  Application: {application_line(c)}")

    # Topics for the Brain graph (only people whose notes/messages changed). Never
    # allowed to stop the briefing.
    try:
        stats = topics.refresh_topics(db)
        if stats["tagged"] or stats["failed"]:
            print(f"Topics: tagged {stats['tagged']} people ({stats['new_topics']} new topics)"
                  + (f", {stats['failed']} to retry tomorrow" if stats["failed"] else "") + ".")
    except Exception as exc:     # noqa: BLE001 - topics are a nice-to-have
        print(f"Topics skipped today: {type(exc).__name__}: {exc}")

    # Internship listings from job boards and community lists. Also never allowed to
    # stop the briefing: a source that's down just keeps yesterday's listings.
    step("Refreshing internship listings")
    try:
        refresh_listings(db, today)
    except Exception as exc:     # noqa: BLE001 - the finder is a nice-to-have
        print(f"Listings skipped today: {type(exc).__name__}: {exc}")
    step("Matching internships")
    top_matches = []
    try:
        profile = my_profile(db)
        if profile:
            matching.daily(db, profile, today, anthropic.Anthropic())
            top_matches = matching.briefing_matches(db, profile, today)
    except Exception as exc:     # noqa: BLE001
        print(f"Matching skipped today: {type(exc).__name__}: {exc}")

    # 3. Build the briefing from everything still open in the database.
    step("Building the briefing")
    reconnect = reconnect_list(db, today)
    open_tasks = load_open_tasks(db)
    subject, body = build_briefing(open_tasks, recent_messages(db), today,
                                   failed=failed, reconnect=reconnect, applications=app_changes,
                                   matches=top_matches)
    push = notify.build_push(open_tasks, today, reconnect=reconnect, applications=app_changes,
                             failed=failed, matches=len(top_matches))

    # 4. Deliver it: email (if EMAIL_BRIEFING is on) and a phone push.
    emailed = False
    if args.dry_run:
        print("\n" + "=" * 60 + f"\nSubject: {subject}\n" + "=" * 60 + "\n" + body)
    elif EMAIL_BRIEFING:
        step("Emailing the briefing")
        send_to_self(service, subject, body, briefing_html(subject, body))
        emailed = True
        print(f"\nBriefing emailed: {subject}")
    else:
        print("\nEmail briefing is off (EMAIL_BRIEFING in config.py); it's on the app's Today page.")
    if not args.dry_run:
        delivered["done"] = True                   # from here on, a failure never re-sends
        if delivered["claim"] == "claimed":
            step("Recording that today's briefing was sent")
            mark_briefing_sent(db, today.isoformat())
    step("Saving the briefing")
    save_briefing(db, today.isoformat(), subject, body, emailed=emailed, reconnect=reconnect,
                  matches=top_matches)

    step("Phone push")
    if push is None:
        print("Phone push: nothing due, happening today, changed or going cold, so none sent.")
    elif args.dry_run:
        print(f"Phone push (dry run, not sent): {push[0]} | {push[1]} | priority {push[2]}")
    elif notify.send_morning_push(push):
        print(f"Phone push sent: {push[1]}")
    else:
        print("Phone push skipped: NTFY_TOPIC isn't set.")

    if not args.dry_run:
        # Only after a real run: don't show these people again for a week.
        mark_nudged(db, [p["id"] for p in reconnect], today.isoformat())

    # 5. Privacy: erase full email text after RAW_TEXT_KEEP_DAYS (summaries stay).
    step("Privacy cleanup")
    cleared = clear_old_raw_text(db, RAW_TEXT_KEEP_DAYS)
    if cleared:
        print(f"Privacy cleanup: erased the full text of {cleared} message(s) older than "
              f"{RAW_TEXT_KEEP_DAYS} days (summaries kept).")

    # Claude couldn't read ANY of today's emails (bad key, outage...): the briefing went
    # out without them, but this still counts as a failed run.
    if new_emails and failed == len(new_emails):
        step("Triage with Claude")
        raise RuntimeError(f"Claude couldn't triage any of the {failed} new emails "
                           "(they'll be retried tomorrow)")


def estimate_cost(emails):
    """Rough Claude cost of triaging these emails: (input tokens, output tokens, dollars).
    About 4 characters per token; about 300 output tokens per email."""
    batches = math.ceil(len(emails) / TRIAGE_BATCH_SIZE)
    chars = sum(len(triage_mod._format_emails(emails[i:i + TRIAGE_BATCH_SIZE]))
                for i in range(0, len(emails), TRIAGE_BATCH_SIZE))
    input_tokens = batches * (len(triage_mod.SYSTEM_PROMPT) + 1500) // 4 + chars // 4
    output_tokens = 300 * len(emails)
    dollars = input_tokens / 1e6 * PRICE_INPUT_PER_M + output_tokens / 1e6 * PRICE_OUTPUT_PER_M
    return input_tokens, output_tokens, dollars


def my_profile(db):
    """Your internship-search profile (the one saved under MY_EMAIL), or None."""
    email = (os.environ.get("MY_EMAIL") or "").strip().lower()
    return load_profile(db, email) if email else None


def refresh_listings(db, today):
    """Read every internship source (job boards, community lists, Adzuna if on)."""
    return listings.refresh(db, today, my_profile(db))


def match_listings(db, today):
    """Score the best-matching listings with Claude, after showing the cost."""
    profile = my_profile(db)
    if not profile:
        print("No profile yet for MY_EMAIL. Fill it in under Settings in the app first.")
        return
    scores = {s["listing_id"]: s for s in load_listing_scores(db)}
    p = matching.plan(load_listings(db), scores, profile, today, load_companies(db),
                      matching.network_index(db, today))
    todo = p["to_score"]
    print(f"{len(p['candidates']):,} open listings pass your filter; the top {len(p['top'])} get scored.")
    if not todo:
        print("They're all scored already.")
        return
    tokens_in, tokens_out, dollars = p["estimate"]
    print(f"{len(todo)} to score: about {tokens_in:,} input + {tokens_out:,} output tokens, "
          f"{matching.cost_text(dollars)} (estimate).")
    if not commands._confirm("Score them?"):
        print("Cancelled. Nothing was sent to Claude.")
        return
    stats = matching.score(db, profile, today, matching.claude_scorer(anthropic.Anthropic()))
    print(f"Scored {stats['scored']}" + (f"; {stats['failed']} failed (run again to retry)" if stats["failed"] else "") + ".")


def tag_topics(db):
    """Tag everyone new or changed with topics, after showing the cost."""
    todo, empty = topics.pending(db)
    if not todo:
        topics.refresh_topics(db)                    # still records the people with nothing to go on
        print("Everyone's topics are up to date.")
        return
    input_tokens = topics.estimate_tokens(todo)
    output_tokens = 15 * len(todo)
    dollars = input_tokens / 1e6 * PRICE_INPUT_PER_M + output_tokens / 1e6 * PRICE_OUTPUT_PER_M
    print(f"{len(todo):,} people to tag ({len(empty):,} more have nothing to go on and are skipped). "
          f"About {input_tokens:,} input + {output_tokens:,} output tokens, "
          f"{f'about ${dollars:.2f}' if dollars >= 0.01 else 'under $0.01'} (estimate).")
    if not commands._confirm("Run it?"):
        print("Cancelled. Nothing was sent to Claude.")
        return
    stats = topics.refresh_topics(db, limit=None)
    print(f"Tagged {stats['tagged']:,} people with {stats['new_topics']} new topic(s)"
          + (f"; {stats['failed']:,} failed (run again to retry)" if stats["failed"] else "") + ".")


def backfill_applications(db, today, days):
    """One-time: read the last `days` days of recruiting emails and build the
    applications board. Emails already checked are skipped, so it's safe to re-run."""
    service = get_gmail_service()
    # The same recruiting query as the daily source, plus LinkedIn "your application
    # was sent" emails and School recruiting emails (the daily run reads those through
    # their own sources).
    query = (f"newer_than:{days}d -category:promotions "
             f"{APPLICATIONS_QUERY[:-1]} (from:linkedin.com subject:\"your application\")}}")
    source = {"name": "applications", "query": query, "max": BACKFILL_MAX_EMAILS}
    emails = fetch_source(service, source)
    print(f"Found {len(emails)} recruiting email(s) in the last {days} days"
          + (f" (capped at {BACKFILL_MAX_EMAILS})" if len(emails) >= BACKFILL_MAX_EMAILS else "") + ".")

    checked = application_checked_ids(db, [e["gmail_id"] for e in emails])
    emails = [e for e in emails if e["gmail_id"] not in checked]
    if checked:
        print(f"Skipping {len(checked)} already checked for applications.")
    if not emails:
        print("Nothing to do.")
        return

    input_tokens, output_tokens, dollars = estimate_cost(emails)
    print(f"Claude will read {len(emails)} email(s): about {input_tokens:,} input + "
          f"{output_tokens:,} output tokens, {f'about ${dollars:.2f}' if dollars >= 0.01 else 'under $0.01'} "
          f"(estimate; triage retries can add a little).")
    if not commands._confirm("Run it?"):
        print("Cancelled. Nothing was sent to Claude.")
        return

    known = [t for t in load_open_tasks(db) if t.get("action") in ("event", "todo")]
    results, failed = triage(emails, known)
    email_by_id = {e["gmail_id"]: e for e in emails}
    saved = existing_gmail_ids(db, list(email_by_id))
    new_results = [r for r in results if r["gmail_id"] not in saved]
    old_results = [r for r in results if r["gmail_id"] in saved]

    # New emails: save them like the daily run does. Old ones: just add the new fields.
    new_emails = [email_by_id[r["gmail_id"]] for r in new_results]
    saved_rows = save_messages(db, new_emails, new_results)
    person_by_gmail = record_contacts(db, saved_rows)
    update_application_fields(db, old_results)
    rows = saved_rows + [
        {"gmail_id": r["gmail_id"], "source": email_by_id[r["gmail_id"]]["source"],
         "received_at": email_by_id[r["gmail_id"]]["received_at"], "summary": r["summary"],
         **{f: r.get(f) for f in APPLICATION_MESSAGE_FIELDS}}
        for r in old_results
    ]

    app_by_gmail, company_by_gmail, changes = record_applications(db, rows)
    refresh_companies(db)
    record_message_interactions(db, rows, person_by_gmail, company_by_gmail)

    # Tasks only for new emails whose date is still ahead (no tasks for last month's interview).
    upcoming = [r for r in new_results
                if (r.get("event_date") or r.get("due_date") or r.get("reply_by") or "") >= today.isoformat()]
    created, updated = save_tasks(db, new_emails, upcoming, person_by_gmail)
    link_tasks_to_applications(db, app_by_gmail)
    ghosted = mark_ghosted(db, today)

    print(f"\n{sum(bool(r.get('is_application_update')) for r in results)} application email(s); "
          f"{len(set(app_by_gmail.values()))} application(s); {created} new task(s), {updated} updated.")
    for c in changes + ghosted:
        print(f"  {application_line(c)}")
    if failed:
        print(f"{failed} email(s) couldn't be triaged; run the command again to retry them.")


if __name__ == "__main__":
    main()
