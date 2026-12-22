"""
Theme definitions for AV Morning Star.

Each theme is a dict with two keys:
  "stylesheet" — full QSS string applied to QApplication
  "vars"       — colour/value tokens used by code that must set widget
                 stylesheets programmatically (e.g. tag buttons, frames)
"""

from .dark import DARK
from .light import LIGHT
from .scroll_bars import scroll_bar_qss
from .uq import highlight_changed, scroll_bars, tokens_path, uq_theme

THEMES = {"dark": DARK, "light": LIGHT}
DEFAULT_THEME = "uq"


def resolve_theme(name):
    """Theme dict for *name*. "uq" follows uQ and falls back to dark without it."""
    theme = (uq_theme() or DARK) if name == "uq" else THEMES.get(name, DARK)
    v = theme["vars"]
    bars = scroll_bar_qss(v["scroll_ink"], v["accent"], **scroll_bars())
    return {**theme, "stylesheet": theme["stylesheet"] + bars}

__all__ = ["DARK", "LIGHT", "THEMES", "DEFAULT_THEME", "resolve_theme", "tokens_path",
           "highlight_changed"]
