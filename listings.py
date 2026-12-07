"""INTERNSHIP LISTINGS: gathers open internships (and a few entry-level roles) every
morning from public, allowed sources only:

- Company job boards on Greenhouse and Lever, through their public job-board APIs.
  Watched companies: your target companies first, then the companies in your People
  list with the most people (MAX_BOARD_COMPANIES). Brewed finds a company's board by
  trying its name; JOB_BOARDS in config.py fixes any it gets wrong.
- Community-kept internship lists on GitHub (INTERNSHIP_LISTS): the tables in their
  public READMEs, in either HTML or markdown form.
- Optionally Adzuna's job search API (USE_ADZUNA), searching for your roles.

Never LinkedIn, Indeed or Handshake. Requests send only company names and your role
keywords; nothing about you.

The same job often shows up in several places (a company board and two lists), so
listings are merged by company + role ("dedupe key"). A listing is closed when every
source that had it was read successfully today and none of them has it any more, or
when no source has shown it for LISTING_STALE_DAYS. If it comes back, it reopens.
"""

import html
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import db as dbmod
from config import (ADZUNA_COUNTRY, ADZUNA_MAX_CALLS, BOARD_DISCOVERY_PER_RUN, BOARD_RECHECK_DAYS,
                    INTERNSHIP_LISTS, JOB_BOARDS, LISTING_STALE_DAYS, MAX_BOARD_COMPANIES,
                    TARGET_COMPANIES, USE_ADZUNA, TIMEZONE)
from network import company_key

USER_AGENT = "Brewed-internship-finder/1.0 (personal job search; daily)"
TIMEOUT = 20
WORKERS = 8
DESCRIPTION_CHARS = 4000
SOURCE_RANK = {"greenhouse": 0, "lever": 0, "github": 1, "adzuna": 2}   # whose link and text win

GREENHOUSE = "https://boards-api.greenhouse.io/v1/boards/{slug}"
LEVER = "https://api.lever.co/v0/postings/{slug}?mode=json"
ADZUNA = "https://api.adzuna.com/v1/api/jobs/{country}/search/1"


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def http_get(url, timeout=TIMEOUT):
    """(status, body bytes or None). Never raises for HTTP or network errors."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT,
                                                   "Accept": "application/json, text/plain, */*"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, None
    except Exception:              # timeouts, DNS, TLS...
        return 0, None


def _json(fetch, url):
    status, body = fetch(url)
    if status != 200 or body is None:
        return status, None
    try:
        return status, json.loads(body)
    except ValueError:
        return status, None


def strip_html(text, limit=DESCRIPTION_CHARS):
    """Job-board HTML (sometimes escaped twice) -> plain text."""
    text = html.unescape(html.unescape(text or ""))
    text = re.sub(r"(?i)<\s*(br|/p|/div|/li|/h\d)\s*/?>", "\n", text)
    text = re.sub(r"(?i)<li[^>]*>", "\n- ", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"[ \t ]+", " ", text)
    text = re.sub(r"\s*\n\s*", "\n", text).strip()
    return text[:limit]


def _text(cell):
    """A table cell's visible text, without markup or emoji."""
    text = strip_html(re.sub(r"(?is)<summary>.*?</summary>", " ", cell), limit=500)
    text = re.sub(r"\*\*|__|`", "", text)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)               # markdown links
    text = "".join(ch for ch in text if ch.isalnum() or ch in " &.,'()/+-:#\n")
    return " ".join(text.split())


INTERN_RE = re.compile(r"(?i)\b(intern|interns|internship|internships|co-?op|summer (analyst|associate)"
                       r"|apprentice|apprenticeship|early insights?|sophomore|insight (day|program)"
                       r"|student (researcher|program))\b")
ENTRY_RE = re.compile(r"(?i)\b(new grad|new graduate|entry[- ]level|early career|university graduate"
                      r"|graduate (program|scheme)|rotational program|associate program)\b")


def level_of(title, hint=""):
    """'internship', 'entry' or None (not a student role). Whole words only, so
    'International' isn't an internship."""
    if INTERN_RE.search(title) or INTERN_RE.search(hint or ""):
        return "internship"
    if ENTRY_RE.search(title):
        return "entry"
    return None


def norm_title(title):
    """'Data Analyst Intern - Summer 2027' and 'Data Analyst Intern (2027)' -> the same."""
    t = re.sub(r"(?i)\b(20\d\d|summer|fall|spring|winter|autumn)\b", " ", title.lower())
    return " ".join(re.sub(r"[^a-z0-9+#]+", " ", t).split())


