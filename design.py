"""The app's design system: every color, font and size in one place.

Dark, calm and quiet: near-black surfaces, thin 1px borders instead of shadows, one
emerald accent for the main action, and Inter for all text. (Adapted from a public
design reference into this app's own look.)

WHERE THINGS LIVE
- This file: the values. The custom CSS (webapp/styles.css), the Brain graph, the
  briefing email and the warmth colors all read from here.
- .streamlit/config.toml: Streamlit's own theme (buttons, inputs, menus, alerts). It
  can't import Python, so it repeats the main colors. If you change a color that's
  marked "also in config.toml" below, change it there too.

Contrast: every text color is at least 4.5:1 on every surface (checked with the WCAG
formula). Text on the emerald accent is near-black (9:1); white would only be 2:1.
"""

# ---------------------------------------------------------------------------
# Colors
# ---------------------------------------------------------------------------

# Surfaces, darkest to lightest.
BG = "#121212"              # page background                       (also in config.toml)
SURFACE = "#1c1c1c"         # cards, inputs, panels                  (also in config.toml)
SURFACE_RAISED = "#242424"  # popovers, dialogs, hover
BORDER = "#2e2e2e"          # 1px hairlines around cards and inputs  (also in config.toml)
BORDER_STRONG = "#3e3e3e"   # outline buttons, emphasis

# Text.
TEXT = "#ededed"            # body text and headings                 (also in config.toml)
TEXT_SECONDARY = "#a3a3a3"  # captions, helper text
TEXT_MUTED = "#8f8f8f"      # placeholders, fine print

# The one accent: filled buttons, links, toggles, focus, the selected tab.
ACCENT = "#3ecf8e"          # (also in config.toml as primaryColor, linkColor, greenColor)
ACCENT_HOVER = "#4ade80"
ACCENT_PRESSED = "#24b47e"
ON_ACCENT = "#171717"       # text on the accent (near-black, never white)

# Status. Always paired with an icon or a word, never color alone.
SUCCESS = "#3ecf8e"         # (config.toml greenColor)
WARNING = "#f5c451"         # (config.toml yellowColor)
DANGER = "#f2555a"          # (config.toml redColor)
INFO = "#5ea8ff"            # (config.toml blueColor)
VIOLET = "#a78bfa"          # applications (config.toml violetColor)

# Warmth, hot to frozen. Shown with the band's name everywhere ("● cold").
WARMTH = {
    "hot": "#ff7a45",       # (config.toml orangeColor)
    "warm": "#f5c451",      # (config.toml yellowColor)
    "cooling": "#3ecf8e",   # (config.toml greenColor)
    "cold": "#5ea8ff",      # (config.toml blueColor)
    "frozen": "#9096a0",    # (config.toml grayColor)
}
CONNECTION = "#4a4d52"      # lines between things in the Brain graph

# Brain graph, "Type" color mode: one color per kind of node.
GRAPH_TYPE = {"me": TEXT, "person": "#f5c451", "company": "#3ecf8e", "topic": "#a78bfa",
              "school": "#5ec8d8", "application": "#ff7a45", "event": "#5ea8ff", "note": "#9096a0"}
# "Warmth" mode: people by warmth; everything else in muted grays (with a faint hint of
# their Type color) so people stand out.
GRAPH_MUTED = {"me": TEXT, "company": "#56635c", "topic": "#5f5b70", "school": "#55666a",
               "application": "#6a5f58", "event": "#565f72", "note": "#4a4d52"}
GRAPH_BG = BG
GRAPH_GLOW = 0.35           # bloom strength (0 = no glow, 1 = strong); only bright nodes glow
GRAPH_LINK_HIGHLIGHT = "#d4d4d4"   # lines around the node you tapped

# ---------------------------------------------------------------------------
# Typography
# ---------------------------------------------------------------------------

FONT = "Inter"              # Google Fonts; weights 400 (text) and 500 (headings, buttons)
FONT_STACK = "Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
MONO_STACK = "ui-monospace, Menlo, Monaco, Consolas, 'Liberation Mono', monospace"
# Sizes in px. Headings use weight 500 (never bolder) and slightly tight letter-spacing.
TYPE = {
    "h1": 28, "h2": 22, "h3": 18,   # page title, section, card title  (also in config.toml)
    "body": 16, "button": 14, "caption": 13, "micro": 12, "code": 14,
}

# ---------------------------------------------------------------------------
# Shape and spacing
# ---------------------------------------------------------------------------

SPACE = {"xxs": 2, "xs": 4, "sm": 8, "md": 12, "lg": 16, "xl": 24, "xxl": 32}   # px, 8px base
RADIUS = {"sm": 4, "button": 6, "card": 12, "dialog": 16, "pill": 9999}         # px
# No drop shadows on cards (borders do that job); only floating things get a shadow.
SHADOW_FLOAT = "0 8px 24px rgba(0, 0, 0, 0.45)"


def css_variables():
    """The values above as CSS variables (--sb-*), for webapp/styles.css."""
    tokens = {
        "bg": BG, "surface": SURFACE, "surface-raised": SURFACE_RAISED, "border": BORDER,
        "border-strong": BORDER_STRONG, "text": TEXT, "text-secondary": TEXT_SECONDARY,
        "text-muted": TEXT_MUTED, "accent": ACCENT, "accent-hover": ACCENT_HOVER,
        "accent-pressed": ACCENT_PRESSED, "on-accent": ON_ACCENT, "danger": DANGER,
        "warning": WARNING, "success": SUCCESS, "info": INFO, "font": FONT_STACK, "mono": MONO_STACK,
        "shadow-float": SHADOW_FLOAT,
        **{f"radius-{k}": f"{v}px" for k, v in RADIUS.items()},
        **{f"space-{k}": f"{v}px" for k, v in SPACE.items()},
        **{f"size-{k}": f"{v}px" for k, v in TYPE.items()},
        **{f"warmth-{k}": v for k, v in WARMTH.items()},
    }
    return ":root {\n" + "\n".join(f"  --sb-{k}: {v};" for k, v in tokens.items()) + "\n}"
