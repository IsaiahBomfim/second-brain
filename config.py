"""Settings you might want to change, kept in one place. (Colors and fonts: design.py.)"""

import design as _design

# The app's name, as people see it: page titles, the login screen, the email, pushes.
APP_NAME = "Brewed"
APP_TAGLINE = "Keep your network warm."
APP_EMOJI = "☕"

# Gmail permissions the app asks for. readonly = read mail, send = send the briefing.
# If you change these, re-run auth_setup.py to get a new refresh token.
SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.send",
]

# Each source is just a name plus a Gmail search query (same syntax as the Gmail
# search bar). Add a new dict here to pull in another source later.
# newer_than:2d (not 1d) on purpose: GitHub's scheduler can start a run late, and a
# 1-day window could then miss emails. Overlap is free, since already-seen emails
# are skipped before Claude sees them.
# Job-application emails: applicant-tracking systems, plus subjects about applications.
# (Plain search terms, no time window: the source below and the backfill add their own.)
APPLICATIONS_QUERY = (
    "{from:(myworkday.com OR myworkdayjobs.com OR greenhouse.io OR greenhouse-mail.io "
    "OR lever.co OR ashbyhq.com OR icims.com OR smartrecruiters.com OR joinhandshake.com "
    "OR hirevue.com OR hackerrank.com OR codesignal.com) "
    'subject:("your application" OR "application received" OR "thank you for applying" '
    'OR "thanks for applying" OR "application status" OR "application update" OR interview '
    'OR assessment OR "next steps" OR "offer letter" OR "job offer")}'
)

SOURCES = [
    {"name": "linkedin", "query": "from:linkedin.com newer_than:2d"},
    {"name": "school", "query": "label:School newer_than:2d"},
    # LinkedIn and School emails are already covered above (and still checked for
    # application updates), so they're left out here. Promotions are mostly ads.
    {"name": "applications",
     "query": f"newer_than:2d -from:linkedin.com -label:School -category:promotions {APPLICATIONS_QUERY}"},
]

# Safety cap so one noisy day can't blow up the Claude bill later.
MAX_MESSAGES_PER_SOURCE = 50

# Email bodies get cut to this many characters (newsletters can be huge).
MAX_BODY_CHARS = 4000

# --- Claude triage ---
# Claude Haiku 5.5: the small, cheap model ($0.10 per million input tokens).
TRIAGE_MODEL = "claude-haiku-5-5"
# How many emails go to Claude in one request.
TRIAGE_BATCH_SIZE = 10
# Your timezone, used to tell Claude what "today" is so it can resolve "by Friday".
TIMEZONE = "America/New_York"

# Direct LinkedIn messages from people at these companies are always high priority.
TARGET_COMPANIES = ["WHOOP", "CarGurus", "Fidelity", "NVIDIA", "Rapid7"]
# ...and so are messages from people working in these fields.
TARGET_FIELDS = ["data", "analytics", "AI", "sports"]

# --- Keeping connections warm ---
# People with importance >= this (1-3) show up in "reconnect" when they go quiet.
COLD_MIN_IMPORTANCE = 2
# ...after this many days with no contact.
COLD_AFTER_DAYS = 30
# Show at most this many people per briefing, and don't repeat a person within
# this many days, so the briefing stays short.
RECONNECT_MAX = 3
RECONNECT_REPEAT_DAYS = 7

# Today's weekly networking goal: coffee chats, calls and events logged this week
# (Monday to Sunday). You can change it in Settings; this is the starting value.
WEEKLY_CHAT_GOAL = 3

