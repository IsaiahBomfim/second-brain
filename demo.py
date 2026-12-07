"""Demo mode: realistic fake data, kept in memory, never in your database.

Two pieces:
- MemoryDB: a stand-in for the Supabase client that keeps tables in a Python dict.
  It understands the same calls the app makes (select, insert, update, upsert,
  delete, eq, in_, gte, lt, is_, not_, order, range...), so every page and button
  works unchanged. Nothing it does ever reaches Supabase.
- build(today): about 150 fake people at 30 made-up companies, 6 months of
  interactions with a mix of warmth, topics, 8 applications in different stages,
  upcoming events, open tasks, notes and a briefing.

All names are invented (first and last names mixed at random), all companies are
made up, emails use the reserved .example domain, and nothing links to a real
LinkedIn profile or Gmail message. The same date always gives the same data.
"""

import copy
import itertools
import json
import random
import re
from datetime import date, datetime, time, timedelta, timezone

SEED = 2026
DEMO_EMAIL = "student@bayview.example"   # whose profile the demo shows

# ---------------------------------------------------------------------------
# MemoryDB: an in-memory stand-in for the Supabase client
# ---------------------------------------------------------------------------

# Column defaults the real tables fill in (schema.sql), so inserted rows look the same.
DEFAULTS = {
    "tasks": {"status": "open", "prep_notes": [], "message_count": 1, "snoozed_until": None,
              "person_id": None, "application_id": None, "gmail_id": None, "event_time": None,
              "reply_opener": None},
    "people": {"importance": 1, "last_nudged": None, "linkedin_url": None, "notes": None,
               "email": None, "company_id": None, "role": None, "last_contact_date": None},
    "companies": {"is_target": False, "industry": None},
    "applications": {"status": "applied", "furthest_status": "applied", "source_message_ids": [],
                     "location": None, "next_step": None, "next_step_due": None, "portal_link": None, "listing_id": None},
    "notes": {"person_id": None, "company_id": None, "application_id": None},
    "interactions": {"person_id": None, "company_id": None, "summary": None, "source_message_id": None},
    "briefings": {"emailed": False, "reconnect": []},
    "listings": {"company_id": None, "locations": [], "remote": False, "url": None, "description": None,
                 "level": "internship", "category": None, "source": None, "feeds": [], "posted_date": None,
                 "deadline": None, "closed_at": None},
    "job_boards": {"ats": None, "slug": None},
}


def _plain(value):
    """What a value looks like after a round trip through Supabase (dates -> ISO text)."""
    return json.loads(json.dumps(value, default=lambda o: o.isoformat()))


def _sort_key(value):
    # NULLs sort as the biggest value, like Postgres: last ascending, first descending.
    return value is None, value if value is not None else ""


class _Result:
    def __init__(self, data, count=None):
        self.data, self.count = data, count


class _Not:
    def __init__(self, query):
        self._q = query

    def __getattr__(self, name):
        method = getattr(self._q, name)

        def negated(*args, **kwargs):
            before = len(self._q._filters)
            method(*args, **kwargs)
            test = self._q._filters.pop(before)
            self._q._filters.append(lambda r: not test(r))
            return self._q
        return negated


class _Query:
    def __init__(self, db, table):
        self._db, self._table = db, table
        self._op, self._payload, self._columns = "select", None, None
        self._filters, self._orders, self._range, self._limit = [], [], None, None
        self._conflict, self._ignore_duplicates, self._count = "id", False, None

    # --- what to do -------------------------------------------------------
    def select(self, columns="*", count=None):
        self._op, self._count = "select", count
        names = [c.strip() for c in columns.split(",")]
        self._columns = None if "*" in names else names
        return self

    def insert(self, rows, **_):
        self._op, self._payload = "insert", rows
        return self

    def update(self, changes, count=None, **_):
        self._op, self._payload, self._count = "update", changes, count
        return self

    def upsert(self, rows, on_conflict="id", ignore_duplicates=False, **_):
        self._op, self._payload = "upsert", rows
        self._conflict, self._ignore_duplicates = on_conflict, ignore_duplicates
        return self

    def delete(self, **_):
        self._op = "delete"
        return self

    # --- filters ------------------------------------------------------------
    def _where(self, test):
        self._filters.append(test)
        return self

    def eq(self, col, val):
        val = _plain(val)
        return self._where(lambda r: r.get(col) == val)

    def neq(self, col, val):
        val = _plain(val)
        return self._where(lambda r: r.get(col) != val)

    def gt(self, col, val):
        val = _plain(val)
        return self._where(lambda r: r.get(col) is not None and r[col] > val)

    def gte(self, col, val):
        val = _plain(val)
        return self._where(lambda r: r.get(col) is not None and r[col] >= val)

    def lt(self, col, val):
        val = _plain(val)
        return self._where(lambda r: r.get(col) is not None and r[col] < val)

    def lte(self, col, val):
        val = _plain(val)
        return self._where(lambda r: r.get(col) is not None and r[col] <= val)

    def in_(self, col, vals):
        vals = _plain(list(vals))
        return self._where(lambda r: r.get(col) in vals)

    def is_(self, col, val):
        want = None if val in (None, "null") else val
        return self._where(lambda r: r.get(col) is want or r.get(col) == want)

    @property
    def not_(self):
        return _Not(self)

    def order(self, col, desc=False, **_):
        self._orders.append((col, desc))
        return self

    def limit(self, n, **_):
        self._limit = n
        return self

    def range(self, start, end, **_):
        self._range = (start, end)
        return self

    # --- run ---------------------------------------------------------------
    def execute(self):
        rows = self._db.tables.setdefault(self._table, [])
        hits = [r for r in rows if all(test(r) for test in self._filters)]
        if self._op == "select":
            for col, desc in reversed(self._orders):
                hits.sort(key=lambda r: _sort_key(r.get(col)), reverse=desc)
            count = len(hits)
            if self._range:
                hits = hits[self._range[0]:self._range[1] + 1]
            if self._limit is not None:
                hits = hits[:self._limit]
            if self._columns:
                hits = [{c: r.get(c) for c in self._columns} for r in hits]
            return _Result(copy.deepcopy(hits), count if self._count else None)

        self._db.version += 1
        if self._op == "insert":
            out = [self._db.add(self._table, r) for r in self._rows()]
        elif self._op == "update":
            changes = _plain(self._payload)
            for r in hits:
                r.update(changes)
            out = hits
        elif self._op == "delete":
            gone = {id(r) for r in hits}
            self._db.tables[self._table] = [r for r in rows if id(r) not in gone]
            out = hits
        else:   # upsert
            out = []
            keys = [k.strip() for k in self._conflict.split(",")]
            for new in self._rows():
                old = next((r for r in rows if all(r.get(k) == new.get(k) for k in keys)), None)
                if old is None:
                    out.append(self._db.add(self._table, new))
                elif not self._ignore_duplicates:
                    old.update(_plain(new))
                    out.append(old)
        return _Result(copy.deepcopy(out), len(out) if self._count else None)

    def _rows(self):
        return self._payload if isinstance(self._payload, list) else [self._payload]


