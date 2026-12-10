"""Who did it: one small mark used everywhere a change or booking is shown.

The tool's own work carries the sidebar's FD mark (a rounded square in the accent color). A person's work
carries a round avatar with their initials in the text color. Shape tells them apart as well as color, so the
difference holds in every look, including ones where the accent is close to the text color.
"""
from __future__ import annotations

import tkinter as tk

from freight_desk.gui import widgets
from freight_desk.gui.scale import px

AUTO_INITIALS = "FD"
SIZE = 20  # design pixels; px() scales it


def initials(who: str) -> str:
    """Return up to two initials for a name: 'Gabriel' → 'G', 'Gabriel Torres' → 'GT', '' → '?'."""
    words = [w for w in who.replace(".", " ").split() if w[:1].isalnum()]
    return "".join(w[0].upper() for w in words[:2]) or "?"


def draw(canvas: tk.Canvas, cx: float, cy: float, who: str, auto: bool, tag: str = "", size: int | None = None) -> int:
    """Draw the mark centered on (cx, cy) and return its width: FD square for the tool, initials circle for a person."""
    c = widgets.colors()
    size = size or px(SIZE)
    x1, y1, x2, y2 = cx - size / 2, cy - size / 2, cx + size / 2, cy + size / 2
    text = AUTO_INITIALS if auto else initials(who)
    if auto:
        canvas.create_polygon(widgets.rounded_rect_points(x1, y1, x2, y2, size / 4), fill=c["accent"], outline="",
                              tags=tag)
        ink = c["selection_text"]
    else:
        canvas.create_oval(x1, y1, x2, y2, fill=c["text"], outline="", tags=tag)
        ink = c["surface"]
    family, points = widgets.bold("caption")[:2]
    font = (family, max(6, round(points * (0.7 if len(text) > 1 else 0.85))), "bold")
    canvas.create_text(cx, cy, text=text, fill=ink, font=font, tags=tag)
    return size


class Mark(tk.Canvas):
    """The mark as a widget, for rows built from frames and labels."""

    def __init__(self, parent: tk.Misc, who: str, auto: bool) -> None:
        """Build the mark for who (ignored when auto)."""
        size = px(SIZE)
        super().__init__(parent, width=size, height=size, background=widgets.background_of(parent),
                         highlightthickness=0, borderwidth=0)
        self.who, self.auto = who, auto
        draw(self, size / 2, size / 2, who, auto, size=size)


def headline(order_status: str, decisions: list[dict]) -> tuple[str, bool, str] | None:
    """Return (words, auto, who) that follow the status pill in an order's header, or None when there is nothing to say.

    The pill already says Booked or Fixed, so the words only say who: 'automatically' for a booking nobody touched,
    'by Gabriel' for one a person booked or fixed, and 'Last change by Gabriel' beside any other status."""
    if not decisions:
        return ("automatically", True, "") if order_status == "BOOKED" else None
    who = decisions[-1]["who"]
    return (f"by {who}" if order_status == "BOOKED" else f"Last change by {who}"), False, who