def dedupe_key(company, title):
    return f"{company_key(company)}|{norm_title(title)}"


def https(url):
    url = (url or "").strip()
    if url.startswith("http://"):
        url = "https://" + url[len("http://"):]
    return url if url.startswith("https://") else None


def _clean_url(url):
    """Drop tracking parameters (utm_*, ref=...) from an apply link."""
    parts = urllib.parse.urlsplit(url)
    query = [(k, v) for k, v in urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
             if not k.lower().startswith("utm_") and k.lower() not in ("ref", "source", "s")]
    fragment = re.sub(r"(?i)&(utm_\w+|ref|source)=[^&]*", "", parts.fragment)   # "#jobs&utm_source=..."
    return urllib.parse.urlunsplit(parts._replace(query=urllib.parse.urlencode(query), fragment=fragment))


def _remote(*texts):
    return any(re.search(r"(?i)\bremote\b", t or "") for t in texts)


def _iso(day):
    return day.isoformat() if day else None


def _job(source, feed, source_id, company, title, locations, url, description="", posted=None,
         deadline=None, level=None, category=None, remote=False):
    locations = [" ".join(str(l).split()) for l in locations if l and str(l).strip()]
    return {"source": source, "feed": feed, "source_id": str(source_id), "company": company.strip(),
            "title": " ".join(title.split()), "locations": locations[:30],
            "remote": bool(remote) or _remote(*locations), "url": https(url),
            "description": strip_html(description) if description else "",
            "posted_date": _iso(posted), "deadline": _iso(deadline), "level": level,
            "category": category}


# ---------------------------------------------------------------------------
# Company job boards: Greenhouse and Lever
# ---------------------------------------------------------------------------

def same_company(a, b):
    ka, kb = company_key(a), company_key(b)
    return bool(ka and kb) and (ka == kb or ka.replace(" ", "") == kb.replace(" ", "")
                                or ka.startswith(kb + " ") or kb.startswith(ka + " "))


def slug_candidates(name):
    key = company_key(name)
    return list(dict.fromkeys(s for s in (key.replace(" ", ""), key.replace(" ", "-")) if s))


def discover_board(name, fetch=http_get):
    """('greenhouse' | 'lever', slug) for a company, or (None, None).

    Greenhouse boards say whose they are, so the name must match. Lever boards don't,
    so only the exact name ("cargurus") counts there."""
    candidates = slug_candidates(name)
    for slug in candidates:
        status, board = _json(fetch, GREENHOUSE.format(slug=slug))
        if status == 200 and board and same_company(board.get("name") or "", name):
            return "greenhouse", slug
    if candidates:
        slug = candidates[0]
        status, posts = _json(fetch, LEVER.format(slug=slug) + "&limit=1")
        if status == 200 and isinstance(posts, list):
            return "lever", slug
    return None, None


def _date_from(value):
    """ISO text or epoch milliseconds -> date."""
    if value in (None, ""):
        return None
    try:
        if isinstance(value, (int, float)) or str(value).isdigit():
            return datetime.fromtimestamp(int(value) / 1000, ZoneInfo(TIMEZONE)).date()
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).date()
    except (ValueError, OSError):
        return None


def greenhouse_jobs(slug, company, fetch=http_get):
    """Student roles on a Greenhouse board. Returns (jobs, ok)."""
    status, data = _json(fetch, GREENHOUSE.format(slug=slug) + "/jobs?content=true")
    if status != 200 or not isinstance(data, dict):
        return [], False
    jobs = []
    for j in data.get("jobs") or []:
        title = j.get("title") or ""
        kind = " ".join(str(m.get("value") or "") for m in j.get("metadata") or []
                        if "type" in str(m.get("name", "")).lower())
        level = level_of(title, kind)
        if not level:
            continue
        location = (j.get("location") or {}).get("name") or ""
        jobs.append(_job("greenhouse", f"greenhouse:{slug}", j.get("id"), j.get("company_name") or company,
                         title, re.split(r"\s*;\s*|\s+or\s+", location), j.get("absolute_url"),
                         j.get("content"), _date_from(j.get("first_published") or j.get("updated_at")),
                         _date_from(j.get("application_deadline")), level))
    return jobs, True


