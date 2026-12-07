"""Loads the design system's custom CSS on every page (called once from app.py).

The colors, fonts and sizes are CSS variables made from design.py; webapp/styles.css
uses them. Streamlit's own theme lives in .streamlit/config.toml.
"""

from pathlib import Path

import streamlit as st

import design
from config import APP_NAME

CSS_FILE = Path(__file__).with_name("styles.css")


def apply():
    """Inject the styles (a <style> tag only, so it takes no space on the page).
    Read on every run, so edits to styles.css show up on the next click."""
    st.html(f"<style>\n{design.css_variables()}\n{CSS_FILE.read_text()}\n</style>")


def limit_width(max_px=1200):
    """Dashboard pages: wide layout, but the content stops at max_px and stays centered,
    so cards and the side panel don't stretch across a big screen."""
    st.html(f'<style>[data-testid="stMainBlockContainer"] {{ max-width: {max_px}px; '
            f'margin-left: auto; margin-right: auto; }}</style>')


def wordmark():
    """The header logo: a small coffee cup in the accent color plus the app's name,
    as an SVG made from design.py (so a color change there updates it too).

    Streamlit shows it as an image, so the page's CSS can't reach inside it: the gentle
    steam animation (and turning it off for "reduce motion") lives in its own <style>."""
    font = design.FONT_STACK.replace('"', "'")
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="124" height="28" viewBox="0 0 124 28" role="img" aria-label="{APP_NAME}">
<style>
.s{{opacity:0;animation:s 3.6s ease-in-out infinite}}
.s2{{animation-delay:-1.2s}}.s3{{animation-delay:-2.4s}}
@keyframes s{{0%{{opacity:0;transform:translate(0,1.5px)}}30%{{opacity:.7}}
60%{{transform:translate(.4px,-.8px)}}100%{{opacity:0;transform:translate(-.3px,-2.5px)}}}}
@media (prefers-reduced-motion:reduce){{.s{{animation:none;opacity:.6}}}}
</style>
<g fill="none" stroke="{design.ACCENT}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
<path d="M3 11h14v6a6 6 0 0 1-6 6H9a6 6 0 0 1-6-6z"/>
<path d="M17 13h1.5a3 3 0 0 1 0 6H17"/>
<path class="s" d="M7 3.5c-1 1.2 1 2.3 0 3.5"/>
<path class="s s2" d="M11 3.5c-1 1.2 1 2.3 0 3.5"/>
<path class="s s3" d="M15 3.5c-1 1.2 1 2.3 0 3.5"/>
</g>
<text x="29" y="20.5" fill="{design.TEXT}" font-family="{font}" font-size="18" font-weight="500" letter-spacing="-0.3">{APP_NAME}</text>
</svg>"""
