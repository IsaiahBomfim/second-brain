"""BRAIN: your network as an Obsidian-style graph (no hub-and-spoke around "Me").

Pure functions, no Streamlit and no database. Two steps, so filters and time travel
don't re-shuffle the layout:

1. build_structure(): every node and link. Only changes when your data changes
   (or you toggle "Me"), so the graph keeps its shape.
2. style(): colors and which nodes are faded, for the current color mode, filters
   and time-travel date. Cheap, runs on every click.

Node ids:  me · p12 person · c3 company · t5 topic · s:bentley school ·
           a7 application · e9 event · n4 note
Links:  person-company, person-person (same company, same event, 2+ shared topics),
        person-topic, person-school, application-company, note-person/company/application,
        event-person, and "me"-person (only when "Me" is shown).
"""

import hashlib
import json
import re
from datetime import date, timedelta
from itertools import combinations

import config
from applications import ACTIVE
from warmth import score_people

KINDS = {"person": "People", "company": "Companies", "topic": "Topics", "school": "Schools",
         "application": "Applications", "event": "Events", "note": "Notes"}

# "Type" color mode: one color per kind (Obsidian-like).
TYPE_COLORS = {"me": "#ffffff", "person": "#e9c46a", "company": "#6abf69", "topic": "#a882ff",
               "school": "#56b6c2", "application": "#e78a6f", "event": "#7aa2f7", "note": "#8b8b8b"}
# "Warmth" color mode: people by warmth; everything else muted so people stand out.
MUTED_COLORS = {"me": "#ffffff", "company": "#5c6370", "topic": "#6c6385", "school": "#56707a",
                "application": "#7a6a60", "event": "#5a6a85", "note": "#4a4d55"}
COLOR_MODES = {"warmth": "Warmth", "type": "Type"}

CHAT_TYPES = {"coffee_chat", "call", "event"}
EVENT_LEAD_DAYS = 30        # an event "exists" from 30 days before it happens
RECENT_DAYS = 90            # "Me" links to people you've talked to in this many days


def _day(value):
    """'2026-11-03', '2026-11-03T14:00:00+00:00' or a date -> date (None stays None)."""
    if not value:
        return None
    return value if isinstance(value, date) else date.fromisoformat(str(value)[:10])


def _short(text, n=48):
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[:n - 1] + "…"


def school_of(email):
    """'jsmith@falcon.bentley.edu' -> ('bentley', 'Bentley'); non-.edu -> None."""
    m = re.search(r"@(?:[\w-]+\.)*([\w-]+)\.edu$", (email or "").strip().lower())
    return (m.group(1), m.group(1).replace("-", " ").title()) if m else None


def first_seen(person, interactions):
    """When this person entered your network: their first interaction, else when added."""
    dates = [_day(i["date"]) for i in interactions] + [_day(person.get("created_at"))]
    dates = [d for d in dates if d]
    return min(dates) if dates else None


def earliest_date(people, interactions, applications, today):
    """The earliest date worth time-travelling to."""
    dates = [_day(i["date"]) for i in interactions] + [_day(a.get("applied_date")) for a in applications] \
        + [_day(p.get("created_at")) for p in people]
    return min([d for d in dates if d] + [today])


def reach_out(people, n=5):
    """The top n people to contact: importance × coldness (100 - warmth)."""
    return sorted(people, key=lambda p: (-(p.get("importance") or 1) * (100 - p["warmth"]), p["warmth"]))[:n]


def _chain(ids):
    """Link a group as a chain (a-b, b-c, ...) instead of every pair: it still pulls
    the group together, but 50 people at one company make 49 links, not 1,225."""
    ids = sorted(set(ids), key=str)
    return list(zip(ids, ids[1:]))


