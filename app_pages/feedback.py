"""FEEDBACK: what people sent with the 💬 Feedback button, newest first. Owner only.

app.py only lists this page for the owner (the sidebar links to it); the check below
is a second lock. Feedback is real data, so it stays hidden in demo mode.
"""

from collections import Counter
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import streamlit as st

from briefing import fmt_time
from config import TIMEZONE
from webapp import access, cards, data, layout

SECTIONS = [("good", "green", "What's good"), ("confusing", "orange", "What's confusing"),
            ("other", "gray", "Anything else")]

cards.page_header("Feedback")
if not access.is_owner():
    st.error("Feedback is only for the app's owner.")
    st.stop()
if data.is_demo():
    st.info("Feedback is real data, so it's hidden in demo mode. Turn demo mode off in the "
            "sidebar to read it.", icon=":material/science:")
    st.stop()

try:
    rows = data.feedback_list()
except Exception as exc:
    st.error(f"Couldn't load feedback: {exc}. If the feedback table is missing, re-run schema.sql "
             "in Supabase.")
    st.stop()

if not rows:
    st.info("No feedback yet. Share the app's link (with `OPEN_DEMO = true` in the secrets, or "
            "testers in `VIEWER_EMAILS`): everyone gets a 💬 Feedback button in the bottom-right "
            "corner.",
            icon=":material/forum:")
    st.stop()

tz = ZoneInfo(TIMEZONE)
for r in rows:
    r["when"] = datetime.fromisoformat(r["created_at"].replace("Z", "+00:00")).astimezone(tz)
today = data.today()
week = [r for r in rows if r["when"].date() > today - timedelta(days=7)]
pages = Counter(r.get("page") or "Unknown" for r in rows)
top_page, top_n = pages.most_common(1)[0]
confusing = sum(bool(r.get("confusing")) for r in rows)
layout.stat_tiles([
    {"label": "Feedback", "value": len(rows), "hint": f"{len(week)} this week",
     "color": "green" if week else "gray"},
    {"label": "People", "value": len({r["email"] for r in rows}), "hint": "sent at least one"},
    {"label": "Confusing", "value": confusing, "hint": "had something unclear",
     "color": "orange" if confusing else "gray"},
    {"label": "Top page", "value": top_page, "hint": f"{top_n} of {len(rows)}"},
])

page = st.pills("Page", list(pages), key="fb_page", format_func=lambda p: f"{p} ({pages[p]})",
                label_visibility="collapsed")
shown = [r for r in rows if not page or (r.get("page") or "Unknown") == page]
st.caption(f"Showing {len(shown)} of {len(rows)}, newest first.")

for r in shown:
    with st.container(border=True, gap="xsmall"):
        when = f"{cards.short_date(r['when'].date(), today)} {fmt_time(r['when'].strftime('%H:%M'))}"
        st.markdown(f"**{cards.safe(r['email'])}** · {cards.safe(r.get('page') or 'Unknown')}")
        st.caption(when)
        for field, color, label in SECTIONS:
            if r.get(field):
                st.markdown(f":{color}[**{label}**]  \n{cards.safe(r[field])}")
