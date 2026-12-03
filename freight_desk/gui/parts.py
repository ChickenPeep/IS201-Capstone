"""Small building blocks the screens share: themed labels and frames, readable tone colors, the key lockout,
a scrolling area with wheel routing, a wrapping row, and the open/close height animation.

Nav items, filter chips and the banner live in chrome.py. Like widgets.py, everything here takes its colors
and fonts from theme.py.
"""
from __future__ import annotations

import time
import tkinter as tk
from functools import lru_cache
from tkinter import ttk

from freight_desk.gui import drawing, theme, widgets

SPACE = 8  # the spacing grid


@lru_cache(maxsize=None)
def _palette(name: str) -> dict:
    """Return theme.palette(name), worked out once per preset."""
    return theme.palette(name)


def colors() -> dict:
    """Return the derived colors of the preset the window was styled with."""
    return _palette(theme.active_name())


def readable(color: str, background: str) -> str:
    """Return color, nudged toward the text color until it reads at WCAG AA on background."""
    text = colors()["text"]
    for step in range(0, 101, 4):
        candidate = theme.tint(color, step / 100, toward=text)
        if theme.contrast(candidate, background) >= theme.AA_TEXT:
            return candidate
    return text


def tone_color(tone: str, background: str) -> str:
    """Return the readable text color for a tone (ok, danger, accent, muted or text) on a background."""
    c = colors()
    base = {"ok": c["ok_text"], "danger": c["danger_text"], "accent": c["accent"],
            "muted": c["muted_text"]}.get(tone, c["text"])
    return readable(base, background)


def label(parent: tk.Misc, text: str = "", kind: str = "body", tone: str = "text", ground: str | None = None,
          bold: bool = False, wrap: bool = False, **options) -> tk.Label:
    """Return a tk.Label in the theme's font and colors; wrap=True re-wraps the text to the label's width."""
    ground = ground or widgets.background_of(parent)
    font = theme.font(kind)
    if bold:
        font = (font[0], font[1], "bold")
    widget = tk.Label(parent, text=text, font=font, background=ground, foreground=tone_color(tone, ground),
                      anchor="w", justify="left", borderwidth=0, highlightthickness=0, padx=0, pady=0, **options)
    if wrap:
        widget.bind("<Configure>", lambda e: widget.configure(wraplength=max(40, e.width)))
    return widget


def frame(parent: tk.Misc, ground: str | None = None, **options) -> tk.Frame:
    """Return a plain tk.Frame painted the given color (the parent's color by default)."""
    return tk.Frame(parent, background=ground or widgets.background_of(parent), borderwidth=0,
                    highlightthickness=0, **options)


def rule(parent: tk.Misc) -> tk.Frame:
    """Return a 1px horizontal divider in the border color."""
    return tk.Frame(parent, background=colors()["border"], height=1, borderwidth=0, highlightthickness=0)


def bind_tree(widget: tk.Misc, sequence: str, handler) -> None:
    """Bind an event on a widget and every widget inside it (so a click anywhere on a card counts)."""
    widget.bind(sequence, handler, add="+")
    for child in widget.winfo_children():
        bind_tree(child, sequence, handler)


# ---------------------------------------------------------------- keyboard


class KeyGate:
    """Lets a keyboard action through only after quiet_ms with no key presses or actions, so a held key acts once.

    Every press restarts the quiet time, fired or not, and hold() starts it after an action (Ruling 26).
    """

    def __init__(self, quiet_ms: int = widgets.Button.KEY_DEBOUNCE_MS, clock=time.monotonic) -> None:
        """Start open; clock returns seconds and can be swapped in tests."""
        self.quiet_ms = quiet_ms
        self.clock = clock
        self._last: float | None = None

    def hold(self) -> None:
        """Start the quiet time now (after a coordinator action, or when a dialog opens)."""
        self._last = self.clock()

    def allow(self) -> bool:
        """Record a key press and return True when it may act."""
        now = self.clock()
        quiet = self._last is None or (now - self._last) * 1000 >= self.quiet_ms
        self._last = now
        return quiet


def typing_in(widget: object) -> bool:
    """Return True when a key event comes from a text box (so shortcuts leave it alone)."""
    return isinstance(widget, (tk.Entry, tk.Text, tk.Spinbox)) or widget.__class__.__name__ in ("TEntry", "TCombobox")


# ---------------------------------------------------------------- scrolling


