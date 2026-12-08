"""Drawing basics the component kit and the screens share: rounded shapes, exact strokes, readable colors, fonts.

Everything is styled from theme.py; nothing here declares a color or a font family.
"""
from __future__ import annotations

import math
import re
import tkinter as tk
from functools import lru_cache

from freight_desk.gui import theme

REDUCED_MOTION = False  # True makes every slide, fade and open/close animation happen at once

# Spacing rule: gaps between components and panel padding are multiples of 8; spacing inside one
# component (label to key cap, glyph to text, a pill's side padding) may take a 4px half-step (4, 12).
CARD_RADIUS = 10

PILL_KINDS = ("booked", "needs_you", "held", "cancelled", "dropped", "fixed", "person")
# Which palette color each pill kind is built from.
_PILL_BASE = {
    "booked": "ok_text", "needs_you": "danger_text", "held": "held_text",
    "cancelled": "muted_text", "dropped": "muted_text", "fixed": "accent",
    "person": "text",  # a change a person made (the Change log), set apart from the tool's accent
}


NO_BREAK = "\u00a0"  # Tk wraps at ordinary spaces only, so a no-break space keeps two words on one line


def no_orphan(text: str) -> str:
    """Join a line's last two words with a no-break space, so wrapping never leaves one word alone (3+ words)."""
    head, space, last = text.rpartition(" ")
    return f"{head}{NO_BREAK}{last}" if space and len(text.split()) >= 3 else text


def keep_together(text: str) -> str:
    """Keep short units on one line when text wraps: a house number with its street, a short two-word name
    ('Prairie Line', 'Fairground Ct'), and the last two words."""
    text = re.sub(r"\b(\d+) (?=[A-Z])", lambda m: m.group(1) + NO_BREAK, text)
    text = re.sub(r"\b([A-Z][a-z]+) ([A-Z][a-z]+)\b",
                  lambda m: f"{m.group(1)}{NO_BREAK}{m.group(2)}" if len(m.group(0)) <= 16 else m.group(0), text)
    return no_orphan(text)


def set_text(widget: tk.Misc, text: str) -> None:
    """Put wrapping text on a label so that it never breaks inside a short unit or leaves a word alone."""
    widget.configure(text=keep_together(text))


def enable_hidpi() -> None:
    """Ask Windows to draw this program at full resolution so text isn't blurry; does nothing elsewhere."""
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        pass


WINDOWS_TEXT_SCALING = 1.0  # one Tk pixel per point: 13pt text is 13px, as on the Mac


def pin_text_scaling(root: tk.Misc) -> None:
    """On Windows, draw a font's points as pixels (13pt = 13px), exactly the layout polished on the Mac.

    The layout is measured in fixed pixels, so fonts must be in pixels too: Windows would otherwise draw
    13pt text 17px tall at 100% and about 22px at 125%, and clip labels. DPI awareness stays on, so text
    stays crisp; on a high-DPI laptop it is smaller. Mac and Linux are left as they are."""
    if root.tk.call("tk", "windowingsystem") == "win32":
        root.tk.call("tk", "scaling", WINDOWS_TEXT_SCALING)


@lru_cache(maxsize=None)
def _palette_for(name: str) -> dict:
    """Return theme.palette(name), computed once per preset because it runs contrast searches."""
    return theme.palette(name)


def colors() -> dict:
    """Return the derived colors of the preset the window was styled with."""
    return _palette_for(theme.active_name())


def bold(kind: str) -> tuple:
    """Return the theme font of this kind in bold, e.g. for button labels."""
    family, size = theme.font(kind)[:2]
    return (family, size, "bold")


def measure(widget: tk.Misc, font: tuple, text: str) -> int:
    """Return how many pixels wide text is in this font."""
    return int(widget.tk.call("font", "measure", font, text))


def linespace(widget: tk.Misc, font: tuple) -> int:
    """Return the height of one line of this font in pixels."""
    return int(widget.tk.call("font", "metrics", font, "-linespace"))


def background_of(widget: tk.Misc) -> str:
    """Return the background color a widget paints as #RRGGBB, or the page color for ttk widgets that have none."""
    try:
        color = widget.cget("background")
        red, green, blue = (value // 257 for value in widget.winfo_rgb(color))
    except tk.TclError:
        return colors()["bg"]
    return "#{:02X}{:02X}{:02X}".format(red, green, blue)


def hand_cursor(widget: tk.Misc) -> str:
    """Return the platform's pointing-hand cursor name."""
    return "pointinghand" if widget.tk.call("tk", "windowingsystem") == "aqua" else "hand2"


def rounded_rect_points(x1: float, y1: float, x2: float, y2: float, radius: float) -> list[float]:
    """Return a flat point list tracing a rectangle with truly circular corners, for canvas.create_polygon."""
    r = max(0.0, min(radius, (x2 - x1) / 2, (y2 - y1) / 2))
    steps = max(4, math.ceil(r))  # about one point per pixel of radius keeps the curve smooth
    corners = ((x2 - r, y1 + r, -90), (x2 - r, y2 - r, 0), (x1 + r, y2 - r, 90), (x1 + r, y1 + r, 180))
    points: list[float] = []
    for center_x, center_y, start in corners:
        for step in range(steps + 1):
            angle = math.radians(start + 90 * step / steps)
            points += [center_x + r * math.cos(angle), center_y + r * math.sin(angle)]
    return points


def draw_round(canvas: tk.Canvas, box: tuple, radius: float, fill: str, outline: str = "", width: int = 1) -> int:
    """Draw one rounded rectangle on a canvas and return its item id."""
    return canvas.create_polygon(rounded_rect_points(*box, radius), fill=fill, outline=outline, width=width)


def stroke_box(left: int, top: int, right: int, bottom: int, line: int) -> tuple:
    """Return the coordinates for a line of this width whose outer edge is exactly the given pixel box.

    Tk paints a 1px line on the pixel just right of / below its coordinate (macOS shifts it half a pixel),
    and a 2px line one pixel either side, so the far edges sit one pixel in from right and bottom.
    """
    near = line // 2
    return (left + near, top + near, right - 1 - (line - 1) // 2, bottom - 1 - (line - 1) // 2)


def strong(color: str, background: str, toward: str) -> str:
    """Return color, nudged toward the text color in small steps until it reads at WCAG AA on background."""
    for step in range(0, 101, 4):
        candidate = theme.tint(color, step / 100, toward=toward)
        if theme.contrast(candidate, background) >= theme.AA_TEXT:
            return candidate
    return toward


def pill_colors(kind: str, background: str, name: str | None = None) -> tuple[str, str]:
    """Return (fill, text) for a pill on this background: a soft tint of the kind's color and a strong readable label."""
    if kind not in _PILL_BASE:
        raise ValueError(f"Unknown pill kind {kind!r}; use one of {', '.join(PILL_KINDS)}")
    palette = theme.palette(name) if name else colors()
    base = palette[_PILL_BASE[kind]]
    fill = theme.tint(base, 0.86, toward=background)
    return fill, strong(base, fill, palette["text"])
