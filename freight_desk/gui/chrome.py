"""The window's chrome: sidebar entries with a count badge, filter chips, and the dismissible problem banner."""
from __future__ import annotations

import tkinter as tk

from freight_desk.gui import theme, widgets
from freight_desk.gui.parts import SPACE, colors, frame, label, readable
from freight_desk.gui.scale import px


class NavItem(tk.Canvas):
    """A sidebar entry: a label with an optional count badge, a hover state and a selected state."""

    HEIGHT = px(40)
    RADIUS = px(8)

    def __init__(self, parent: tk.Misc, text: str, command, hint: str = "") -> None:
        """Build the entry; command runs on click. hint is the keyboard shortcut shown faintly on the right."""
        self.ground = widgets.background_of(parent)
        super().__init__(parent, background=self.ground, highlightthickness=0, borderwidth=0,
                         height=self.HEIGHT, width=px(200), cursor=widgets.hand_cursor(parent))
        self.text, self.command, self.hint = text, command, hint
        self.count: int | None = None
        self.selected = self._hover = False
        self.bind("<Enter>", lambda _e: self._set_hover(True))
        self.bind("<Leave>", lambda _e: self._set_hover(False))
        self.bind("<ButtonRelease-1>", lambda _e: self.command())
        self.bind("<Configure>", lambda _e: self.redraw())

    def _set_hover(self, hover: bool) -> None:
        """Record the hover state and repaint."""
        self._hover = hover
        self.redraw()

    def set_selected(self, selected: bool) -> None:
        """Show or clear the selected look."""
        self.selected = selected
        self.redraw()

    def set_count(self, count: int | None) -> None:
        """Show a count badge (None or 0 hides it)."""
        self.count = count
        self.redraw()

    def redraw(self) -> None:
        """Repaint the entry for its state."""
        c = colors()
        self.delete("all")
        width = max(self.winfo_width(), int(self.cget("width")))
        fill = ""
        if self.selected:
            fill = theme.tint(c["accent"], 0.86, toward=self.ground)
        elif self._hover:
            fill = c["hover"]
        if fill:
            self.create_polygon(widgets.rounded_rect_points(0, 0, width, self.HEIGHT, self.RADIUS), fill=fill, outline="")
        background = fill or self.ground
        color = readable(c["accent"], background) if self.selected else c["text"]
        font = theme.font("body")
        self.create_text(px(16), self.HEIGHT / 2, text=self.text, anchor="w", fill=color,
                         font=(font[0], font[1], "bold") if self.selected else font)
        right = width - px(12)
        if self.count:
            badge_font = (theme.font("caption")[0], theme.font("caption")[1], "bold")
            words = f"{self.count:,}"
            text_width = int(self.tk.call("font", "measure", badge_font, words))
            badge_w = max(px(24), text_width + px(16))
            soft, strong = widgets.pill_colors("needs_you", background)
            self.create_polygon(widgets.rounded_rect_points(right - badge_w, px(8), right, self.HEIGHT - px(8), px(12)),
                                fill=soft, outline="")
            self.create_text(right - badge_w / 2, self.HEIGHT / 2, text=words, fill=strong, font=badge_font)
        elif self.hint:
            self.create_text(right, self.HEIGHT / 2, text=self.hint, anchor="e",
                             fill=readable(c["muted_text"], background), font=theme.font("caption"))