class MemoryDB:
    """Tables in memory. Use it anywhere the code expects the Supabase client."""

    def __init__(self, tables):
        self.tables = copy.deepcopy(tables)
        top = max((r.get("id") or 0 for rows in self.tables.values() for r in rows), default=0)
        self._ids = itertools.count(top + 1)
        self.version = 0     # goes up on every write (the app uses it to know when to recompute)

    def table(self, name):
        return _Query(self, name)

    def add(self, table, row):
        row = {**copy.deepcopy(DEFAULTS.get(table, {})), **_plain(row)}
        if table != "person_topics":
            row.setdefault("id", next(self._ids))
            row.setdefault("created_at", datetime.now(timezone.utc).isoformat())
        self.tables.setdefault(table, []).append(row)
        return row


# ---------------------------------------------------------------------------
# The fake world
# ---------------------------------------------------------------------------

FIRST = ["Maya", "Jordan", "Priya", "Ethan", "Sofia", "Marcus", "Aisha", "Liam", "Chloe", "Diego",
         "Hannah", "Kenji", "Grace", "Omar", "Leah", "Mateo", "Nora", "Caleb", "Zara", "Tyler",
         "Imani", "Lucas", "Ava", "Rohan", "Elena", "Noah", "Jasmine", "Owen", "Mei", "Samuel",
         "Isabel", "Andre", "Tessa", "Arjun", "Riley", "Camila", "Julian", "Naomi", "Felix", "Lena",
         "Malik", "Harper", "Theo", "Yara", "Gabriel", "Ines", "Dev", "Clara", "Wesley", "Amara"]
LAST = ["Okafor", "Lindqvist", "Ramirez", "Chen", "Whitfield", "Nakamura", "Abernathy", "Kowalski",
        "Desai", "Moreau", "Haddad", "Brennan", "Castellano", "Osei", "Varga", "Holloway", "Iyer",
        "Petrov", "Calloway", "Duarte", "Fairbanks", "Gallagher", "Huang", "Mbeki", "Novak",
        "Quintero", "Rasmussen", "Sorensen", "Tanaka", "Underwood", "Vasquez", "Winslow", "Yilmaz",
        "Zeller", "Ashford", "Bianchi", "Delacroix", "Ferreira", "Gupta", "Kerrigan"]

