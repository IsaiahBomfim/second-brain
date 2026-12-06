"""Import your LinkedIn connections (the Connections.csv from LinkedIn's data export).

Two steps, so the app can show you what will happen before anything is saved:

1. plan_import(): match every row to someone you already have, or mark it new.
   Matching order: LinkedIn URL, then email, then name + company. (Someone you
   already have with the same name and NO company on file also counts as a match.)
2. apply_import(): save it. New people get importance 1 and
   how_we_met = "LinkedIn connection, <Connected On>"; people you already have only
   get the blanks filled in (nothing you entered is overwritten). Everyone gets a
   "connection" interaction on the day you connected.

Safe to re-import: matched rows are updated, not duplicated, and each connection
interaction has a fixed id (source_message_id), so it's only ever saved once.
No Claude here, and nothing is sent anywhere except your own database.
"""

import csv
import io
import re
from datetime import datetime

import db as dbmod
from network import _resolve_key, _target_keys, display_name
from people import clean_name, name_key

COLUMNS = ["First Name", "Last Name", "URL", "Email Address", "Company", "Position", "Connected On"]


def normalize_url(url):
    """'http://www.linkedin.com/in/Jane-Doe/?trk=x' -> 'https://www.linkedin.com/in/jane-doe'."""
    url = (url or "").strip()
    if not url:
        return None
    url = re.sub(r"[?#].*$", "", url).rstrip("/").lower()
    url = re.sub(r"^https?://(www\.)?", "https://www.", url)
    return url


def _connected_on(text):
    """'12 Oct 2024' -> date (None if missing or unreadable)."""
    for fmt in ("%d %b %Y", "%d %B %Y", "%Y-%m-%d", "%m/%d/%Y"):
        try:
            return datetime.strptime((text or "").strip(), fmt).date()
        except ValueError:
            continue
    return None


def parse_connections(data):
    """Rows from Connections.csv (bytes or text). LinkedIn puts a few "Notes:" lines
    above the header, so this finds the header first. Raises ValueError if the file
    isn't a LinkedIn connections export."""
    text = data.decode("utf-8-sig", errors="replace") if isinstance(data, bytes) else data
    lines = text.splitlines()
    start = next((k for k, line in enumerate(lines) if line.startswith("First Name,")), None)
    if start is None:
        raise ValueError("This doesn't look like LinkedIn's Connections.csv (no 'First Name' header).")
    reader = csv.DictReader(io.StringIO("\n".join(lines[start:])))
    missing = [c for c in ("First Name", "Last Name", "URL") if c not in (reader.fieldnames or [])]
    if missing:
        raise ValueError(f"Connections.csv is missing the column(s): {', '.join(missing)}.")
    rows, seen = [], set()
    for r in reader:
        name = clean_name(f"{r.get('First Name') or ''} {r.get('Last Name') or ''}")
        if not name:
            continue
        row = {
            "name": name,
            "url": normalize_url(r.get("URL")),
            "email": (r.get("Email Address") or "").strip().lower() or None,
            "company": (r.get("Company") or "").strip() or None,
            "position": (r.get("Position") or "").strip() or None,
            "connected_text": (r.get("Connected On") or "").strip() or None,
            "connected": _connected_on(r.get("Connected On")),
        }
        dedupe = row["url"] or row["email"] or (name_key(name), _resolve_key(row["company"] or ""))
        if dedupe in seen:       # the same connection twice in one file
            continue
        seen.add(dedupe)
        rows.append(row)
    return rows


def plan_import(rows, people, companies=()):
    """Match each row to an existing person. Returns a list of
    {"row": row, "person": existing person or None, "how": "url"|"email"|"name"|None}.
    companies: so someone saved as "Bain" but linked to "Bain & Company" still matches."""
    company_keys = {c["id"]: c.get("name_key") for c in companies}

    def person_company_keys(p):
        return {k for k in (_resolve_key(p.get("company") or ""), company_keys.get(p.get("company_id"))) if k}

    by_url, by_email, by_name = {}, {}, {}
    for p in people:
        if p.get("linkedin_url"):
            by_url.setdefault(normalize_url(p["linkedin_url"]), p)
        if p.get("email"):
            by_email.setdefault(p["email"].strip().lower(), p)
        by_name.setdefault(p.get("name_key") or name_key(p["name"]), []).append(p)

    plan, claimed = [], set()     # one existing person can't absorb two different connections
    for row in rows:
        person, how = None, None
        if row["url"] and by_url.get(row["url"]):
            person, how = by_url[row["url"]], "url"
        elif row["email"] and by_email.get(row["email"]):
            person, how = by_email[row["email"]], "email"
        else:
            same_name = [p for p in by_name.get(name_key(row["name"]), []) if p["id"] not in claimed]
            row_key = _resolve_key(row["company"] or "")
            same_company = [p for p in same_name if row_key and row_key in person_company_keys(p)]
            no_company = [p for p in same_name if not person_company_keys(p)]
            if same_company:
                person, how = same_company[0], "name"
            elif len(no_company) == 1 and not (row["url"] and no_company[0].get("linkedin_url")):
                person, how = no_company[0], "name"
        if person is not None:
            claimed.add(person["id"])
        plan.append({"row": row, "person": person, "how": how})
    return plan