class Chips(tk.Canvas):
    """A row of filter chips (one selected), e.g. All · Needs you · Booked; each may show a count."""

    HEIGHT = px(32)
    GAP = px(8)
    PAD_X = px(12)

    def __init__(self, parent: tk.Misc, labels: list[str], command) -> None:
        """Build the chips; command(index) runs when one is picked."""
        self.ground = widgets.background_of(parent)
        super().__init__(parent, background=self.ground, highlightthickness=0, borderwidth=0, height=self.HEIGHT)
        self.labels, self.command = labels, command
        self.counts: list[int | None] = [None] * len(labels)
        self.selected = 0
        self._hover: int | None = None
        self._boxes: list[tuple[int, int]] = []
        self.configure(cursor=widgets.hand_cursor(parent))
        self.bind("<Motion>", self._on_motion)
        self.bind("<Leave>", lambda _e: self._set_hover(None))
        self.bind("<ButtonRelease-1>", self._on_click)
        self.redraw()

    def _index_at(self, x: int) -> int | None:
        """Return which chip is under x, or None."""
        return next((i for i, (left, right) in enumerate(self._boxes) if left <= x <= right), None)

    def _on_motion(self, event) -> None:
        """Follow the pointer for the hover look."""
        self._set_hover(self._index_at(event.x))

    def _set_hover(self, index: int | None) -> None:
        """Record which chip is hovered and repaint when it changes."""
        if index != self._hover:
            self._hover = index
            self.redraw()

    def _on_click(self, event) -> None:
        """Select the chip under the pointer."""
        index = self._index_at(event.x)
        if index is not None:
            self.select(index)
            self.command(index)

    def select(self, index: int) -> None:
        """Show a chip as selected (without running the command)."""
        self.selected = index
        self.redraw()

    def set_counts(self, counts: list[int | None]) -> None:
        """Show a count after each chip's label."""
        if counts != self.counts:
            self.counts = list(counts)
            self.redraw()

    def redraw(self) -> None:
        """Repaint every chip."""
        c = colors()
        self.delete("all")
        font = theme.font("caption")
        bold = (font[0], font[1], "bold")
        x, self._boxes = 0, []
        for index, words in enumerate(self.labels):
            if self.counts[index] is not None:
                words = f"{words}  {self.counts[index]:,}"
            chosen = index == self.selected
            width = int(self.tk.call("font", "measure", bold, words)) + 2 * self.PAD_X
            if chosen:
                fill, outline, color = c["accent"], c["accent"], c["selection_text"]
            elif index == self._hover:
                fill, outline, color = c["hover"], c["input_border"], c["text"]
            else:
                fill, outline, color = c["surface"], c["border"], readable(c["muted_text"], c["surface"])
            box = widgets.stroke_box(x, 0, x + width, self.HEIGHT, 1)
            self.create_polygon(widgets.rounded_rect_points(*box, self.HEIGHT / 2 - 0.5), fill=fill, outline=outline)
            self.create_text(x + width / 2, self.HEIGHT / 2, text=words, fill=color, font=bold if chosen else font)
            self._boxes.append((x, x + width))
            x += width + self.GAP
        self.configure(width=max(1, x - self.GAP))


class Banner(tk.Frame):
    """An inline, dismissible message strip for problems with files, the feed or saving (never a popup)."""

    def __init__(self, parent: tk.Misc) -> None:
        """Build the banner hidden; show() reveals it."""
        super().__init__(parent, background=widgets.background_of(parent), borderwidth=0, highlightthickness=0)
        self.heading = ""
        self.lines: list[str] = []

    def show(self, title: str, lines: list[str]) -> None:
        """Show a title and up to four detail lines (more are counted, not listed), replacing what was there."""
        for child in self.winfo_children():
            child.destroy()
        self.heading, self.lines = title, list(lines)
        c = colors()
        soft, strong = widgets.pill_colors("needs_you", c["bg"])
        strip = tk.Frame(self, background=soft, borderwidth=0, highlightthickness=1,
                         highlightbackground=theme.tint(strong, 0.7, toward=soft))
        strip.pack(fill="x", pady=(0, 2 * SPACE))
        text = frame(strip, ground=soft)
        text.pack(side="left", fill="both", expand=True, padx=2 * SPACE, pady=px(12))
        label(text, title, ground=soft, bold=True, tone="danger").pack(fill="x")
        shown = lines[:4] + ([f"…and {len(lines) - 4} more"] if len(lines) > 4 else [])
        for line in shown:
            label(text, line, kind="caption", ground=soft, wrap=True).pack(fill="x", pady=(px(2), 0))
        close = widgets.Button(strip, "Dismiss", kind="secondary", command=self.hide, ground=soft)
        close.pack(side="right", padx=(0, px(12)), pady=px(8), anchor="n")

    def hide(self) -> None:
        """Remove the banner's contents (it then takes no space)."""
        for child in self.winfo_children():
            child.destroy()
        self.heading, self.lines = "", []
        self.configure(height=1)

    @property
    def visible(self) -> bool:
        """Return True while a message is showing."""
        return bool(self.winfo_children())