# (name, industry, is_target): invented names, none of them real companies.
COMPANIES = [
    ("Harborline Capital", "Finance", True), ("Northwind Analytics", "Data & Analytics", True),
    ("Bluefin Health", "Healthcare", False), ("Copperleaf Consulting", "Consulting", True),
    ("Granite Peak Partners", "Finance", False), ("Lumen Field Sports Lab", "Sports", True),
    ("Silverbirch Software", "Tech", False), ("Tidewater Media", "Media", False),
    ("Quarry Street Ventures", "Finance", False), ("Brightpath Learning", "Education", False),
    ("Orchard & Vine Retail", "Retail", False), ("Fieldstone Insurance", "Finance", False),
    ("Nimbus AI", "AI", True), ("Redwood Row Advisors", "Consulting", False),
    ("Kestrel Logistics", "Other", False), ("Pinecrest Bank", "Finance", False),
    ("Cobalt Ridge Energy", "Other", False), ("Meridian Sports Group", "Sports", False),
    ("Lantern Labs", "AI", False), ("Saltmarsh Studios", "Media", False),
    ("Ironwood Health Partners", "Healthcare", False), ("Beacon Hill Data", "Data & Analytics", False),
    ("Foxglove Commerce", "Retail", False), ("Summit Arc Consulting", "Consulting", False),
    ("Wavecrest Robotics", "Tech", False), ("Hollowbrook Civic Tech", "Government", False),
    ("Starling Payments", "Tech", True), ("Marigold Brands", "Retail", False),
    ("Evergreen Grid", "Other", False), ("Bayline Hockey Club", "Sports", False),
]
ROLES = {
    "Finance": ["Investment Analyst", "Associate", "Equity Research Analyst", "Risk Analyst", "VP, Corporate Finance"],
    "Data & Analytics": ["Data Analyst", "Analytics Engineer", "Data Scientist", "Analytics Manager"],
    "Healthcare": ["Operations Analyst", "Product Manager", "Data Scientist"],
    "Consulting": ["Consultant", "Senior Consultant", "Engagement Manager", "Business Analyst"],
    "Sports": ["Performance Analyst", "Partnerships Coordinator", "Data Engineer", "Scout, Analytics"],
    "Tech": ["Software Engineer", "Product Manager", "Data Engineer", "Recruiter"],
    "Media": ["Producer", "Audience Analyst", "Marketing Manager"],
    "Education": ["Program Manager", "Learning Designer"],
    "Retail": ["Merchandising Analyst", "Marketing Analyst", "Supply Chain Analyst"],
    "AI": ["Machine Learning Engineer", "Research Scientist", "Product Manager"],
    "Government": ["Policy Analyst", "Data Analyst"],
    "Other": ["Operations Manager", "Business Analyst", "Recruiter"],
}
TOPICS = ["Data analytics", "Finance", "Sports", "Consulting", "Software engineering", "Marketing",
          "Product management", "Machine learning", "Private equity", "Healthcare", "Venture capital",
          "Entrepreneurship", "Supply chain", "Design"]
TOPICS_BY_INDUSTRY = {
    "Finance": ["Finance", "Private equity", "Venture capital"], "Data & Analytics": ["Data analytics", "Machine learning"],
    "Healthcare": ["Healthcare", "Data analytics"], "Consulting": ["Consulting", "Product management"],
    "Sports": ["Sports", "Data analytics"], "Tech": ["Software engineering", "Product management"],
    "Media": ["Marketing", "Design"], "Education": ["Product management", "Design"],
    "Retail": ["Marketing", "Supply chain"], "AI": ["Machine learning", "Software engineering"],
    "Government": ["Data analytics"], "Other": ["Supply chain", "Entrepreneurship"],
}
HOW_WE_MET = ["Career fair", "Alumni panel", "Coffee chat after a class talk", "Intro from a professor",
              "Case competition", "Summer internship", "Club speaker event", "Cold LinkedIn message",
              "Networking night", "Friend of a classmate"]
SUMMARIES = {
    "coffee_chat": ["Coffee chat about their path into {field}", "Talked about recruiting timelines",
                    "Walked through what a first year at {co} looks like", "Talked about switching into {field}"],
    "call": ["Call about the summer analyst role", "Quick call about resume feedback", "Mock interview practice"],
    "event": ["Met at the fall career fair", "Chatted after the alumni panel", "Met at the case competition"],
    "linkedin_message": ["Asked about internship openings at {co}", "Shared an article on {field}",
                         "Followed up after the info session", "Sent congratulations on the new role"],
    "email_in": ["Sent notes from the info session", "Shared a job posting at {co}", "Replied about grabbing coffee"],
    "reply_sent": ["Replied", "Sent a thank-you"],
    "connection": ["Connected on LinkedIn"],
}
NOTES = ["Prefers email over LinkedIn", "Their team uses dbt and Looker", "Has a dog named Biscuit",
         "Ran the Boston marathon last spring", "Recommended reading 'The Signal and the Noise'",
         "Said to reach out again in January about summer roles", "Went to the same high school as me",
         "Offered to refer me when postings open", "Mentioned they hire juniors in the spring"]
CHECK_INS = ["Hi {first}! Saw {co} in the news this week and thought of you. How's the new quarter going?",
             "Hi {first}, hope the fall's been good! I've been digging into {field} lately and would love your take.",
             "Hi {first}, it's been a few months! Any chance you'd have 15 minutes for a quick catch-up?"]

# The warmth mix: (share of people, days since last contact, interactions in 6 months)
PROFILES = [("hot", 0.10, (0, 6), (5, 9)), ("warm", 0.17, (5, 16), (3, 6)),
            ("cooling", 0.23, (14, 35), (2, 4)), ("cold", 0.28, (35, 90), (1, 3)),
            ("frozen", 0.22, (100, 175), (1, 2))]


def _iso(d):
    return d.isoformat()


def _stamp(d, hour=10):
    return datetime.combine(d, time(hour), tzinfo=timezone.utc).isoformat()


