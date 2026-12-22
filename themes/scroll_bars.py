"""Scroll bars, the same in every theme: a thin rounded handle that is always there.

uQ's Settings (Look and layouts › Windows › Scroll bars) can make it wider, or hide it until the
pointer is over it; ``tokens.json`` carries both. Without uQ it is thin and stays.
"""


def scroll_bar_qss(ink: str, held: str, size: int = 4, hide: bool = False) -> str:
    """Style sheet rules for a handle *size* px thick, in *ink*; *held* while it is dragged."""
    extent = size + 4  # 2 px free on each side
    rest = "transparent" if hide else ink
    return f"""
QScrollBar {{ background: transparent; border: none; margin: 0; }}
QScrollBar:vertical {{ width: {extent}px; }}
QScrollBar:horizontal {{ height: {extent}px; }}
QScrollBar::handle {{ background: {rest}; border-radius: {size // 2}px; margin: 2px; }}
QScrollBar::handle:hover {{ background: {ink}; }}
QScrollBar::handle:pressed {{ background: {held}; }}
QScrollBar::handle:vertical {{ min-height: 24px; }}
QScrollBar::handle:horizontal {{ min-width: 24px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
"""