def build_structure(people, companies, interactions, applications, notes, events, today, *,
                    topics=(), person_topics=(), show_me=False):
    """Every node and link. Returns {"nodes", "links", "version", "info"}:
    nodes: [[id, kind, label], ...]   links: [[index, index], ...] (compact for the browser)
    info:  {id: {"kind", "ref", "born"}} for the page (ref = the database row).
    """
    by_person = {}
    for i in interactions:
        if i.get("person_id"):
            by_person.setdefault(i["person_id"], []).append(i)
    company_by_id = {c["id"]: c for c in companies}
    info, edges = {}, set()

    def node(nid, kind, label, ref=None, born=None):
        info[nid] = {"kind": kind, "label": label, "ref": ref, "born": born}

    def link(a, b):
        if a != b:
            edges.add((a, b) if a < b else (b, a))

    # People, their companies and schools
    by_company, by_school = {}, {}
    for p in people:
        pid = f"p{p['id']}"
        node(pid, "person", p["name"], p, first_seen(p, by_person.get(p["id"], [])))
        if p.get("company_id") in company_by_id:
            by_company.setdefault(p["company_id"], []).append(pid)
            link(pid, f"c{p['company_id']}")
        school = school_of(p.get("email"))
        if school:
            by_school.setdefault(school, []).append(pid)
            link(pid, f"s:{school[0]}")
    for members in by_company.values():          # same company
        for a, b in _chain(members):
            link(a, b)
    for (key, name), members in by_school.items():
        node(f"s:{key}", "school", name, None, None)

    # Met at the same event: event/coffee-chat interactions on the same day with the same summary
    gatherings = {}
    for i in interactions:
        if i["type"] == "event" and i.get("person_id"):
            gatherings.setdefault((i["date"], (i.get("summary") or "").strip().lower()), []).append(f"p{i['person_id']}")
    for members in gatherings.values():
        for a, b in _chain(members):
            link(a, b)

    # Topics (filled in by Claude; see topics.py)
    topics_by_person = {}
    for t in topics:
        node(f"t{t['id']}", "topic", t["name"], t, None)
    for pt in person_topics:
        if f"p{pt['person_id']}" in info and f"t{pt['topic_id']}" in info:
            link(f"p{pt['person_id']}", f"t{pt['topic_id']}")
            topics_by_person.setdefault(pt["person_id"], set()).add(pt["topic_id"])
    shared = {}                                   # people sharing 2+ topics
    for pid, tids in topics_by_person.items():
        for pair in combinations(sorted(tids), 2):
            shared.setdefault(pair, []).append(f"p{pid}")
    for members in shared.values():
        for a, b in _chain(members):
            link(a, b)

    # Applications
    for a in applications:
        aid = f"a{a['id']}"
        company = (company_by_id.get(a.get("company_id")) or {}).get("name") or ""
        node(aid, "application", _short(f"{company} · {a['role']}"), a, _day(a.get("applied_date")))
        if a.get("company_id") in company_by_id:
            link(aid, f"c{a['company_id']}")

    # Companies: anything linked, plus target companies (your goals)
    linked = {x for e in edges for x in e}
    for c in companies:
        if f"c{c['id']}" in linked or c.get("is_target"):
            node(f"c{c['id']}", "company", c["name"], c, _day(c.get("created_at")))

    # Events with the person they're with
    for e in events:
        due = _day(e.get("due"))
        eid = f"e{e['id']}"
        node(eid, "event", _short(e.get("title")), e, due - timedelta(days=EVENT_LEAD_DAYS) if due else None)
        if e.get("person_id"):
            link(eid, f"p{e['person_id']}")

    # Notes, on whatever they're about
    for n in notes:
        about = next((f"{prefix}{n[col]}" for prefix, col in
                      (("a", "application_id"), ("p", "person_id"), ("c", "company_id"))
                      if n.get(col) and f"{prefix}{n[col]}" in info), None)
        if about:
            node(f"n{n['id']}", "note", _short(n.get("text"), 40), n, _day(n.get("created_at")))
            link(f"n{n['id']}", about)

    # "Me", linked only to people you've talked to recently (off by default)
    if show_me:
        node("me", "me", "Me", None, None)
        since = today - timedelta(days=RECENT_DAYS)
        for pid, mine in by_person.items():
            if any(_day(i["date"]) >= since for i in mine):
                link("me", f"p{pid}")

    edges = {e for e in edges if e[0] in info and e[1] in info}
    # Schools and topics exist from when their first person appeared.
    for a, b in edges:
        for x, y in ((a, b), (b, a)):
            if info[x]["kind"] in ("school", "topic") and info[y]["kind"] == "person" and info[y]["born"]:
                info[x]["born"] = min(filter(None, (info[x]["born"], info[y]["born"])))

    ids = sorted(info, key=lambda x: (x != "me", x))
    index = {nid: k for k, nid in enumerate(ids)}
    nodes = [[nid, info[nid]["kind"], info[nid]["label"]] for nid in ids]
    links = sorted([index[a], index[b]] for a, b in edges)
    version = hashlib.md5(json.dumps([nodes, links]).encode()).hexdigest()[:12]
    return {"nodes": nodes, "links": links, "version": version, "info": info}


def neighbors(structure):
    """{id: set of neighbor ids}."""
    ids = [n[0] for n in structure["nodes"]]
    out = {i: set() for i in ids}
    for a, b in structure["links"]:
        out[ids[a]].add(ids[b])
        out[ids[b]].add(ids[a])
    return out


