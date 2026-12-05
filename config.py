"""Settings you might want to change, kept in one place."""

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
WARMTH_BANDS = [
    ("hot", 75, "#ff6b35"),      # orange/red, glows in the graph
    ("warm", 55, "#ffc53d"),     # yellow
    ("cooling", 35, "#52c41a"),  # green
    ("cold", 15, "#4096ff"),     # blue
    ("frozen", 0, "#8c8c8c"),    # gray
]

# Industries Claude picks from when a new company appears.
INDUSTRIES = ["Sports", "Data & Analytics", "AI", "Finance", "Tech", "Consulting",
              "Healthcare", "Education", "Media", "Retail", "Government", "Other"]

# --- LOG A CHAT: automatic follow-up tasks ---
# Claude writes the thank-you and follow-up messages and spots your promises.
CHAT_MODEL = "claude-haiku-5-5"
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
# Claude Haiku 5.5 prices (dollars per million tokens), for the backfill cost estimate.
PRICE_INPUT_PER_M = 0.10
PRICE_OUTPUT_PER_M = 0.50
