"""The welcome screen: shown the first time someone logs in (app.py decides when).

A featured banner for the internship finder, what the app does in three points, and
ways to start: the finder (the main one), log a chat, import LinkedIn, or try demo
mode. "Skip for now" goes to the finder's profile set-up when there's no profile yet.
"About Brewed" in the sidebar opens it again.
Whether a login has seen it lives in Supabase (data.seen_welcome / mark_welcomed).
"""

import base64
import json
from html import escape

import streamlit as st

import design
import student_profile as sp
from config import APP_NAME, APP_TAGLINE
from webapp import access, data
from webapp.empty import go_import_linkedin

FINDER = "app_pages/finder.py"

OPEN_KEY = "welcome_open"   # the page it's showing on, or None when closed

# ---- Art ------------------------------------------------------------------------------
# Streamlit's HTML sanitizer removes <svg> from st.html and st.markdown, so:
# - the big cup is an <img> of an SVG that animates its own steam (like the header logo);
# - the card icons are filled into their slots by the small script below, so the page's
#   CSS (webapp/styles.css, the .bw-* rules) can animate them on hover or tap.

# The big cup: three wisps of steam rise, sway and fade, staggered (~3s loop).
CUP_SVG = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 -1 23 29" fill="none"
 stroke="{design.ACCENT}" stroke-linecap="round" stroke-linejoin="round">
