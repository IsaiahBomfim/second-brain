"""The dashboard layout the pages share: a row of stat tiles, then a main column (~65%)
and a side panel (~35%). On a phone the two columns stack, main first.

The ~1200px page width is set once in app.py (DASHBOARD_PAGES) with theme.limit_width().
"""

import streamlit as st


def stat_tiles(tiles):
    """A row of small bordered tiles: number + label + a short trend or hint.

    Each tile is a dict: label, value, and optionally
      hint:  short text under the number ("2 high priority"), shown in `color`
      trend: a number compared with `since` (e.g. +1 "vs last week"), colored by sign
      color: for the hint (a Streamlit color name; default gray)
      help:  tooltip on the label
    Four across on a laptop; two across on a phone."""
    with st.grid(len(tiles), min_column_width=150, gap="small"):
        for t in tiles:
            if t.get("trend") is not None:
                st.metric(t["label"], t["value"], delta=t["trend"], delta_description=t.get("since"),
                          help=t.get("help"), border=True, height="stretch")
            else:
                st.metric(t["label"], t["value"], delta=t.get("hint"), delta_color=t.get("color", "gray"),
                          delta_arrow="off", help=t.get("help"), border=True, height="stretch")


def split():
    """(main, side) columns. Stacks on a phone (main first)."""
    return st.columns([0.65, 0.35], gap="large")


def panel(title, caption=None, key=None):
    """A side-panel card with a bold title and an optional caption. Use as a `with` block."""
    card = st.container(border=True, key=key)
    with card:
        st.markdown(f"**{title}**")
        if caption:
            st.caption(caption)
    return card