# --- Warmth score (0-100 per person) ---
# score = 100 * sum(weight * factor), where each factor is between 0 and 1:
#   recency    halves every WARMTH_HALF_LIFE_DAYS since the last contact
#   frequency  interactions in the last 90 days (3 is about 63% of full credit)
#   importance 1 -> 0, 2 -> 0.5, 3 -> 1
#   two_way    1 if they reached out AND you did (or you met) in the last 90 days
WARMTH_WEIGHTS = {"recency": 0.55, "frequency": 0.20, "importance": 0.10, "two_way": 0.15}
WARMTH_HALF_LIFE_DAYS = 20
WARMTH_WINDOW_DAYS = 90
# Bands, checked from the top: a score >= the number gets that band.
# Colors come from design.py (WARMTH), so the whole app stays on one palette.
WARMTH_BANDS = [
    ("hot", 75, _design.WARMTH["hot"]),          # orange, glows in the graph
    ("warm", 55, _design.WARMTH["warm"]),        # yellow
    ("cooling", 35, _design.WARMTH["cooling"]),  # green
    ("cold", 15, _design.WARMTH["cold"]),        # blue
    ("frozen", 0, _design.WARMTH["frozen"]),     # gray
]

# Industries Claude picks from when a new company appears.
INDUSTRIES = ["Sports", "Data & Analytics", "AI", "Finance", "Tech", "Consulting",
              "Healthcare", "Education", "Media", "Retail", "Government", "Other"]

# --- LOG A CHAT: automatic follow-up tasks ---
# Claude writes the thank-you and follow-up messages and spots your promises.
CHAT_MODEL = "claude-haiku-5-5"

# --- Internship finder: your profile ---
# Claude reads an uploaded resume PDF (one small request, about a cent) to pre-fill
# your skills and experience. You review everything before it's saved.
RESUME_MODEL = "claude-haiku-5-5"
RESUME_MAX_MB = 5

# --- Internship finder: where listings come from (refreshed every morning) ---
# Only public, allowed sources: company job boards on Greenhouse and Lever (their public
# APIs), community-kept internship lists on GitHub, and optionally Adzuna. Never
# LinkedIn, Indeed or Handshake.
#
# Community lists: public README tables, read once a day. Add or remove freely.
INTERNSHIP_LISTS = {
    "Simplify": "https://raw.githubusercontent.com/SimplifyJobs/Summer2027-Internships/dev/README.md",
    "vanshb03": "https://raw.githubusercontent.com/vanshb03/Summer2027-Internships/main/README.md",
    "SpeedyApply": "https://raw.githubusercontent.com/speedyapply/2027-SWE-College-Jobs/main/README.md",
}
# Company job boards: your target companies (from your profile) come first, then the
# companies in your People list with the most people. Brewed finds each company's board
# by trying its name on Greenhouse and Lever. If it guesses wrong or misses one, set it
# here: {"WHOOP": "lever:whoop", "CarGurus": "greenhouse:cargurus"}.
JOB_BOARDS = {}
MAX_BOARD_COMPANIES = 150     # companies watched at most
BOARD_DISCOVERY_PER_RUN = 60  # new companies looked up per morning (the rest follow)
BOARD_RECHECK_DAYS = 30       # look again for a board that wasn't found after this long
LISTING_STALE_DAYS = 14       # a listing no source has shown for this long counts as closed
# Adzuna job search API (free tier): off unless you turn it on here AND add the
# ADZUNA_APP_ID and ADZUNA_APP_KEY secrets (developer.adzuna.com).
USE_ADZUNA = False
ADZUNA_COUNTRY = "us"
ADZUNA_MAX_CALLS = 5          # searches per morning (your roles, as internships)