def _key(text):
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def build(today, people=150):
    """{table: rows} for a believable network as of `today`."""
    rnd = random.Random(SEED)
    D = lambda n: today + timedelta(days=n)     # noqa: E731 - D(-3) = three days ago
    start = D(-182)
    t = {name: [] for name in ("companies", "people", "interactions", "topics", "person_topics",
                               "applications", "notes", "tasks", "messages", "briefings", "topic_sources")}
    ids = itertools.count(1)

    # Companies
    for name, industry, target in COMPANIES:
        t["companies"].append({"id": next(ids), "name": name, "name_key": _key(name), "industry": industry,
                               "is_target": target, "created_at": _stamp(start - timedelta(days=rnd.randint(0, 30)))})
    companies = t["companies"]
    # A few companies are where most people are, like a real network.
    weights = [9, 8, 4, 7, 3, 7, 4, 2, 2, 2, 2, 2, 6, 3, 1, 3, 1, 3, 2, 1, 2, 3, 1, 2, 2, 1, 5, 1, 1, 2]

    # Topics
    for name in TOPICS:
        t["topics"].append({"id": next(ids), "name": name, "name_key": _key(name), "created_at": _stamp(start)})
    topic_id = {tp["name"]: tp["id"] for tp in t["topics"]}

    # People and their interactions
    names = rnd.sample([f"{f} {l}" for f in FIRST for l in LAST], people)
    bands = [p for p in PROFILES for _ in range(round(p[1] * people))][:people]
    while len(bands) < people:
        bands.append(PROFILES[3])
    rnd.shuffle(bands)
    for name, (band, _, (lo, hi), (n_lo, n_hi)) in zip(names, bands):
        company = rnd.choices(companies, weights)[0] if rnd.random() < 0.92 else None
        industry = company["industry"] if company else "Other"
        importance = 3 if band in ("hot", "warm") and rnd.random() < 0.3 else rnd.choices([1, 2, 3], [6, 3, 1])[0]
        last = D(-rnd.randint(lo, hi))
        first_day = max(start, last - timedelta(days=rnd.randint(10, 160)))
        pid = next(ids)
        email = None
        if rnd.random() < 0.25:
            domain = _key(company["name"]).split()[0] if company else "mail"
            email = f"{name.split()[0].lower()}.{name.split()[1].lower()}@{domain}.example"
        t["people"].append({
            "id": pid, "name": name, "name_key": _key(name), "email": email,
            "company": company["name"] if company else None, "company_id": company["id"] if company else None,
            "role": rnd.choice(ROLES[industry]), "importance": importance,
            "how_we_met": rnd.choice(HOW_WE_MET), "last_contact_date": _iso(last), "last_nudged": None,
            "notes": rnd.choice(NOTES) if rnd.random() < 0.12 else None, "linkedin_url": None,
            "created_at": _stamp(first_day),
        })
        field = rnd.choice(TOPICS_BY_INDUSTRY[industry]).lower()
        count = rnd.randint(n_lo, n_hi)
        days = sorted({last} | {first_day + timedelta(days=rnd.randint(0, max(0, (last - first_day).days)))
                                for _ in range(count - 1)})
        for k, day in enumerate(days):
            kind = "connection" if k == 0 and rnd.random() < 0.4 else rnd.choices(
                ["coffee_chat", "call", "event", "linkedin_message", "email_in", "reply_sent"], [3, 2, 2, 4, 3, 3])[0]
            summary = rnd.choice(SUMMARIES[kind]).format(co=company["name"] if company else "their company", field=field)
            t["interactions"].append({"id": next(ids), "person_id": pid, "company_id": company["id"] if company else None,
                                      "type": kind, "date": _iso(day), "summary": summary,
                                      "source_message_id": None, "created_at": _stamp(day)})
        if rnd.random() < 0.88:
            picks = set(rnd.sample(TOPICS_BY_INDUSTRY[industry], k=1))
            if rnd.random() < 0.5:
                picks.add(rnd.choice(TOPICS))
            t["person_topics"] += [{"person_id": pid, "topic_id": topic_id[n]} for n in sorted(picks)]

    people_rows = t["people"]
    by_name = {c["name"]: c for c in companies}
    hot_people = [p for p, b in zip(people_rows, bands) if b[0] in ("hot", "warm")]

    # Applications: 8, one in every stage
    apps = [
        ("Harborline Capital", "Investment Banking Summer Analyst", "Boston, MA", "interview", -34, -3,
         "Superday", 6),
        ("Northwind Analytics", "Data Analyst Intern", "Remote", "assessment", -21, -4, "SQL take-home", 2),
        ("Nimbus AI", "Product Analyst Intern", "New York, NY", "applied", -9, -9, None, None),
        ("Copperleaf Consulting", "Business Analyst Intern", "Boston, MA", "interview", -40, -6,
         "Case interview round 2", 9),
        ("Starling Payments", "Strategy & Ops Intern", "Chicago, IL", "offer", -55, -2, "Decide on the offer", 12),
        ("Lumen Field Sports Lab", "Sports Analytics Intern", "Boston, MA", "rejected", -48, -15, None, None),
        ("Silverbirch Software", "Software Engineering Intern", "Seattle, WA", "ghosted", -70, -52, None, None),
        ("Beacon Hill Data", "Analytics Intern", "Providence, RI", "applied", -16, -16, None, None),
    ]
    reached = {"applied": "applied", "assessment": "assessment", "interview": "interview", "offer": "offer",
               "rejected": "interview", "ghosted": "applied"}
    for company, role, where, status, applied, updated, step, step_due in apps:
        t["applications"].append({
            "id": next(ids), "company_id": by_name[company]["id"], "role": role, "location": where,
            "status": status, "applied_date": _iso(D(applied)), "last_update_date": _iso(D(updated)),
            "next_step": step, "next_step_due": _iso(D(step_due)) if step_due is not None else None,
            "portal_link": None, "furthest_status": reached[status], "source_message_ids": [],
            "created_at": _stamp(D(applied)),
        })
    app_by_company = {a["company_id"]: a for a in t["applications"]}

    # Notes on people, companies and applications
    for p in rnd.sample(people_rows, 14):
        made = D(-rnd.randint(1, 120))
        t["notes"].append({"id": next(ids), "person_id": p["id"], "company_id": p["company_id"],
                           "application_id": None, "text": rnd.choice(NOTES), "created_at": _stamp(made)})
    for company, text in [("Harborline Capital", "Superday is 4 back-to-back interviews; review DCFs"),
                          ("Starling Payments", "Offer deadline is firm; ask about the return-offer rate"),
                          ("Copperleaf Consulting", "Round 2 case is a market-sizing problem"),
                          ("Nimbus AI", "Team works on forecasting for retailers")]:
        c = by_name[company]
        a = app_by_company.get(c["id"])
        t["notes"].append({"id": next(ids), "person_id": None, "company_id": c["id"],
                           "application_id": a["id"] if a else None, "text": text, "created_at": _stamp(D(-rnd.randint(2, 20)))})

    # Tasks: things due, upcoming events, connection requests, and past events
    def task(title, action, source, due, priority="medium", desc="", person=None, at=None, opener=None,
             prep=(), status="open", app=None, messages=1):
        t["tasks"].append({
            "id": next(ids), "title": title, "description": desc or title, "action": action, "source": source,
            "due": _iso(due) if due else None, "priority": priority, "event_time": at,
            "reply_opener": opener, "prep_notes": list(prep), "message_count": messages,
            "person_id": person["id"] if person else None, "gmail_id": None, "status": status,
            "snoozed_until": None, "merge_key": f"demo {next(ids)}", "application_id": app,
            "created_at": _stamp(due - timedelta(days=3) if due else today),
        })

    a, b, c, d, e, f = rnd.sample(hot_people, 6)
    first = lambda p: p["name"].split()[0]  # noqa: E731
    task(f"Reply to {a['name']}", "reply", "linkedin", D(-2), "high",
         f"{a['role']} at {a['company']} asked if you're free for a call next week.", a,
         opener=f"Hi {first(a)}, thanks for reaching out! Next week works great.", messages=2)
    task(f"Reply to {b['name']}", "reply", "linkedin", D(0), "high",
         f"{b['role']} at {b['company']} shared a posting for a spring internship.", b,
         opener=f"Thanks {first(b)}! I'd love to hear more about the team.")
    task("Register for spring classes", "todo", "school", D(0), "high", "Registration closes at 5pm today.",
         prep=["Have your advisor PIN ready"])
    task("Submit the SQL take-home for Northwind Analytics", "todo", "applications", D(2), "high",
         "Three questions, about two hours.", app=app_by_company[by_name["Northwind Analytics"]["id"]]["id"])
    task(f"Send {c['name']} the dashboard you mentioned", "todo", "chat", D(1), "medium",
         f"You told {first(c)} you'd send it after your coffee chat.", c)
    task(f"Send thank-you to {d['name']}", "reply", "chat", D(1), "high",
         f"Thank {first(d)} for the call on {D(-1):%a %-m/%-d}.", d,
         opener=f"Hi {first(d)}, thanks again for the time yesterday!")
    task("Career fair: Spring internship expo", "event", "school", D(3), "medium",
         "40+ employers in the student center.", at="11:00", prep=["Print 10 resumes", "Business casual"])
    task(f"Coffee with {e['name']}", "event", "chat", D(5), "medium", f"Coffee near {e['company'] or 'campus'}.", e,
         at="09:30")
    task("Alumni panel: careers in analytics", "event", "school", D(8), "low", "Five alumni, Q&A after.", at="18:00")
    task("Harborline Capital Superday", "event", "applications", D(6), "high", "Four interviews, in person.",
         at="08:30", app=app_by_company[by_name["Harborline Capital"]["id"]]["id"], prep=["Review DCF basics"])
    task("Finish the stats problem set", "todo", "school", D(4), "medium", "Chapters 7 and 8.")
    task("Update resume with the case competition", "todo", "chat", D(12), "low", "Add the 2nd-place finish.")
    task(f"Follow up with {f['name']}", "reply", "chat", D(26), "medium", f"Four weeks after your chat with {first(f)}.", f)
    for p in rnd.sample([p for p in people_rows if p not in hot_people], 3):
        task(f"Accept {p['name']}'s connection request", "accept_connection", "linkedin", None, "medium",
             "Connection request.", p)
    for p, back in zip(rnd.sample(hot_people, 5), (12, 25, 41, 63, 97)):
        task(f"Coffee with {p['name']}", "event", "chat", D(-back), "medium", "Coffee chat.", p,
             at="10:00", status="done")
    task("Fall career fair", "event", "school", D(-58), "medium", "Fall career fair.", at="11:00", status="done")

    # The morning briefing, written by the same code as the real one
    import briefing
    import student_profile
    from people import going_cold
    from warmth import score_people
    scored = score_people(copy.deepcopy(people_rows), t["interactions"], today)
    cold = going_cold(scored, today, t["interactions"])
    reconnect = [{
        "id": p["id"], "name": p["name"], "company": p.get("company"),
        "days_since": (today - date.fromisoformat(p["last_contact_date"])).days,
        "warmth": p["warmth"], "warmth_band": p["warmth_band"],
        "check_in_line": rnd.choice(CHECK_INS).format(first=first(p), co=p.get("company") or "work",
                                                      field=rnd.choice(TOPICS).lower()),
    } for p in cold]
    changes = [{"company": "Starling Payments", "role": "Strategy & Ops Intern", "from": "interview", "to": "offer"},
               {"company": "Nimbus AI", "role": "Product Analyst Intern", "from": None, "to": "applied"}]
    recent = [{"action": "read", "priority": "high", "sender": "Career Services", "source": "school",
               "summary": "Spring internship expo moved to the student center."}] + \
             [{"action": "read", "priority": "low", "sender": None, "source": s, "summary": ""}
              for s in ("linkedin", "linkedin", "school", "linkedin")]
    open_tasks = [x for x in t["tasks"] if x["status"] == "open"]
    subject, text = briefing.build_briefing(open_tasks, recent, today, reconnect=reconnect, applications=changes)
    t["briefings"].append({"id": next(ids), "date": _iso(today), "subject": subject, "text": text,
                           "emailed": False, "reconnect": reconnect, "created_at": _stamp(today, 11)})

    # The internship-finder profile of the made-up student.
    resume = student_profile.SAMPLE_RESUME
    t["profiles"] = [student_profile.stamp({
        **resume,
        "roles": ["Data Analyst", "Sports Analytics", "Business Analyst"],
        "industries": ["Sports", "Data & Analytics", "Finance"],
        "locations": ["Boston, MA", "New York, NY"], "remote_ok": True,
        "target_companies": [c["name"] for c in companies if c["is_target"]],
    }, DEMO_EMAIL) | {"updated_at": _stamp(D(-20), 9)}]   # fixed, so a date always gives the same data

    t["listings"], t["job_boards"] = _listings(today, companies, ids)
    t["listing_scores"] = _scores(today, t["listings"], student_profile.clean(t["profiles"][0]), companies)
    t["listing_actions"] = _actions(today, t, ids)

    # The briefing's TOP MATCHES (strong new listings), like the morning run adds them.
    import matching
    import outreach
    from warmth import score_people
    profile = student_profile.clean(t["profiles"][0])
    network = outreach.index_people(score_people(copy.deepcopy(t["people"]), t["interactions"], today), companies)
    scores = {s["listing_id"]: s for s in t["listing_scores"]}
    plan = matching.plan(t["listings"], scores, profile, today, companies, network)
    picks = matching.pick_for_briefing(matching.ranked(plan, scores), {a["listing_id"] for a in t["listing_actions"]},
                                       set(), today)
    if picks:
        subject, text = briefing.build_briefing(open_tasks, recent, today, reconnect=reconnect,
                                                applications=changes, matches=picks)
        t["briefings"][-1].update(subject=subject, text=text, matches=picks)
    return t


