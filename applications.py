"""Job applications: turn application emails into one row per application, and keep
each row's status up to date.

Rules (from the spec):
- One application per company + role. Roles match loosely: "Data Analyst Intern,
  Summer 2027" and "Data Analyst Internship" are the same application.
- Status only moves forward (applied -> assessment -> interview -> offer), except
  rejected and withdrawn, which can happen at any point.
- No news for GHOSTED_AFTER_DAYS days -> "ghosted". A new email revives it.
- "interested": saved from the internship finder, not applied yet. It comes before
  "applied", so the first application email for that company + role moves it on.

No Claude and no Streamlit here: triage already read the emails.
"""

import re
from datetime import timedelta
from difflib import SequenceMatcher

from config import GHOSTED_AFTER_DAYS, WAITING_DAYS
from network import _local_date, ensure_company

STATUSES = ["interested", "applied", "assessment", "interview", "offer", "rejected", "withdrawn", "ghosted"]
SAVED = ["interested"]                                 # saved from the finder, not applied yet
ACTIVE = ["applied", "assessment", "interview", "offer"]
CLOSED = ["rejected", "withdrawn", "ghosted"]
STAGE = {s: i for i, s in enumerate(ACTIVE)}          # how far along the forward path
UNKNOWN_ROLE = "(role not given)"

# Words that don't tell two roles at the same company apart.
_FILLER = {"intern", "internship", "interns", "co", "op", "coop", "summer", "fall", "spring",
           "winter", "the", "a", "an", "position", "role", "program", "new", "grad", "graduate",
           "full", "time", "part", "and", "of", "for", "in", "remote", "hybrid", "onsite"}


def role_key(role):
    """'Data Analyst Intern, Summer 2027 (Boston)' -> 'analyst boston data' (sorted words)."""
    words = re.sub(r"[^a-z0-9]+", " ", (role or "").lower()).split()
    return " ".join(sorted(w for w in words if w not in _FILLER and not re.fullmatch(r"20\d\d", w)))


def same_role(a, b):
    """Loose match between two job titles."""
    if a == UNKNOWN_ROLE or b == UNKNOWN_ROLE:
        return True
    ka, kb = role_key(a), role_key(b)
    if not ka or not kb:
        return ka == kb
    if ka == kb or SequenceMatcher(None, ka, kb).ratio() >= 0.85:
        return True
    wa, wb = set(ka.split()), set(kb.split())
    small, big = sorted((wa, wb), key=len)
    return len(small) >= 2 and small <= big   # "data analyst" vs "data analyst marketing"


def find_application(apps, company_id, role, gmail_id=None):
    """The existing application this email is about, or None."""
    if gmail_id:
        # Already recorded (re-running a backfill): always the same application.
        for a in apps:
            if gmail_id in (a.get("source_message_ids") or []):
                return a
    here = [a for a in apps if a["company_id"] == company_id]
    if not role:
        # The email doesn't name the role: the most recently updated open one there.
        here = [a for a in here if a["status"] not in ("rejected", "withdrawn")]
        return max(here, key=lambda a: a.get("last_update_date") or "", default=None)
    matches = [a for a in here if same_role(a["role"], role)]
    # Prefer a real role over "(role not given)", then the most recently updated.
    return max(matches, key=lambda a: (a["role"] != UNKNOWN_ROLE, a.get("last_update_date") or ""),
               default=None)


def next_status(old, new):
    """Status only moves forward, except rejected/withdrawn (any time) and ghosted (revived)."""
    if new in ("rejected", "withdrawn") or old == "ghosted":
        return new
    if old in ("rejected", "withdrawn"):
        return old
    return new if STAGE.get(new, -1) > STAGE.get(old, -1) else old


def furthest(old, new):
    return new if STAGE.get(new, -1) > STAGE.get(old, -1) else old


def _load(db):
    return db.table("applications").select("*").execute().data


def _company_names(db):
    return {c["id"]: c["name"] for c in db.table("companies").select("id, name").execute().data}


def record_applications(db, messages):
    """Create or update applications from triaged emails.

    messages: saved message rows (gmail_id, received_at, is_application_update and the
    application fields). Returns (app_by_gmail, company_by_gmail, changes) where changes
    is a list like {"company": "Fidelity", "role": "...", "from": "applied", "to": "interview"}
    ("from" is None for a new application).
    """
    apps = _load(db)
    names = _company_names(db)
    app_by_gmail, company_by_gmail, changes = {}, {}, {}

    updates = [m for m in messages if m.get("is_application_update") and m.get("application_company")]
    for m in sorted(updates, key=lambda m: m["received_at"]):
        company_id = ensure_company(db, m["application_company"])
        if not company_id:
            continue
        names.setdefault(company_id, m["application_company"])
        day = _local_date(m["received_at"])
        role = (m.get("application_role") or "").strip()
        status = m["application_status"]
        app = find_application(apps, company_id, role, m["gmail_id"])

        if app is None:
            app = {
                "company_id": company_id, "role": role or UNKNOWN_ROLE, "status": status,
                "furthest_status": furthest("applied", status),
                "applied_date": day, "last_update_date": day,
                "next_step": m.get("next_step"), "next_step_due": m.get("next_step_due"),
                "portal_link": m.get("portal_link"), "source_message_ids": [m["gmail_id"]],
            }
            app = db.table("applications").insert(app).execute().data[0]
            apps.append(app)
            changes[app["id"]] = {"company": names[company_id], "role": app["role"],
                                  "from": None, "to": status}
        elif m["gmail_id"] not in (app.get("source_message_ids") or []):
            before = app["status"]
            newer = day >= (app.get("last_update_date") or "")
            change = {
                "status": next_status(before, status) if newer else app["status"],
                "furthest_status": furthest(app.get("furthest_status") or "applied", status),
                "last_update_date": max(day, app.get("last_update_date") or day),
                "source_message_ids": (app.get("source_message_ids") or []) + [m["gmail_id"]],
            }
            if role and app["role"] == UNKNOWN_ROLE:
                change["role"] = role
            if before == "interested" and change["status"] != "interested":
                change["applied_date"] = app.get("applied_date") or day   # saved, now applied
            if newer and (m.get("next_step") or m.get("next_step_due") or change["status"] != before):
                # The newest email says what's next (or that nothing is, after a status change).
                change["next_step"] = m.get("next_step")
                change["next_step_due"] = m.get("next_step_due")
            if m.get("portal_link") and not app.get("portal_link"):
                change["portal_link"] = m["portal_link"]
            db.table("applications").update(change).eq("id", app["id"]).execute()
            app.update(change)
            if change["status"] != before:
                # Several emails in one run: report where it started and where it ended.
                start = changes[app["id"]]["from"] if app["id"] in changes else before
                changes[app["id"]] = {"company": names[company_id], "role": app["role"],
                                      "from": start, "to": change["status"]}
        app_by_gmail[m["gmail_id"]] = app["id"]
        company_by_gmail[m["gmail_id"]] = company_id
    return app_by_gmail, company_by_gmail, list(changes.values())


