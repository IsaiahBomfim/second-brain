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
SOURCES = [
    {"name": "linkedin", "query": "from:linkedin.com newer_than:2d"},
    {"name": "school", "query": "label:School newer_than:2d"},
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