# ---------------------------------------------------------------------------
# Internship listings (the finder): made-up roles at made-up companies
# ---------------------------------------------------------------------------

# (company, title, category, locations, eligibility line or "", level)
LISTINGS = [
    ("Lumen Field Sports Lab", "Sports Analytics Intern", "Data Science, AI & ML", ["Boston, MA"],
     "Open to rising juniors and seniors.", "internship"),
    ("Lumen Field Sports Lab", "Sophomore Insight Program: Performance Data", "Data Science, AI & ML",
     ["Boston, MA"], "Built for first- and second-year students; no experience needed.", "internship"),
    ("Northwind Analytics", "Data Analyst Intern", "Data Science, AI & ML", ["Boston, MA", "Remote"],
     "Students graduating in 2028 or 2029.", "internship"),
    ("Northwind Analytics", "Analytics Engineering Intern", "Software Engineering", ["New York, NY"],
     "Rising seniors preferred.", "internship"),
    ("Harborline Capital", "Summer Analyst, Investment Banking", "Quantitative Finance", ["New York, NY"],
     "Rising juniors (Class of 2029).", "internship"),
    ("Harborline Capital", "Early Insights Week", "Quantitative Finance", ["New York, NY", "Boston, MA"],
     "For freshmen and sophomores exploring finance.", "internship"),
    ("Harborline Capital", "Quantitative Research Intern", "Quantitative Finance", ["New York, NY"],
     "", "internship"),
    ("Copperleaf Consulting", "Business Analyst Intern", "Product Management", ["Boston, MA", "Chicago, IL"],
     "Rising seniors (Class of 2028) only.", "internship"),
    ("Copperleaf Consulting", "Sophomore Leadership Program", "Product Management", ["Boston, MA"],
     "Open to sophomores of every major.", "internship"),
    ("Nimbus AI", "Machine Learning Intern", "Data Science, AI & ML", ["San Francisco, CA", "Remote"],
     "Pursuing a BS or MS; junior standing or above.", "internship"),
    ("Nimbus AI", "Data Science Intern", "Data Science, AI & ML", ["San Francisco, CA"], "", "internship"),
    ("Nimbus AI", "Software Engineer, New Grad", "Software Engineering", ["San Francisco, CA", "Seattle, WA"],
     "Graduating between December 2026 and June 2027.", "entry"),
    ("Starling Payments", "Product Analyst Intern", "Product Management", ["New York, NY", "Remote"],
     "Rising juniors and seniors.", "internship"),
    ("Starling Payments", "Software Engineering Intern", "Software Engineering", ["Austin, TX"],
     "", "internship"),
    ("Meridian Sports Group", "Business Intelligence Intern", "Data Science, AI & ML", ["Boston, MA"],
     "Any class year welcome, including sophomores.", "internship"),
    ("Meridian Sports Group", "Ticketing Strategy Intern", "Product Management", ["Boston, MA"],
     "", "internship"),
    ("Bayline Hockey Club", "Hockey Operations Analytics Intern", "Data Science, AI & ML", ["Boston, MA"],
     "Juniors and seniors in a quantitative major.", "internship"),
    ("Beacon Hill Data", "Data Engineering Co-op", "Software Engineering", ["Boston, MA"],
     "Six-month co-op for students in a co-op program.", "internship"),
    ("Beacon Hill Data", "Junior Data Analyst", "Data Science, AI & ML", ["Boston, MA"],
     "Entry-level role for recent graduates.", "entry"),
    ("Silverbirch Software", "Software Engineer Intern", "Software Engineering", ["Seattle, WA", "Remote"],
     "Rising juniors and seniors.", "internship"),
    ("Silverbirch Software", "Explore Program Intern", "Software Engineering", ["Seattle, WA"],
     "For first- and second-year students.", "internship"),
    ("Granite Peak Partners", "Private Equity Summer Analyst", "Quantitative Finance", ["New York, NY"],
     "Class of 2028.", "internship"),
    ("Pinecrest Bank", "Risk Analytics Intern", "Quantitative Finance", ["Boston, MA"], "", "internship"),
    ("Pinecrest Bank", "Financial Analyst Development Program", "Quantitative Finance", ["Boston, MA"],
     "Graduating seniors.", "entry"),
    ("Fieldstone Insurance", "Actuarial Intern", "Quantitative Finance", ["Chicago, IL"],
     "Sophomores and juniors with at least one actuarial exam welcome.", "internship"),
    ("Bluefin Health", "Health Data Analyst Intern", "Data Science, AI & ML", ["Boston, MA", "Remote"],
     "", "internship"),
    ("Ironwood Health Partners", "Operations Analyst Intern", "Product Management", ["Atlanta, GA"],
     "Rising seniors preferred.", "internship"),
    ("Tidewater Media", "Audience Insights Intern", "Data Science, AI & ML", ["New York, NY"],
     "", "internship"),
    ("Saltmarsh Studios", "Marketing Analytics Intern", "Product Management", ["Los Angeles, CA"],
     "Open to all class years.", "internship"),
    ("Brightpath Learning", "Learning Data Intern", "Data Science, AI & ML", ["Remote"], "", "internship"),
    ("Orchard & Vine Retail", "Merchandising Analytics Intern", "Data Science, AI & ML", ["New York, NY"],
     "Rising juniors.", "internship"),
    ("Foxglove Commerce", "Growth Analyst Intern", "Product Management", ["Austin, TX", "Remote"],
     "", "internship"),
    ("Wavecrest Robotics", "Hardware Test Intern", "Hardware", ["Denver, CO"],
     "Juniors and seniors in engineering.", "internship"),
    ("Lantern Labs", "AI Research Intern", "Data Science, AI & ML", ["San Francisco, CA"],
     "PhD or MS students.", "internship"),
    ("Kestrel Logistics", "Supply Chain Analyst Intern", "Product Management", ["Chicago, IL"],
     "", "internship"),
    ("Hollowbrook Civic Tech", "Civic Data Fellow (Summer)", "Data Science, AI & ML", ["Washington, DC"],
     "Undergraduates of any year.", "internship"),
    ("Summit Arc Consulting", "Strategy Consulting Intern", "Product Management", ["Boston, MA", "New York, NY"],
     "Rising seniors.", "internship"),
    ("Redwood Row Advisors", "Wealth Management Summer Analyst", "Quantitative Finance", ["Boston, MA"],
     "Sophomores and juniors.", "internship"),
    ("Quarry Street Ventures", "Venture Analyst Intern", "Quantitative Finance", ["Boston, MA"], "", "internship"),
    ("Evergreen Grid", "Energy Data Intern", "Data Science, AI & ML", ["Denver, CO", "Remote"], "", "internship"),
    ("Cobalt Ridge Energy", "Data Science Co-op", "Data Science, AI & ML", ["Austin, TX"],
     "Juniors in a co-op program.", "internship"),
    ("Marigold Brands", "Consumer Insights Intern", "Data Science, AI & ML", ["Chicago, IL"], "", "internship"),
    # Companies you don't know anyone at (they come from the community lists).
    ("Polestar Freightworks", "Data Analyst Intern", "Data Science, AI & ML", ["Chicago, IL"],
     "", "internship"),
    ("Riverbend Arena Group", "Fan Analytics Intern", "Data Science, AI & ML", ["New York, NY"],
     "Open to sophomores and juniors.", "internship"),
    ("Ashgrove Mutual", "Investment Analyst Intern", "Quantitative Finance", ["Boston, MA"],
     "", "internship"),
    ("Clearwater Biotech", "Bioinformatics Intern", "Data Science, AI & ML", ["Boston, MA"],
     "Rising seniors in biology or CS.", "internship"),
]
# Board each made-up company "uses" (None: not found, so only the lists cover it).
DEMO_BOARDS = {"Lumen Field Sports Lab": "greenhouse", "Northwind Analytics": "greenhouse",
               "Harborline Capital": "greenhouse", "Copperleaf Consulting": "lever", "Nimbus AI": "greenhouse",
               "Starling Payments": "lever", "Meridian Sports Group": "lever", "Beacon Hill Data": "greenhouse",
               "Silverbirch Software": "greenhouse", "Bluefin Health": None, "Granite Peak Partners": None,
               "Pinecrest Bank": "lever", "Bayline Hockey Club": None, "Tidewater Media": None}
