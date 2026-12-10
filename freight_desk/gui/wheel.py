"""Mouse-wheel scrolling: send each wheel notch to the scrolling area under the pointer, anywhere on a card."""
from __future__ import annotations

import tkinter as tk


def wheel_steps(delta: int, num: int | None, system: str) -> int:
    """Turn one wheel event into scroll steps (positive scrolls down).

    Windows and X11 report 120 per notch (a precision touchpad sends smaller pieces), so the delta is divided
    by 120, at least one step and keeping its direction. Only a Mac (aqua) sends small raw deltas to use as they are."""
    if num in (4, 5):  # X11 sends buttons instead of a delta
        delta = 120 if num == 4 else -120
    if not delta:
        return 0
    if system == "aqua" and abs(delta) < 120:
        return -delta
    steps = -round(delta / 120)
    return steps or (-1 if delta > 0 else 1)


def _can_scroll(widget: tk.Misc) -> bool:
    """Return True for a scrolling area in view (not a screen stacked behind) whose contents overflow it."""
    from freight_desk.gui.parts import ScrollFrame

    if not widget.winfo_ismapped():
        return False
    x, y = widget.winfo_rootx() + widget.winfo_width() // 2, widget.winfo_rooty() + widget.winfo_height() // 2
    front = widget.winfo_containing(x, y)
    if front is None or not str(front).startswith(str(widget)):
        return False
    if isinstance(widget, ScrollFrame):
        return widget._bar_shown
    try:
        first, last = widget.yview()
    except (AttributeError, tk.TclError):
        return True
    return float(first) > 0.0 or float(last) < 1.0


def scroll_target_for(widget: tk.Misc | None):
    """Return the scrolling area the wheel should move for the widget under the pointer.

    The area the pointer is inside wins. Over a card's padding or its pinned buttons (outside the card's
    scrolling part) it is the nearest area that overflows inside the same card, so the wheel works anywhere on it."""
    from freight_desk.gui import widgets
    from freight_desk.gui.parts import ScrollFrame, ScrollTarget  # here, not at the top: parts imports this module

    target = widget
    while target is not None and not isinstance(target, (ScrollFrame, ScrollTarget)):
        target = target.master
    if target is not None:
        return target
    ancestor = widget
    while ancestor is not None and not isinstance(ancestor, tk.Tk):
        stack = list(ancestor.winfo_children())
        while stack:
            child = stack.pop(0)
            if isinstance(child, (ScrollFrame, ScrollTarget)):
                if _can_scroll(child):
                    return child
                continue  # its own insides are its business
            stack.extend(child.winfo_children())
        if isinstance(ancestor, widgets.Card):
            return None  # never reach into a neighbouring card
        ancestor = ancestor.master
    return None


def route_mousewheel(root: tk.Misc) -> None:
    """Send mouse-wheel scrolling to the scrolling area under the pointer, wherever inside it the pointer is."""
    system = root.tk.call("tk", "windowingsystem")

    def scroll(event) -> None:
        target = scroll_target_for(root.winfo_containing(event.x_root, event.y_root))
        if target is None:
            return
        steps = wheel_steps(event.delta, getattr(event, "num", None), system)
        if steps:
            target.scroll(int(steps))

    for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
        try:
            root.bind_all(sequence, scroll, add="+")
        except tk.TclError:
            pass
