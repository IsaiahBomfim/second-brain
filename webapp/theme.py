"""Loads the design system's custom CSS on every page (called once from app.py).

The colors, fonts and sizes are CSS variables made from design.py; webapp/styles.css
uses them. Streamlit's own theme lives in .streamlit/config.toml.
"""

from pathlib import Path

import streamlit as st

import design

CSS_FILE = Path(__file__).with_name("styles.css")


def apply():
    """Inject the styles (a <style> tag only, so it takes no space on the page).
    Read on every run, so edits to styles.css show up on the next click."""
    st.html(f"<style>\n{design.css_variables()}\n{CSS_FILE.read_text()}\n</style>")