DUTIES = {
    "Data Science, AI & ML": "Clean and analyze data in SQL and Python, build dashboards in Tableau, "
                             "and present findings to the team every other week.",
    "Software Engineering": "Ship features with a small team: write Python or TypeScript, review code, "
                            "and learn how we test and deploy.",
    "Quantitative Finance": "Build models in Excel and Python, research companies and markets, and "
                            "support senior analysts on live work.",
    "Product Management": "Interview users, size problems with data, and help turn findings into "
                          "plans with product and operations leads.",
    "Hardware": "Run test plans on prototypes, log results and help debug failures with the hardware team.",
}


def _scores(today, listings, profile, companies):
    """Made-up match scores for the listings that pass the demo student's filter, except
    today's new ones (so there's something to score)."""
    import matching
    p = matching.plan(listings, {}, profile, today, companies)
    older = [l for l in p["to_score"] if l["first_seen"] != _iso(today)]
    found, _ = matching.demo_scorer(profile, older, today)
    return [{"listing_id": s["id"], "profile_hash": p["hash"], "score": s["score"], "reason": s["reason"],
             "model": "demo", "scored_at": _stamp(today - timedelta(days=1), 8)} for s in found]


def _actions(today, t, ids):
    """One saved listing (it's in Applications as "interested") and one dismissed one."""
    by_title = {(r["company"], r["title"]): r for r in t["listings"]}
    saved = by_title[("Bluefin Health", "Health Data Analyst Intern")]
    dismissed = by_title[("Foxglove Commerce", "Growth Analyst Intern")]
    company_id = saved["company_id"]
    app = {"id": next(ids), "company_id": company_id, "role": saved["title"], "location": "Remote",
           "status": "interested", "furthest_status": "interested", "applied_date": None,
           "last_update_date": _iso(today - timedelta(days=3)), "next_step": None, "next_step_due": None,
           "portal_link": None, "source_message_ids": [], "listing_id": saved["id"],
           "created_at": _stamp(today - timedelta(days=3))}
    t["applications"].append(app)
    when = _stamp(today - timedelta(days=3))
    return [{"listing_id": saved["id"], "status": "saved", "application_id": app["id"], "updated_at": when},
            {"listing_id": dismissed["id"], "status": "dismissed", "application_id": None, "updated_at": when}]


