"""ERROR LOG: errors people hit in the app (webapp/errors.py saves them), newest first.
Owner only.

app.py only lists this page for the owner (the sidebar links to it); the check below
is a second lock. The log is real data, so it stays hidden in demo mode.
"""

from collections import Counter
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import streamlit as st

from briefing import fmt_time
from config import TIMEZONE
from webapp import access, cards, data, layout

cards.page_header("Error log")
if not access.is_owner():
    st.error("The error log is only for the app's owner.")
    st.stop()
if data.is_demo():
    st.info("The error log is real data, so it's hidden in demo mode. Turn demo mode off in "
            "the sidebar to read it.", icon=":material/science:")
    st.stop()

try:
    rows = data.error_list()
except Exception as exc:
    st.error(f"Couldn't load the error log: {exc}. If the errors table is missing, re-run "
             "schema.sql in Supabase.")
    st.stop()

if not rows:
    st.success("No errors logged. When a page breaks, people see a friendly \"Something went "
               "wrong\" card and the details land here.", icon=":material/check_circle:")
    st.stop()

tz = ZoneInfo(TIMEZONE)
for r in rows:
    r["when"] = datetime.fromisoformat(r["created_at"].replace("Z", "+00:00")).astimezone(tz)
today = data.today()
week = [r for r in rows if r["when"].date() > today - timedelta(days=7)]
pages = Counter(r.get("page") or "Unknown" for r in rows)
top_page, top_n = pages.most_common(1)[0]
layout.stat_tiles([
    {"label": "Errors", "value": len(rows), "hint": f"{len(week)} this week",
     "color": "red" if week else "gray"},
    {"label": "Different errors", "value": len({r["error"] for r in rows}), "hint": "by message"},
    {"label": "People", "value": len({r.get("email") for r in rows}), "hint": "hit at least one"},
    {"label": "Top page", "value": top_page, "hint": f"{top_n} of {len(rows)}"},
])

page = st.pills("Page", list(pages), key="err_page", format_func=lambda p: f"{p} ({pages[p]})",
                label_visibility="collapsed")
shown = [r for r in rows if not page or (r.get("page") or "Unknown") == page]
st.caption(f"Showing {len(shown)} of {len(rows)}, newest first. Each person's repeats of the "
           "same error are saved once per visit.")

for r in shown:
    with st.container(border=True, gap="xsmall"):
        when = f"{cards.short_date(r['when'].date(), today)} {fmt_time(r['when'].strftime('%H:%M'))}"
        who = cards.safe(r.get("email") or "unknown")
        demo = " · :violet-badge[Demo]" if r.get("demo") else ""
        st.markdown(f"**{cards.safe(r.get('page') or 'Unknown')}** · {who}{demo}")
        st.caption(when)
        st.code(r["error"], language=None, wrap_lines=True)
        if r.get("details"):
            with st.expander("Traceback"):
                st.code(r["details"], language="python")