def lever_jobs(slug, company, fetch=http_get):
    """Student roles on a Lever board. Returns (jobs, ok)."""
    status, data = _json(fetch, LEVER.format(slug=slug))
    if status != 200 or not isinstance(data, list):
        return [], False
    jobs = []
    for p in data:
        title = p.get("text") or ""
        cats = p.get("categories") or {}
        level = level_of(title, cats.get("commitment") or "")
        if not level:
            continue
        locations = cats.get("allLocations") or [cats.get("location") or ""]
        text = "\n".join(x for x in [p.get("descriptionPlain") or ""] +
                         [f"{l.get('text')}: {strip_html(l.get('content'))}" for l in p.get("lists") or []]
                         + [p.get("additionalPlain") or ""] if x)
        jobs.append(_job("lever", f"lever:{slug}", p.get("id"), company, title, locations,
                         p.get("hostedUrl"), text, _date_from(p.get("createdAt")), None, level,
                         cats.get("team"), remote=p.get("workplaceType") == "remote"))
    return jobs, True


# ---------------------------------------------------------------------------
# Community lists on GitHub (README tables)
# ---------------------------------------------------------------------------

COLUMNS = {"company": ("company",), "title": ("role", "position", "title"), "location": ("location",),
           "apply": ("application", "apply", "link", "posting"), "age": ("age", "date", "posted")}


def _columns(headers):
    found = {}
    for i, h in enumerate(_text(h).lower() for h in headers):
        for col, words in COLUMNS.items():
            if col not in found and any(w in h for w in words):
                found[col] = i
    return found if {"company", "title", "apply"} <= set(found) else None


def _posted(age, today):
    """'3d', '2w', '1mo', 'Dec 05' -> a date."""
    age = _text(age).lower()
    m = re.fullmatch(r"(\d+)\s*(d|w|mo|m|y)", age)
    if m:
        n, unit = int(m.group(1)), m.group(2)
        return today - timedelta(days=n * {"d": 1, "w": 7, "mo": 30, "m": 30, "y": 365}[unit])
    try:
        day = datetime.strptime(age.title(), "%b %d").date().replace(year=today.year)
        return day.replace(year=today.year - 1) if day > today else day
    except ValueError:
        return None


def _locations(cell):
    cell = re.sub(r"(?is)<summary>.*?</summary>", "", cell)
    return [p for p in (_text(x) for x in re.split(r"(?i)<\s*/?\s*br\s*/?>|\n", cell)) if p]


def _apply_link(cell):
    """The apply link (the company's own page, not a list's or tracker's), or None if
    the row is marked closed."""
    if "🔒" in cell:
        return None
    links = [h for h in re.findall(r'href="([^"]+)"', cell) + re.findall(r"\]\((https?://[^)\s]+)\)", cell)
             if https(html.unescape(h))]
    own = [h for h in links if "simplify.jobs" not in h and "imgur.com" not in h]
    link = (own or links or [None])[0]
    return _clean_url(https(html.unescape(link))) if link else None


def _tables(text):
    """Yield (section heading, header cells, row cells) for every table in a README."""
    lines, section, i = text.splitlines(), None, 0
    while i < len(lines):
        line = lines[i]
        if re.match(r"\s*#{2,3}\s", line):
            section = _text(line.lstrip("# "))
        elif "<table" in line:
            block = [line]
            while "</table>" not in block[-1] and i + 1 < len(lines):
                i += 1
                block.append(lines[i])
            block = "\n".join(block)
            headers = re.findall(r"(?is)<th[^>]*>(.*?)</th>", block)
            rows = [re.findall(r"(?is)<td[^>]*>(.*?)</td>", r) for r in re.findall(r"(?is)<tr>(.*?)</tr>", block)]
            yield section, headers, [r for r in rows if r]
        elif line.lstrip().startswith("|") and i + 1 < len(lines) and re.match(r"\s*\|[\s:|-]+\|\s*$", lines[i + 1]):
            split = lambda l: [c.strip() for c in l.strip().strip("|").split("|")]   # noqa: E731
            headers, rows, i = split(line), [], i + 2
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                rows.append(split(lines[i]))
                i += 1
            yield section, headers, rows
            continue
        i += 1


def parse_readme(text, name, today):
    """Open roles in a community list's README. Closed (🔒) rows are left out."""
    jobs = []
    for section, headers, rows in _tables(text):
        cols = _columns(headers)
        if not cols:
            continue
        category = re.sub(r"(?i)\s*internship roles?$", "", section or "").strip() \
            if section and re.search(r"(?i)roles?$", section) else None
        company = ""
        for cells in rows:
            if len(cells) <= max(cols.values()):
                continue
            name_cell = _text(cells[cols["company"]])
            company = company if "↳" in cells[cols["company"]] or not name_cell else name_cell
            title = _text(cells[cols["title"]])
            url = _apply_link(cells[cols["apply"]])
            if not (company and title and url):
                continue
            locations = _locations(cells[cols["location"]]) if "location" in cols else []
            posted = _posted(cells[cols["age"]], today) if "age" in cols else None
            jobs.append(_job("github", f"github:{name}", url, company, title, locations, url,
                             posted=posted, level=level_of(title) or "internship", category=category))
    return jobs


