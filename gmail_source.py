"""Everything that talks to Gmail: logging in, searching, and reading emails."""

import base64
import html
import os
import re
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import formataddr, parseaddr

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

from config import APP_NAME, MAX_BODY_CHARS, MAX_MESSAGES_PER_SOURCE, SCOPES

TOKEN_URI = "https://oauth2.googleapis.com/token"


def get_gmail_service():
    """Build a Gmail client from the three GOOGLE_* environment variables.

    Using env vars (instead of token.json) means the exact same code works
    locally (values come from .env) and on GitHub Actions (values come from Secrets).
    """
    missing = [
        name
        for name in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_REFRESH_TOKEN")
        if not os.environ.get(name)
    ]
    if missing:
        raise SystemExit(f"Missing environment variables: {', '.join(missing)}. "
                         "Run auth_setup.py and fill in .env.")

    creds = Credentials(
        token=None,  # no access token yet; the library fetches one using the refresh token
        refresh_token=os.environ["GOOGLE_REFRESH_TOKEN"],
        client_id=os.environ["GOOGLE_CLIENT_ID"],
        client_secret=os.environ["GOOGLE_CLIENT_SECRET"],
        token_uri=TOKEN_URI,
        scopes=SCOPES,
    )
    # cache_discovery=False avoids a noisy warning about a missing file cache.
    return build("gmail", "v1", credentials=creds, cache_discovery=False)


def _decode(data):
    """Gmail sends bodies as URL-safe base64. Turn that into normal text."""
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", errors="replace")


def _html_to_text(raw_html):
    """Very small HTML-to-text converter: good enough for an AI to read."""
    text = re.sub(r"(?is)<(script|style).*?</\1>", " ", raw_html)  # drop CSS/JS
    text = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>", "\n", text)    # keep line breaks
    text = re.sub(r"<[^>]+>", " ", text)                             # strip all other tags
    return html.unescape(text)


def _extract_body(payload):
    """Find the readable text in an email.

    Emails are a tree of "parts" (plain text, HTML, attachments...). We walk the
    tree, prefer the plain-text version, and fall back to HTML if that's all there is.
    """
    plain, html_parts = [], []

    def walk(part):
        mime = part.get("mimeType", "")
        data = part.get("body", {}).get("data")
        if data and mime == "text/plain":
            plain.append(_decode(data))
        elif data and mime == "text/html":
            html_parts.append(_decode(data))
        for child in part.get("parts", []) or []:
            walk(child)

    walk(payload)
    text = "\n".join(plain) if plain else _html_to_text("\n".join(html_parts))
    text = re.sub(r"[ \t\r\f\v]+", " ", text)      # squash runs of spaces
    text = re.sub(r"\n\s*\n+", "\n\n", text)        # squash blank lines
    return text.strip()[:MAX_BODY_CHARS]


def _parse_message(msg, source_name):
    """Turn Gmail's raw API response into a simple dict we control."""
    headers = {h["name"].lower(): h["value"] for h in msg["payload"].get("headers", [])}
    sender_name, sender_email = parseaddr(headers.get("from", ""))
    # internalDate = when Gmail received it, in milliseconds since 1970 (UTC).
    received_at = datetime.fromtimestamp(int(msg["internalDate"]) / 1000, tz=timezone.utc)
    return {
        "gmail_id": msg["id"],
        "source": source_name,
        "sender_name": sender_name,
        "sender_email": sender_email,
        "subject": headers.get("subject", "(no subject)"),
        "received_at": received_at.isoformat(),
        "raw_text": _extract_body(msg["payload"]),
    }