class ScrollFrame(tk.Frame):
    """A vertically scrolling area: put contents in .inner; the bar shows only when the contents overflow."""

    def __init__(self, parent: tk.Misc, ground: str | None = None, takefocus: bool = False) -> None:
        """Build the area painted ground (the parent's color by default)."""
        ground = ground or widgets.background_of(parent)
        super().__init__(parent, background=ground, borderwidth=0, highlightthickness=0)
        self.canvas = tk.Canvas(self, background=ground, highlightthickness=0, borderwidth=0,
                                takefocus=1 if takefocus else 0, width=1, height=1)
        self.bar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = tk.Frame(self.canvas, background=ground, borderwidth=0, highlightthickness=0)
        self._window = self.canvas.create_window(0, 0, window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=self._on_scroll)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner.bind("<Configure>", self._fit)
        self.canvas.bind("<Configure>", self._fit)
        self._bar_shown = False

    def _fit(self, _event=None) -> None:
        """Keep the contents as wide as the area and the scroll range as tall as the contents."""
        self.canvas.itemconfigure(self._window, width=self.canvas.winfo_width())
        self.canvas.configure(scrollregion=(0, 0, self.canvas.winfo_width(), self.inner.winfo_reqheight()))
        self._show_bar(self.inner.winfo_reqheight() > self.canvas.winfo_height() + 1)

    def _show_bar(self, show: bool) -> None:
        """Show or hide the scrollbar."""
        if show == self._bar_shown:
            return
        self._bar_shown = show
        if show:
            self.bar.pack(side="right", fill="y", padx=(SPACE, 0), before=self.canvas)
        else:
            self.bar.pack_forget()
            self.canvas.yview_moveto(0)

    def _on_scroll(self, first: str, last: str) -> None:
        """Pass the canvas's scroll position to the bar."""
        self.bar.set(first, last)

    def scroll(self, units: int) -> None:
        """Scroll by a number of steps (positive is down), when the contents overflow."""
        if self._bar_shown:
            self.canvas.yview_scroll(units, "units")

    def scroll_into_view(self, widget: tk.Misc) -> None:
        """Scroll so a widget inside the area is fully visible."""
        self.update_idletasks()
        total = max(1, self.inner.winfo_reqheight())
        top = widget.winfo_rooty() - self.inner.winfo_rooty()
        bottom = top + widget.winfo_height()
        view_top, view_bottom = (fraction * total for fraction in self.canvas.yview())
        if top < view_top:
            self.canvas.yview_moveto(top / total)
        elif bottom > view_bottom:
            self.canvas.yview_moveto((bottom - (view_bottom - view_top)) / total)

    def to_top(self) -> None:
        """Scroll back to the top."""
        self.canvas.yview_moveto(0)


def route_mousewheel(root: tk.Misc) -> None:
    """Send mouse-wheel scrolling to the scrolling area under the pointer, wherever inside it the pointer is."""

    def scroll(event) -> None:
        target = root.winfo_containing(event.x_root, event.y_root)
        while target is not None and not isinstance(target, (ScrollFrame, ScrollTarget)):
            target = target.master
        if target is None:
            return
        delta = event.delta
        if getattr(event, "num", None) in (4, 5):  # X11 sends buttons instead of a delta
            delta = 120 if event.num == 4 else -120
        steps = -round(delta / 120) if abs(delta) >= 120 else -delta
        if steps:
            target.scroll(int(steps))

    for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
        try:
            root.bind_all(sequence, scroll, add="+")
        except tk.TclError:
            pass


class ScrollTarget:
    """Mixin for widgets that scroll themselves (like the order list canvas) so the wheel router finds them."""

    def scroll(self, units: int) -> None:  # pragma: no cover - overridden
        """Scroll by a number of steps."""


# ---------------------------------------------------------------- layout


class Flow(tk.Frame):
    """A row of widgets that wraps onto more lines when it runs out of width (gap pixels between them)."""

    def __init__(self, parent: tk.Misc, gap: int = SPACE, ground: str | None = None) -> None:
        """Build an empty row; add children with add()."""
        super().__init__(parent, background=ground or widgets.background_of(parent), borderwidth=0,
                         highlightthickness=0, height=1)
        self.gap = gap
        self.items: list[tk.Widget] = []
        self.bind("<Configure>", lambda _e: self._arrange())

    def add(self, widget: tk.Widget) -> tk.Widget:
        """Add a widget (created with this Flow as its parent) to the end of the row."""
        self.items.append(widget)
        self._arrange()
        return widget

    def _arrange(self) -> None:
        """Place every child left to right, wrapping when the next one would not fit, and fit the height."""
        width = max(self.winfo_width(), 1)
        x = y = line = 0
        for widget in self.items:
            w, h = widget.winfo_reqwidth(), widget.winfo_reqheight()
            if x > 0 and x + w > width:
                x, y, line = 0, y + line + self.gap, 0
            widget.place(x=x, y=y)
            x += w + self.gap
            line = max(line, h)
        height = max(1, y + line)
        if int(self.cget("height")) != height:
            self.configure(height=height)


def animate_height(wrapper: tk.Frame, start: int, end: int, done=None, ms: int = 180) -> None:
    """Grow or shrink a frame's height from start to end over ms (at once with reduced motion), then call done."""
    wrapper.pack_propagate(False)
    if drawing.REDUCED_MOTION or ms <= 0:
        wrapper.configure(height=max(end, 1) if end > 0 else 1)
        if done:
            done()
        return
    frames = max(1, ms // 16)

    def step(frame_number: int) -> None:
        if not wrapper.winfo_exists():
            return
        progress = frame_number / frames
        eased = 1 - (1 - progress) ** 3
        wrapper.configure(height=max(1, round(start + (end - start) * eased)))
        if frame_number < frames:
            wrapper.after(16, step, frame_number + 1)
        elif done:
            done()

    step(0)