def github_jobs(name, url, today, fetch=http_get):
    status, body = fetch(url)
    if status != 200 or not body:
        return [], False
    return parse_readme(body.decode("utf-8", "replace"), name, today), True


# ---------------------------------------------------------------------------
# Adzuna (optional)
# ---------------------------------------------------------------------------

def adzuna_enabled():
    return USE_ADZUNA and bool(os.environ.get("ADZUNA_APP_ID")) and bool(os.environ.get("ADZUNA_APP_KEY"))


def adzuna_queries(profile):
    roles = (profile or {}).get("roles") or ["data analyst"]
    where = next(iter((profile or {}).get("locations") or []), "")
    return [(f"{r} intern", where) for r in roles][:ADZUNA_MAX_CALLS]


def adzuna_jobs(profile, fetch=http_get):
    """Student roles from Adzuna searches for your roles. Returns (jobs, ok)."""
    jobs, ok = [], True
    for what, where in adzuna_queries(profile):
        params = {"app_id": os.environ["ADZUNA_APP_ID"], "app_key": os.environ["ADZUNA_APP_KEY"],
                  "results_per_page": 50, "what": what, "content-type": "application/json"}
        if where:
            params["where"] = where.split(",")[0]
        status, data = _json(fetch, ADZUNA.format(country=ADZUNA_COUNTRY) + "?" + urllib.parse.urlencode(params))
        if status != 200 or not isinstance(data, dict):
            ok = False
            continue
        for r in data.get("results") or []:
            title = strip_html(r.get("title") or "", 200)
            level = level_of(title, r.get("contract_time") or "")
            company = (r.get("company") or {}).get("display_name") or ""
            if not level or not company:
                continue
            jobs.append(_job("adzuna", "adzuna", r.get("id"), company, title,
                             [(r.get("location") or {}).get("display_name") or ""], r.get("redirect_url"),
                             r.get("description"), _date_from(r.get("created")), None, level,
                             (r.get("category") or {}).get("label")))
    return jobs, ok


# ---------------------------------------------------------------------------
# Merging, and the daily refresh
# ---------------------------------------------------------------------------

def merge(jobs):
    """One listing per company + role, combining what every source said about it."""
    groups = {}
    for j in jobs:
        groups.setdefault(dedupe_key(j["company"], j["title"]), []).append(j)
    merged = {}
    for key, group in groups.items():
        group.sort(key=lambda j: (SOURCE_RANK.get(j["source"], 9), not j["description"], not j["url"]))
        best = group[0]
        dates = [j["posted_date"] for j in group if j["posted_date"]]
        deadlines = [j["deadline"] for j in group if j["deadline"]]
        merged[key] = {
            "dedupe_key": key, "company": best["company"], "title": best["title"],
            "locations": list(dict.fromkeys(l for j in group for l in j["locations"]))[:30],
            "remote": any(j["remote"] for j in group),
            "url": next((j["url"] for j in group if j["url"]), None),
            "description": next((j["description"] for j in group if j["description"]), "") or None,
            "level": "internship" if any(j["level"] == "internship" for j in group) else best["level"],
            "category": next((j["category"] for j in group if j["category"]), None),
            "source": best["source"], "feeds": sorted({j["feed"] for j in group}),
            "posted_date": min(dates) if dates else None, "deadline": min(deadlines) if deadlines else None,
        }
    return merged


def watch_list(companies, people, profile):
    """Companies whose boards to read: targets first, then by how many people you know there."""
    targets = list((profile or {}).get("target_companies") or TARGET_COMPANIES)
    counts = {}
    for p in people:
        if p.get("company_id"):
            counts[p["company_id"]] = counts.get(p["company_id"], 0) + 1
    by_people = [c["name"] for c in sorted(companies, key=lambda c: -counts.get(c["id"], 0))
                 if counts.get(c["id"])]
    names = []
    for name in targets + by_people:          # "Fidelity Investments" and "Fidelity" are one
        if company_key(name) and not any(same_company(name, n) for n in names):
            names.append(name)
    return names[:MAX_BOARD_COMPANIES]