def person_size(importance, warmth):
    """Dot size for a person: base × importance factor × warmth factor (see config.py)."""
    imp = config.BRAIN_IMPORTANCE_FACTOR.get(int(importance or 1), 1.0)
    lo, hi = config.BRAIN_WARMTH_FACTOR
    warm = lo + (hi - lo) * max(0, min(100, warmth or 0)) / 100
    return _clamp(config.BRAIN_PERSON_BASE * imp * warm)


def hub_size(links):
    """Dot size for a company, topic, school...: by how connected it is, capped below
    your key contacts."""
    return _clamp(min(1 + config.BRAIN_HUB_PER_LINK * links ** 0.5, config.BRAIN_HUB_MAX))


def _clamp(size):
    return round(max(config.BRAIN_SIZE_MIN, min(config.BRAIN_SIZE_MAX, size)), 3)


def sizes(structure, people_then):
    """A size per node (1.0 = a normal dot). People by importance and warmth as of the
    time-travel date; everything else by its number of links."""
    scored = {f"p{p['id']}": p for p in people_then}
    degree = [0] * len(structure["nodes"])
    for a, b in structure["links"]:
        degree[a] += 1
        degree[b] += 1
    out = []
    for k, (nid, kind, _) in enumerate(structure["nodes"]):
        if kind == "person":
            p = scored.get(nid) or structure["info"][nid]["ref"] or {}
            out.append(person_size(p.get("importance"), p.get("warmth", 0)))
        elif kind == "me":
            out.append(_clamp(2.0))
        else:
            out.append(hub_size(degree[k]))
    return out


def style(structure, people_then, as_of, *, mode="warmth", kinds=tuple(KINDS), warmth_range=(0, 100),
          company_ids=()):
    """Colors, sizes and faded nodes for the current view. Filters FADE nodes (the
    layout stays put). Returns {"colors": [hex per node], "sizes": [size per node],
    "faded": [index, ...]}.

    people_then: people scored as of `as_of` (warmth_band, warmth_color, warmth).
    """
    info = structure["info"]
    scored = {f"p{p['id']}": p for p in people_then}
    lo, hi = warmth_range
    allowed = None
    if company_ids:
        nbrs = neighbors(structure)
        allowed = {f"c{c}" for c in company_ids}
        allowed |= {x for c in list(allowed) for x in nbrs.get(c, ())}
        allowed |= {x for p in list(allowed) if info.get(p, {}).get("kind") == "person"
                    for x in nbrs.get(p, ()) if info[x]["kind"] in ("event", "note")}

    colors, faded = [], []
    for k, (nid, kind, _) in enumerate(structure["nodes"]):
        p = scored.get(nid)
        if mode == "type" or kind not in ("person",):
            color = (TYPE_COLORS if mode == "type" else MUTED_COLORS)[kind]
        else:
            color = p["warmth_color"] if p else MUTED_COLORS["note"]
        colors.append(color)
        born = info[nid]["born"]
        hidden = (
            (kind != "me" and kind not in kinds)
            or (born is not None and born > as_of)
            or (kind == "person" and (not p or not lo <= p["warmth"] <= hi))
            or (allowed is not None and kind != "me" and nid not in allowed)
        )
        if hidden:
            faded.append(k)
    return {"colors": colors, "sizes": sizes(structure, people_then), "faded": faded}


def search(structure, text):
    """Ids of nodes whose label contains every word of `text`, people first."""
    words = text.lower().split()
    if not words:
        return []
    hits = [(n[1] != "person", n[0]) for n in structure["nodes"]
            if all(w in n[2].lower() for w in words)]
    return [nid for _, nid in sorted(hits)]


def people_as_of(people, interactions, as_of):
    """People who existed on `as_of`, with warmth scored as of then."""
    interactions = [i for i in interactions if _day(i["date"]) <= as_of]
    by_person = {}
    for i in interactions:
        if i.get("person_id"):
            by_person.setdefault(i["person_id"], []).append(i)
    then = [dict(p) for p in people
            if (first_seen(p, by_person.get(p["id"], [])) or as_of) <= as_of]
    return score_people(then, interactions, as_of)


def stats(people_then, applications, interactions, as_of):
    """Numbers for the stats bar, as of `as_of`."""
    warm = sum(p["warmth_band"] in ("hot", "warm") for p in people_then)
    cold = sum(p["warmth_band"] in ("cold", "frozen") for p in people_then)
    active = sum(1 for a in applications if a["status"] in ACTIVE
                 and (_day(a.get("applied_date")) or as_of) <= as_of)
    month_start = as_of.replace(day=1)
    chats = sum(1 for i in interactions
                if i["type"] in CHAT_TYPES and month_start <= _day(i["date"]) <= as_of)
    return {"people": len(people_then), "warm": warm, "cold": cold, "active_apps": active, "chats": chats}