def _listings(today, companies, ids):
    """Open, new and closed listings, plus which companies have a job board."""
    rnd = random.Random(SEED + 7)     # its own stream, so the rest of the demo stays the same
    D = lambda n: today + timedelta(days=n)     # noqa: E731
    by_name = {c["name"]: c for c in companies}
    rows = []
    for i, (company, title, category, places, who, level) in enumerate(LISTINGS):
        ats = DEMO_BOARDS.get(company)
        slug = _key(company).replace(" ", "")
        feeds = ([f"{ats}:{slug}"] if ats else []) + rnd.sample(
            ["github:Simplify", "github:vanshb03", "github:SpeedyApply"], k=rnd.choice([0, 1, 1, 2]) if ats else 1)
        first_seen = D(0) if i % 6 == 0 else D(-rnd.choice([1, 2, 4, 7, 11, 16, 23, 30]))
        closed = D(-rnd.randint(0, 3)) if i % 11 == 5 else None
        deadline = D(rnd.choice([2, 5, 7, 12, 20, 34, 45])) if i % 3 == 1 else None
        when = f", summer {today.year + 1}" if level == "internship" else ""
        about = f"{title} at {company}{when}. {DUTIES[category]} {who}".strip()
        rows.append({
            "id": next(ids), "dedupe_key": f"{_key(company)}|{_key(title)}", "company": company,
            "company_id": by_name[company]["id"] if company in by_name else None, "title": title,
            "locations": places, "remote": "Remote" in places, "url": None,
            "description": about + " Paid, 10 to 12 weeks." * (level == "internship"),
            "level": level, "category": category, "source": ats or "github", "feeds": sorted(feeds),
            "posted_date": _iso(first_seen - timedelta(days=rnd.randint(0, 3))),
            "deadline": _iso(deadline) if deadline else None,
            "first_seen": _iso(first_seen), "last_seen": _iso(closed - timedelta(days=1) if closed else today),
            "closed_at": _iso(closed) if closed else None, "created_at": _stamp(first_seen, 7),
        })
    boards = [{"company_key": _key(name), "company": name, "ats": ats,
               "slug": _key(name).replace(" ", "") if ats else None, "checked_at": _iso(D(-rnd.randint(1, 25)))}
              for name, ats in DEMO_BOARDS.items()]
    return rows, boards