# --- Internship finder: matching listings to your profile ---
# First a free filter (your roles, internship vs entry level, your locations, your class
# year), then Claude scores the best MATCH_TOP_N of what's left from 0 to 100 with a
# one-line reason. Scores are saved: a listing is only scored again when your profile
# changes. The morning run scores up to MATCH_AUTO_MAX new ones by itself; anything
# bigger (the first run, or after you edit your profile) waits for you to OK the
# estimated cost in Settings or with `python main.py --match`.
MATCH_MODEL = "claude-haiku-5-5"
MATCH_TOP_N = 50
# The free filter keeps close role matches (the title says the role or a synonym). Only
# when fewer than this many pass does it add looser ones (a related word in the title).
MATCH_MIN_CANDIDATES = 50
MATCH_BATCH_SIZE = 10         # listings per Claude request
MATCH_AUTO_MAX = 15
# Knowing people at a company moves its listings up: 1 point per 10 warmth of your
# warmest connection there (at least 1), +1 for each other warm or hot one, up to this.
# (Claude's scores are 0-100, so 12 is enough to lift a listing past similar ones.)
NETWORK_BOOST_MAX = 12
# The briefing's TOP MATCHES: at most this many, only listings that are new (first seen
# in the last BRIEFING_MATCH_NEW_DAYS days), scored at least BRIEFING_MATCH_MIN_SCORE,
# not saved or dismissed, and not in an earlier briefing. No strong new ones, no section.
BRIEFING_MATCHES_MAX = 3
BRIEFING_MATCH_MIN_SCORE = 80
BRIEFING_MATCH_NEW_DAYS = 2
# "Send thank-you to <Name>": due this many days after the chat (high priority).
THANK_YOU_DUE_DAYS = 1
# "Follow up with <Name>": due this many days after the chat (4 weeks).
FOLLOW_UP_DUE_DAYS = 28
# Things you promised ("send trade dashboard") with no date in your notes are due in this many days.
PROMISE_DUE_DAYS = 3

# --- Job applications ---
# An application with no news for this many days is marked "ghosted".
GHOSTED_AFTER_DAYS = 30
# "Waiting" on the Applications page: still "applied" with no update for this many days.
WAITING_DAYS = 14
# --backfill-applications reads at most this many emails.
BACKFILL_MAX_EMAILS = 300
# Claude Haiku 5.5 prices (dollars per million tokens), for cost estimates (backfill, matching).
PRICE_INPUT_PER_M = 0.10
PRICE_OUTPUT_PER_M = 0.50

# --- Brain graph: node sizes ---
# A size of 1.0 is a normal dot (it's the dot's radius, so 2.0 looks twice as wide).
# People:  size = BASE × importance factor × warmth factor
#   e.g. a hot importance-3 contact: 1.0 × 2.2 × 1.4 ≈ 3.1 (the biggest dots)
#        a frozen importance-1 one:  1.0 × 1.0 × 0.8 = 0.8 (small)
BRAIN_PERSON_BASE = 1.0
BRAIN_IMPORTANCE_FACTOR = {1: 1.0, 2: 1.5, 3: 2.2}
BRAIN_WARMTH_FACTOR = (0.8, 1.4)          # warmth 0 -> 0.8, warmth 100 -> 1.4 (straight line between)
# Everything else (companies, topics, schools...): by how many links it has,
# 1 + BRAIN_HUB_PER_LINK × √links, never bigger than BRAIN_HUB_MAX, which stays below
# your smallest key contact (1.0 × 2.2 × 0.8 = 1.76) so hubs never outsize them.
BRAIN_HUB_PER_LINK = 0.12
BRAIN_HUB_MAX = 1.7
# Hard limits for every dot, so nothing is tiny or huge.
BRAIN_SIZE_MIN = 0.7
BRAIN_SIZE_MAX = 3.2

# --- Brain graph: topics (Claude tags each person with 1-3 topics) ---
# People per Claude request, and how many requests run at once.
TOPICS_BATCH_SIZE = 40
TOPICS_PARALLEL = 4
# The morning run tags at most this many people (new or changed); the rest wait for
# the next morning. `python main.py --topics` does everyone at once.
TOPICS_MAX_PER_RUN = 400

# --- Morning run: delivery and privacy (part g) ---
# Email the briefing every morning? The app's Today page and the phone push work
# either way. Set to False to stop the email.
EMAIL_BRIEFING = True
# Phone pushes go to this ntfy server, on the topic in the NTFY_TOPIC secret.
NTFY_SERVER = "https://ntfy.sh"
# Full email text is erased from Supabase after this many days (summaries, tasks,
# people and applications are kept). Triage only needs it on the first day.
RAW_TEXT_KEEP_DAYS = 30