def summarize(plan):
    """{"total", "new", "matched"} for the preview."""
    matched = sum(1 for p in plan if p["person"])
    return {"total": len(plan), "new": len(plan) - matched, "matched": matched}


def _how_we_met(row):
    return f"LinkedIn connection, {row['connected_text']}" if row["connected_text"] else "LinkedIn connection"


def _source_id(row):
    """A fixed id per connection, so its interaction is saved only once."""
    key = row["url"] or f"{name_key(row['name'])}|{_resolve_key(row['company'] or '')}"
    return f"linkedin-connection:{key}"


def apply_import(db, plan):
    """Save the plan. Returns {"added", "updated", "unchanged", "companies", "connections"}."""
    stats = {"added": 0, "updated": 0, "unchanged": 0, "companies": 0, "connections": 0}

    # Companies: one lookup for all of them, then create the missing ones (500 per request).
    # Their industries are filled in by the next morning run.
    company_ids = {c["name_key"]: c["id"] for c in dbmod.load_companies(db)}
    missing = {}
    for item in plan:
        key = _resolve_key(item["row"]["company"] or "")
        if key and key not in company_ids and key not in missing:
            missing[key] = {"name": display_name(item["row"]["company"]), "name_key": key,
                            "is_target": key in _target_keys()}
    rows = list(missing.values())
    for start in range(0, len(rows), 500):
        for c in db.table("companies").insert(rows[start:start + 500]).execute().data:
            company_ids[c["name_key"]] = c["id"]
    stats["companies"] = len(rows)

    def company_id(row):
        return company_ids.get(_resolve_key(row["company"] or ""))

    # New people, 500 per request.
    new = [item for item in plan if not item["person"]]
    for start in range(0, len(new), 500):
        chunk = new[start:start + 500]
        rows = [{
            "name": item["row"]["name"], "name_key": name_key(item["row"]["name"]),
            "email": item["row"]["email"], "linkedin_url": item["row"]["url"],
            "company": item["row"]["company"], "company_id": company_id(item["row"]),
            "role": item["row"]["position"], "importance": 1,
            "how_we_met": _how_we_met(item["row"]),
            "last_contact_date": item["row"]["connected"].isoformat() if item["row"]["connected"] else None,
        } for item in chunk]
        saved = db.table("people").insert(rows).execute().data
        for item, person in zip(chunk, saved):
            item["person"] = person
        stats["added"] += len(saved)

    # People you already had: fill in blanks only. (An email someone else already has
    # is left out: emails are unique.)
    emails_taken = {(item["person"].get("email") or "").lower() for item in plan if item["person"]}
    for item in plan:
        if item["how"] is None:
            continue
        row, p = item["row"], item["person"]
        change = {}
        if row["url"] and not p.get("linkedin_url"):
            change["linkedin_url"] = row["url"]
        if row["email"] and not p.get("email") and row["email"] not in emails_taken:
            change["email"] = row["email"]
            emails_taken.add(row["email"])
        if row["company"] and not p.get("company"):
            change["company"] = row["company"]
            if not p.get("company_id"):
                change["company_id"] = company_id(row)
        if row["position"] and not p.get("role"):
            change["role"] = row["position"]
        if not p.get("how_we_met"):
            change["how_we_met"] = _how_we_met(row)
        connected = row["connected"].isoformat() if row["connected"] else None
        if connected and connected > (p.get("last_contact_date") or ""):
            change["last_contact_date"] = connected
        if change:
            dbmod.update_person(db, p["id"], change)
            stats["updated"] += 1
        else:
            stats["unchanged"] += 1

    # One "connection" interaction per connection, on the day you connected.
    wanted = {_source_id(item["row"]): item for item in plan if item["row"]["connected"]}
    already = dbmod.existing_interaction_sources(db, list(wanted))
    interactions = [{
        "person_id": item["person"]["id"], "company_id": company_id(item["row"]), "type": "connection",
        "date": item["row"]["connected"].isoformat(), "summary": "Connected on LinkedIn",
        "source_message_id": source,
    } for source, item in wanted.items() if source not in already]
    dbmod.insert_interactions(db, interactions)
    stats["connections"] = len(interactions)
    return stats
