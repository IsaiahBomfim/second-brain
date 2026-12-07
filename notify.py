"""Phone pushes with ntfy (https://ntfy.sh), sent to your private NTFY_TOPIC.

Two kinds:
- The morning push, titled "☕ Brewed · Mon 12/7": counts and names only, e.g.
  "3 due today (1 overdue) · Adamian tour Mon 3:30pm · Fidelity → Interview · 2 to reconnect".
  Never any email text. Sent only when something needs you.
- Failure alerts: which step of the morning run broke and a one-line reason.

ntfy topics are public to anyone who knows the name, which is why only names and
counts go out, and why the topic name lives in a secret.
"""

import json
import os
import re
import urllib.request
from datetime import date, timedelta

from briefing import application_line, fmt_day, fmt_time
from config import APP_EMOJI, APP_NAME, NTFY_SERVER

PRIORITY = {"default": 3, "high": 4}
MAX_EVENTS = 2           # events named in the push (today and tomorrow)
MAX_APP_CHANGES = 2      # application changes named in the push
_TOPIC_OK = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


def _topic():
    """NTFY_TOPIC, or None if it isn't set. Raises if it isn't a valid ntfy topic name."""
    topic = (os.environ.get("NTFY_TOPIC") or "").strip()
    if not topic:
        return None
    if not _TOPIC_OK.match(topic):
        raise ValueError("NTFY_TOPIC can only contain letters, numbers, - and _ (up to 64).")
    return topic


def _short(text, n=40):
    text = " ".join(str(text or "").split())
    return text if len(text) <= n else text[:n - 1] + "…"


def send(title, message, priority="default", tags=(), click=None):
    """Send one push. Returns False (and sends nothing) if NTFY_TOPIC isn't set."""
    topic = _topic()
    if not topic:
        return False
    body = {"topic": topic, "title": title, "message": message,
            "priority": PRIORITY[priority], "tags": list(tags)}
    if click and click.startswith("https://"):
        body["click"] = click         # tapping the notification opens this
    request = urllib.request.Request(NTFY_SERVER.rstrip("/"), data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(request, timeout=15) as response:
        response.read()
    return True


def app_url():
    """APP_URL (the Streamlit app), if set."""
    return (os.environ.get("APP_URL") or "").strip() or None


# ---------------------------------------------------------------------------
# The morning push
# ---------------------------------------------------------------------------

def _due(task):
    return date.fromisoformat(task["due"]) if task.get("due") else None


def build_push(tasks, today, reconnect=(), applications=(), failed=0, matches=0):
    """(title, message, priority) for the morning push, or None if nothing needs you.

    Sent only if something is due or overdue, an event is today, an application
    changed, someone is going cold, or there are strong new internship matches (just
    the count: names and counts only). Overdue high-priority tasks make it a
    high-priority push."""
    tasks = [t for t in tasks
             if not t.get("snoozed_until") or date.fromisoformat(t["snoozed_until"]) <= today]
    dated = [t for t in tasks if t.get("action") != "accept_connection" and _due(t)]
    due = [t for t in dated if _due(t) <= today]
    overdue = [t for t in due if _due(t) < today]
    events = sorted((t for t in dated if t.get("action") == "event" and today <= _due(t) <= today + timedelta(days=1)),
                    key=lambda t: (t["due"], t.get("event_time") or "99:99"))
    events_today = [t for t in events if _due(t) == today]

    if not (due or events_today or applications or reconnect or matches):
        return None

    parts = []
    if due:
        parts.append(f"{len(due)} due today" + (f" ({len(overdue)} overdue)" if overdue else ""))
    for t in events[:MAX_EVENTS]:
        when = "today" if _due(t) == today else fmt_day(_due(t)).split()[0]   # "today" / "Mon"
        parts.append(" ".join(x for x in (_short(t.get("title")), when, fmt_time(t.get("event_time"))) if x))
    changes = list(applications)
    for c in changes[:MAX_APP_CHANGES]:
        parts.append(_short(application_line(c), 60))
    if len(changes) > MAX_APP_CHANGES:
        parts.append(f"+{len(changes) - MAX_APP_CHANGES} more application updates")
    if reconnect:
        parts.append(f"{len(reconnect)} to reconnect")
    if matches:
        parts.append(f"{matches} new internship match{'es' if matches != 1 else ''}")
    if failed:
        parts.append(f"⚠ {failed} email{'s' if failed != 1 else ''} not triaged")

    urgent = any(t.get("priority") == "high" for t in overdue)
    title = f"{APP_EMOJI} {APP_NAME} · {today:%a} {today.month}/{today.day}" + (" · overdue" if urgent else "")
    return title, " · ".join(parts), "high" if urgent else "default"


def send_morning_push(push):
    """Send build_push()'s result. Returns True if it was sent."""
    title, message, priority = push
    return send(title, message, priority, tags=["brain"], click=app_url())


# ---------------------------------------------------------------------------
# Failure alerts
# ---------------------------------------------------------------------------

def reason(exc):
    """A one-line reason with no email addresses in it: 'APIError: invalid key'."""
    text = str(exc.code if isinstance(exc, SystemExit) else exc).strip().splitlines()
    line = _EMAIL.sub("<email>", text[0] if text else "")
    return _short(f"{type(exc).__name__}: {line}" if line else type(exc).__name__, 160)


def run_link():
    """This GitHub Actions run's page, so tapping the alert opens the log."""
    server, repo, run = (os.environ.get(k) for k in ("GITHUB_SERVER_URL", "GITHUB_REPOSITORY", "GITHUB_RUN_ID"))
    return f"{server}/{repo}/actions/runs/{run}" if server and repo and run else None


def send_failure(step, exc):
    """High-priority push naming the failed step. Never raises (the run is already failing)."""
    try:
        return send(f"⚠ {APP_NAME}: morning run failed at {step}", reason(exc), "high", tags=["warning"], click=run_link())
    except Exception as push_error:     # noqa: BLE001 - e.g. ntfy itself is down
        print(f"Couldn't send the failure alert either: {type(push_error).__name__}")
        return False


def send_test():
    """python main.py --test-push"""
    if not _topic():
        print("NTFY_TOPIC isn't set. Add it to .env (and as a GitHub Actions secret).")
        return
    send(f"{APP_EMOJI} {APP_NAME} test", "If you can read this, phone pushes work. Tap to open the app.",
         tags=["brain"], click=app_url())
    print("Test push sent. Check your phone." + ("" if app_url() else " (APP_URL isn't set, so tapping it does nothing yet.)"))