def fetch_source(service, source):
    """Return every email matching one source's search query, newest first."""
    limit = source.get("max", MAX_MESSAGES_PER_SOURCE)   # the backfill raises this
    ids, page_token = [], None
    while len(ids) < limit:
        resp = service.users().messages().list(
            userId="me", q=source["query"], pageToken=page_token, maxResults=100
        ).execute()
        ids += [m["id"] for m in resp.get("messages", [])]
        page_token = resp.get("nextPageToken")
        if not page_token:
            break

    emails = []
    for msg_id in ids[:limit]:
        msg = service.users().messages().get(userId="me", id=msg_id, format="full").execute()
        emails.append(_parse_message(msg, source["name"]))
    return emails


def send_to_self(service, subject, body, html_body=None):
    """Email the briefing to MY_EMAIL, and ONLY to MY_EMAIL.

    The recipient is never a parameter: it always comes from the MY_EMAIL secret,
    and we refuse to send unless it matches the Gmail account we're logged in as.
    body is plain text; html_body (optional) is the styled version. Mail apps show
    the HTML and fall back to the plain text if they can't.
    """
    my_email = (os.environ.get("MY_EMAIL") or "").strip()
    if not my_email:
        raise SystemExit("Missing MY_EMAIL. Add it to .env.")
    account = service.users().getProfile(userId="me").execute()["emailAddress"]
    if account.lower() != my_email.lower():
        raise SystemExit(f"Refusing to send: MY_EMAIL doesn't match the logged-in Gmail account.")

    msg = EmailMessage()
    msg["To"] = my_email
    msg["From"] = formataddr((APP_NAME, my_email))   # shows as "Brewed" in your inbox
    msg["Subject"] = subject
    msg.set_content(body)
    if html_body:
        msg.add_alternative(html_body, subtype="html")
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    service.users().messages().send(userId="me", body={"raw": raw}).execute()


def with_days(query, days):
    """Swap the query's time window, e.g. newer_than:2d -> newer_than:7d."""
    return re.sub(r"\bnewer_than:\d+[dmy]\b", f"newer_than:{days}d", query)


def diagnose_empty_source(service, source):
    """Explain why a source returned nothing: wrong label name, or just a quiet day?"""
    query = source["query"]

    # 1. Does every label in the query actually exist? Gmail searches write label
    #    names in lowercase with spaces and slashes turned into dashes.
    labels = service.users().labels().list(userId="me").execute().get("labels", [])
    user_labels = [l["name"] for l in labels if l.get("type") == "user"]
    searchable = {re.sub(r"[ /]", "-", name.lower()): name for name in user_labels}
    for wanted in re.findall(r"\blabel:(\S+)", query):
        if wanted.lower() in searchable:
            print(f"    label '{wanted}' exists (Gmail name: '{searchable[wanted.lower()]}')")
        else:
            print(f"    label '{wanted}' NOT FOUND. Your labels: {', '.join(sorted(user_labels)) or '(none)'}")

    # 2. Without the date limit, does the query match anything at all?
    no_date = re.sub(r"\bnewer_than:\S+", "", query).strip()
    if no_date != query:
        resp = service.users().messages().list(userId="me", q=no_date, maxResults=1).execute()
        if resp.get("messages"):
            print(f"    '{no_date}' matches older mail, so the query works; nothing arrived in the time window.")
        else:
            print(f"    '{no_date}' matches no mail at all. Check that a Gmail filter applies this label.")


def fetch_all(service, sources, days=None):
    """Fetch every configured source. Returns (all emails, {source name: count}).

    days: optionally override every query's newer_than window (e.g. to backfill).
    """
    all_emails, counts, seen = [], {}, set()
    for source in sources:
        if days:
            source = {**source, "query": with_days(source["query"], days)}
        emails = [e for e in fetch_source(service, source) if e["gmail_id"] not in seen]
        seen.update(e["gmail_id"] for e in emails)   # an email in two sources counts once
        counts[source["name"]] = len(emails)
        print(f"[{source['name']}] {len(emails)} email(s) for query: {source['query']}")
        if not emails:
            diagnose_empty_source(service, source)
        all_emails += emails
    return all_emails, counts