def _override(name):
    for company, spec in JOB_BOARDS.items():
        if same_company(company, name) and ":" in spec:
            ats, slug = spec.split(":", 1)
            return ats.strip().lower(), slug.strip()
    return None


def refresh(db, today, profile=None, fetch=http_get, log=print):
    """Read every source, save the listings, close the ones that are gone. Returns stats."""
    companies = dbmod.load_companies(db)
    watch = watch_list(companies, dbmod.load_people(db), profile)

    # 1. Which job board each watched company uses (looked up once, rechecked monthly).
    boards = {b["company_key"]: b for b in dbmod.load_job_boards(db)}
    recheck = (today - timedelta(days=BOARD_RECHECK_DAYS)).isoformat()
    lookups, updates = [], []
    for name in watch:
        key, fixed = company_key(name), _override(name)
        if fixed:
            if (boards.get(key) or {}).get("slug") != fixed[1]:
                updates.append({"company_key": key, "company": name, "ats": fixed[0], "slug": fixed[1],
                                "checked_at": today.isoformat()})
        elif key not in boards or (not boards[key]["ats"] and boards[key]["checked_at"] < recheck):
            lookups.append(name)
    lookups = lookups[:BOARD_DISCOVERY_PER_RUN]
    with ThreadPoolExecutor(WORKERS) as pool:
        for name, (ats, slug) in zip(lookups, pool.map(lambda n: discover_board(n, fetch), lookups)):
            updates.append({"company_key": company_key(name), "company": name, "ats": ats, "slug": slug,
                            "checked_at": today.isoformat()})
    if updates:
        dbmod.save_job_boards(db, updates)
        boards.update({u["company_key"]: u for u in updates})
    watched = {company_key(n) for n in watch}
    found = [b for k, b in boards.items() if k in watched and b["ats"] in ("greenhouse", "lever")]
    log(f"  Job boards: {len(found)} of {len(watch)} watched companies "
        f"({len(lookups)} looked up today)")

    # 2. Read every source at once.
    tasks = [(f"{b['ats']}:{b['slug']}", (greenhouse_jobs if b["ats"] == "greenhouse" else lever_jobs),
              (b["slug"], b["company"], fetch)) for b in found]
    tasks += [(f"github:{name}", github_jobs, (name, url, today, fetch)) for name, url in INTERNSHIP_LISTS.items()]
    if adzuna_enabled():
        tasks.append(("adzuna", adzuna_jobs, (profile, fetch)))
    with ThreadPoolExecutor(WORKERS) as pool:
        results = list(pool.map(lambda t: (t[0],) + t[1](*t[2]), tasks))
    jobs = [j for _, got, _ in results for j in got]
    ok_feeds = {feed for feed, _, ok in results if ok}
    failed = sorted(feed for feed, _, ok in results if not ok)
    if failed:
        log(f"  Couldn't read {len(failed)} source(s): {', '.join(failed[:8])}"
            + (" ..." if len(failed) > 8 else "") + " (their listings stay as they were)")

    # 3. Save: one row per company + role. New ones keep today as first_seen.
    merged = merge(jobs)
    existing = {r["dedupe_key"]: r for r in dbmod.load_listing_keys(db)}
    company_ids = {company_key(c["name"]): c["id"] for c in companies}
    rows, new = [], 0
    for key, m in merged.items():
        old = existing.get(key)
        new += old is None
        rows.append({**m, "company_id": company_ids.get(company_key(m["company"])),
                     "first_seen": old["first_seen"] if old else today.isoformat(),
                     "last_seen": today.isoformat(), "closed_at": None})
    dbmod.upsert_listings(db, rows)

    # 4. Close what's gone (only if every source that had it was read today), or stale.
    stale = (today - timedelta(days=LISTING_STALE_DAYS)).isoformat()
    gone = [r["id"] for key, r in existing.items()
            if key not in merged and not r["closed_at"]
            and ((r["feeds"] and set(r["feeds"]) <= ok_feeds) or r["last_seen"] < stale)]
    dbmod.close_listings(db, gone, today.isoformat())

    stats = {"sources": len(tasks), "failed": failed, "found": len(jobs), "listings": len(merged),
             "new": new, "closed": len(gone), "boards": len(found), "watched": len(watch)}
    log(f"  Listings: {len(merged):,} open ({new:,} new, {len(gone):,} closed) "
        f"from {len(tasks) - len(failed)} of {len(tasks)} sources")
    return stats