<style>
.s{{opacity:0;stroke-width:1.1;animation:s 3s ease-in-out infinite}}
.b{{animation-delay:-1s}}.c{{animation-delay:-2s}}
@keyframes s{{0%{{opacity:0;transform:translate(0,2px)}}25%{{opacity:.55}}
50%{{transform:translate(.6px,-1px)}}75%{{opacity:.3;transform:translate(-.4px,-2.6px)}}
100%{{opacity:0;transform:translate(0,-4px)}}}}
@media (prefers-reduced-motion:reduce){{.s{{animation:none;opacity:.5}}}}
</style>
<path class="s" d="M7 12c-1.3-1.4 1.3-2.6 0-4s1.3-2.6 0-4"/>
<path class="s b" d="M11 12c-1.3-1.4 1.3-2.6 0-4s1.3-2.6 0-4"/>
<path class="s c" d="M15 12c-1.3-1.4 1.3-2.6 0-4s1.3-2.6 0-4"/>
<g stroke-width="1.25"><path d="M3 15h14v6a6 6 0 0 1-6 6H9a6 6 0 0 1-6-6z"/>
<path d="M17 17h1.5a3 3 0 0 1 0 6H17"/></g>
</svg>"""
LOGO = (f'<div class="bw-logo"><img alt="" src="data:image/svg+xml;base64,'
        f'{base64.b64encode(CUP_SVG.encode()).decode()}"></div>')

# One icon per point. Hovering a card (or, on a phone, scrolling to it or tapping it)
# plays its animation: the envelope is sent, the thermometer cools and warms, the
# check mark draws itself.
ICONS = {
    "mail": '<svg class="bw-icon bw-mail" viewBox="0 0 24 24">'
            '<g class="bw-trail"><path d="M1 18l3-3M2.5 22l4.5-4.5M6.5 22.5l2-2"/></g>'
            '<g class="bw-env"><rect x="3" y="5" width="18" height="14" rx="2"/><path d="m3 7 9 6 9-6"/></g></svg>',
    "thermo": '<svg class="bw-icon bw-thermo" viewBox="0 0 24 24">'
              '<rect class="bw-mercury" x="11.1" y="6" width="1.8" height="10" rx=".9"/>'
              '<circle class="bw-bulb" cx="12" cy="17" r="2.2"/>'
              '<path d="M10 13.5V4a2 2 0 0 1 4 0v9.5a4 4 0 1 1-4 0z"/></svg>',
    "check": '<svg class="bw-icon bw-check" viewBox="0 0 24 24">'
             '<circle cx="12" cy="12" r="9"/><path class="bw-tick" d="m8 12.5 2.6 2.6L16 9.5"/></svg>',
}

# Fills the icon slots, then (phones only, which have no hover) plays each card's
# animation once when it scrolls into view, and again when it's tapped.
SCRIPT = """<script>
(() => {
  const ICONS = %s;
  const play = (card) => { card.classList.remove("bw-play"); void card.offsetWidth; card.classList.add("bw-play"); };
  const phone = window.matchMedia("(hover: none)").matches;
  const io = phone && new IntersectionObserver((entries) => entries.forEach((e) => {
    if (e.isIntersecting) { play(e.target); io.unobserve(e.target); }
  }), {threshold: 0.6});
  const hook = (tries) => {
    const slots = document.querySelectorAll(".bw-slot:not([data-done])");
    if (!slots.length && tries > 0) return setTimeout(() => hook(tries - 1), 100);
    slots.forEach((slot) => {
      slot.innerHTML = ICONS[slot.dataset.icon] || "";
      slot.dataset.done = "1";
      const card = slot.closest(".bw-card");
      if (phone && card) { io.observe(card); card.addEventListener("click", () => play(card)); }
    });
  };
  hook(30);
})();
</script>""" % json.dumps(ICONS).replace("<", "\\u003c")
# (Every "<" in the icons is written as \u003c: Streamlit's sanitizer drops a <script>
#  whose text looks like it contains tags.)

POINTS = [
    ("mail", "A morning briefing",
     "Every morning it reads your inbox and sends you one short email with what needs a "
     "reply, upcoming events and connection requests."),
    ("thermo", "Know who's going cold",
     "Every chat, email and LinkedIn connection in one place, with a warmth score so "
     "no one slips away."),
    ("check", "Follow-ups, done for you",
     "Log a coffee chat and get thank-you and follow-up tasks. Job applications are "
     "tracked from your email too."),
]


def should_show(page_path, email):
    """True while the welcome is open. Opens on a login's first visit ever, and closes
    when they pick a button below or another page from the top menu."""
    state = st.session_state
    if OPEN_KEY not in state:                      # first run of this browser session
        first_time = not data.seen_welcome(email)
        state[OPEN_KEY] = page_path if first_time else None
        if first_time:
            data.mark_welcomed(email)              # once is enough, even if they skip it
    if state[OPEN_KEY] is not None and state[OPEN_KEY] != page_path:
        state[OPEN_KEY] = None
    return state[OPEN_KEY] is not None


def open_on(page_path):
    """Sidebar "About Brewed" button."""
    st.session_state[OPEN_KEY] = page_path


def _close():
    st.session_state[OPEN_KEY] = None


def _go(page):
    """Close the welcome and open a page. (Done here, not in a button callback: a
    callback would close it before this run draws the button, so the page switch
    below it would never run.)"""
    _close()
    st.switch_page(page)


def _go_finder():
    """To the Finder; with no profile yet it opens on the set-up form (with Skip for now)."""
    if not sp.is_started(data.profile()):
        st.session_state["fd_setup"] = True
    _go(FINDER)


def _skip():
    """Skip the welcome: on a first visit with no profile, set it up next (on the Finder)."""
    if sp.is_started(data.profile()):
        _close()
        st.rerun()
    _go_finder()


def finder_banner():
    """The featured "New · Internship Finder" card (styled by .st-key-welcome_finder)."""
    with st.container(key="welcome_finder", gap="small"):
        with st.container(horizontal=True, vertical_alignment="center", gap="small"):
            st.badge("New", icon=":material/auto_awesome:", color="green")
            st.markdown("**Internship Finder**", width="content")
        st.markdown("Personalized internship matches, plus the people you already know at each company.")
        if st.button("Try the internship finder", type="primary", icon=":material/arrow_forward:",
                     icon_position="right", key="welcome_finder_btn"):
            _go_finder()


def render():
    with st.container(key="welcome", horizontal_alignment="center", gap="medium"):
        st.html(LOGO)
        st.title(f"Welcome to {APP_NAME}", anchor=False, text_alignment="center")
        st.markdown(f"{APP_TAGLINE} Your network, your follow-ups and your job search "
                    "in one calm place.", text_alignment="center")
        finder_banner()

        cards = "".join(
            f'<div class="bw-card"><span class="bw-slot" data-icon="{icon}"></span>'
            f'<p class="bw-title">{escape(title)}</p>'
            f'<p class="bw-text">{escape(text)}</p></div>'
            for icon, title, text in POINTS)
        st.html(f'<div class="bw-art bw-points">{cards}</div>{SCRIPT}',
                unsafe_allow_javascript=True)   # our own fixed script, no user input

        st.markdown("**Where do you want to start?**", text_alignment="center")
        with st.container(horizontal=True, horizontal_alignment="center", gap="small"):
            if st.button("Try the internship finder", type="primary", icon=":material/explore:",
                         key="welcome_finder_start"):
                _go_finder()
            if st.button("Log a chat", icon=":material/forum:", key="welcome_chat"):
                _go("app_pages/log_chat.py")
            if access.is_owner() and st.button("Import LinkedIn", icon=":material/upload_file:",
                                               key="welcome_linkedin"):
                _close()
                go_import_linkedin()
            demo_label = "Explore the demo" if data.is_demo() else "Try demo mode"
            if st.button(demo_label, icon=":material/science:", key="welcome_demo"):
                st.session_state[data.DEMO_KEY] = True
                st.session_state.pop("demo_toggle", None)   # the sidebar switch redraws as on
                _go("app_pages/today.py")
        if st.button("Skip for now", type="tertiary", key="welcome_skip"):
            _skip()