def mark_ghosted(db, today):
    """Applications with no news for GHOSTED_AFTER_DAYS -> "ghosted". Returns the changes."""
    cutoff = (today - timedelta(days=GHOSTED_AFTER_DAYS)).isoformat()
    names = _company_names(db)
    changes = []
    for a in _load(db):
        # An upcoming interview date counts as news too.
        last = max(a.get("last_update_date") or a.get("applied_date") or "", a.get("next_step_due") or "")
        if a["status"] in ("applied", "assessment", "interview") and last and last < cutoff:
            db.table("applications").update({"status": "ghosted"}).eq("id", a["id"]).execute()
            changes.append({"company": names.get(a["company_id"], "?"), "role": a["role"],
                            "from": a["status"], "to": "ghosted"})
    return changes


# ---------------------------------------------------------------------------
# By hand (the Applications page)
# ---------------------------------------------------------------------------

def add_application(db, company, role, status, applied_date, today, location=None,
                    next_step=None, next_step_due=None, portal_link=None):
    """Add an application by hand. If it already exists (same company + role), update
    that one instead. Returns (application_id, created)."""
    company_id = ensure_company(db, company)
    app = find_application(_load(db), company_id, role.strip())
    fields = {"location": location or None, "next_step": next_step or None,
              "next_step_due": next_step_due.isoformat() if next_step_due else None,
              "portal_link": portal_link if (portal_link or "").startswith("https://") else None}
    if app:
        change = {k: v for k, v in fields.items() if v}
        change.update(status=status, furthest_status=furthest(app.get("furthest_status") or "applied", status),
                      last_update_date=today.isoformat())
        db.table("applications").update(change).eq("id", app["id"]).execute()
        return app["id"], False
    row = {"company_id": company_id, "role": role.strip(), "status": status,
           "furthest_status": furthest("applied", status),
           "applied_date": applied_date.isoformat(), "last_update_date": today.isoformat(), **fields}
    return db.table("applications").insert(row).execute().data[0]["id"], True


def set_status(db, application, status, today):
    """Change the status by hand (any direction: you know best)."""
    change = {"status": status, "last_update_date": today.isoformat(),
              "furthest_status": furthest(application.get("furthest_status") or "applied", status)}
    if status in ACTIVE and not application.get("applied_date"):
        change["applied_date"] = today.isoformat()        # an "interested" one, now applied
    db.table("applications").update(change).eq("id", application["id"]).execute()


def save_listing(db, listing, today):
    """The finder's Save: add the listing to Applications as "interested". If you already
    have that company + role, it's linked to the listing and keeps its status.
    Returns (application_id, created)."""
    company_id = ensure_company(db, listing["company"])
    app = find_application(_load(db), company_id, listing["title"])
    link = listing.get("url") if (listing.get("url") or "").startswith("https://") else None
    if app:
        change = {"listing_id": listing["id"]}
        if link and not app.get("portal_link"):
            change["portal_link"] = link
        db.table("applications").update(change).eq("id", app["id"]).execute()
        return app["id"], False
    row = {"company_id": company_id, "role": listing["title"], "status": "interested",
           "furthest_status": "interested", "applied_date": None, "last_update_date": today.isoformat(),
           "location": ", ".join((listing.get("locations") or [])[:3]) or None, "portal_link": link,
           "listing_id": listing["id"]}
    return db.table("applications").insert(row).execute().data[0]["id"], True


def add_note(db, application, text):
    db.table("notes").insert({"application_id": application["id"],
                              "company_id": application["company_id"], "text": text.strip()}).execute()


# ---------------------------------------------------------------------------
# Stats for the Applications page
# ---------------------------------------------------------------------------

def stats(apps, today):
    """{"active": n, "interviews": n, "counted": n, "waiting": n}."""
    active = [a for a in apps if a["status"] in ACTIVE]
    counted = [a for a in apps if a["status"] not in ("withdrawn", "interested")]
    interviews = [a for a in counted if a.get("furthest_status") in ("interview", "offer")]
    waiting_cutoff = (today - timedelta(days=WAITING_DAYS)).isoformat()
    waiting = [a for a in apps if a["status"] == "applied"
               and (a.get("last_update_date") or a.get("applied_date") or "9999") <= waiting_cutoff]
    return {"active": len(active), "interviews": len(interviews), "counted": len(counted),
            "waiting": len(waiting)}

