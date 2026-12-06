"""Warmth score: how "warm" a relationship is right now, from 0 (frozen) to 100 (hot).

Pure functions, no database: give it a person and their interactions and it does
the math. Pass `as_of` to see what the score was on a past date (the Brain page's
time-travel slider uses this).
"""

import math
from datetime import date, timedelta

from config import WARMTH_BANDS, WARMTH_HALF_LIFE_DAYS, WARMTH_WEIGHTS, WARMTH_WINDOW_DAYS

# They reached out to you...
INBOUND = {"email_in", "linkedin_message", "application_update"}
# ...or you reached out / met in person.
OUTBOUND = {"reply_sent", "coffee_chat", "call", "event", "connection", "other"}


def _as_date(value):
    return value if isinstance(value, date) else date.fromisoformat(value)


def last_contact(person, interactions, as_of=None):
    """Most recent contact date: the later of last_contact_date and any interaction."""
    dates = [_as_date(i["date"]) for i in interactions]
    if person.get("last_contact_date"):
        dates.append(_as_date(person["last_contact_date"]))
    if as_of:
        dates = [d for d in dates if d <= as_of]
    return max(dates) if dates else None


def warmth_score(person, interactions, as_of):
    """0-100. `interactions` are this person's interactions (dicts with type and date)."""
    past = [i for i in interactions if _as_date(i["date"]) <= as_of]
    window_start = as_of - timedelta(days=WARMTH_WINDOW_DAYS)
    recent = [i for i in past if _as_date(i["date"]) >= window_start]

    last = last_contact(person, past, as_of)
    # Someone added before this date has no contact yet "as of" then.
    recency = 0.5 ** ((as_of - last).days / WARMTH_HALF_LIFE_DAYS) if last else 0.0
    frequency = 1 - math.exp(-len(recent) / 3)
    importance = ((person.get("importance") or 1) - 1) / 2
    types = {i["type"] for i in recent}
    two_way = 1.0 if (types & INBOUND and types & OUTBOUND) or types & {"coffee_chat", "call"} else 0.0

    w = WARMTH_WEIGHTS
    total = (w["recency"] * recency + w["frequency"] * frequency
             + w["importance"] * importance + w["two_way"] * two_way)
    return round(100 * total)


def warmth_band(score):
    """Score -> (band name, hex color), e.g. 82 -> ('hot', '#ff7a45')."""
    for name, minimum, color in WARMTH_BANDS:
        if score >= minimum:
            return name, color
    return WARMTH_BANDS[-1][0], WARMTH_BANDS[-1][2]


def group_by_person(interactions):
    """[interaction, ...] -> {person_id: [interaction, ...]}."""
    grouped = {}
    for i in interactions:
        if i.get("person_id"):
            grouped.setdefault(i["person_id"], []).append(i)
    return grouped


def score_people(people, interactions, as_of):
    """Add warmth, warmth_band, warmth_color and interactions_90d to each person dict."""
    by_person = group_by_person(interactions)
    window_start = as_of - timedelta(days=WARMTH_WINDOW_DAYS)
    for p in people:
        mine = by_person.get(p["id"], [])
        p["warmth"] = warmth_score(p, mine, as_of)
        p["warmth_band"], p["warmth_color"] = warmth_band(p["warmth"])
        p["interactions_90d"] = sum(1 for i in mine if window_start <= _as_date(i["date"]) <= as_of)
    return people
