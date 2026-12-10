"""Freight Desk's hand-drawn component kit (cards, pills, buttons, KPI tiles, toasts), styled only from theme.py."""
from __future__ import annotations

import time
import tkinter as tk

from freight_desk.gui import theme
from freight_desk.gui.drawing import (  # noqa: F401 - pill_colors, rounded_rect_points, enable_hidpi and pin_text_scaling are part of the kit
    CARD_RADIUS, PILL_KINDS, background_of, bold, colors, draw_round, enable_hidpi, hand_cursor, linespace, measure,
    pill_colors, pin_text_scaling, rounded_rect_points, set_text, stroke_box, strong,
)
from freight_desk.gui.toast import Toast  # noqa: F401 - the Toast lives in its own module but belongs to the kit
from freight_desk.gui.scale import px

BUTTON_RADIUS = px(8)
FOCUS_GAP = px(4)  # clear margin around every Button that holds its focus ring, so focusing never moves the layout
BUTTON_KINDS = ("primary", "secondary", "danger")


# ---------------------------------------------------------------- Card


class Card(tk.Frame):
    """A rounded panel; put its contents in card.body.

    By default a SURFACE panel with a 1px border. fill paints it another color, and border=False drops the
    line (a soft block inside another panel, never a card inside a card). hover=True darkens the border under
    the pointer, for cards that open something. Selected: a 2px accent border and an accent bar down the left.
    """

    BAR = 4  # width of the selected card's accent bar

    def __init__(self, parent: tk.Misc, padding: int = px(16), ground: str | None = None, fill: str | None = None,
                 border: bool = True, hover: bool = False, outline: str | None = None, **kwargs):
        """Build the card; padding is the space from border to card.body (at least 4), ground the color behind it."""
        ground = ground or background_of(parent)
        super().__init__(parent, background=ground, **kwargs)
        self._selected = False
        self._hover = False
        self._fill = fill or colors()["surface"]
        self._border = border
        self._outline = outline  # a fixed border color (e.g. the accent on a recommended choice)
        self._canvas = tk.Canvas(self, background=ground, highlightthickness=0, borderwidth=0, width=1, height=1)
        self._canvas.place(x=0, y=0, relwidth=1, relheight=1)
        self._canvas.backdrop = True  # only paints the card behind its contents (parts.clean_cut looks past it)
        self.body = tk.Frame(self, background=self._fill)
        inset = max(padding, px(4))
        self.body.pack(fill="both", expand=True, padx=inset, pady=inset)
        self._canvas.bind("<Configure>", self._redraw)
        if hover:
            self.bind("<Enter>", lambda _e: self._set_hover(True), add="+")
            self.bind("<Leave>", self._leave, add="+")

    @property
    def border_color(self) -> str:
        """Return the border color: ACCENT when selected, darker under the pointer, the quiet BORDER otherwise."""
        if self._selected:
            return colors()["focus_border"]
        if self._hover:
            return colors()["input_border"]
        if self._outline:
            return self._outline
        return colors()["border"] if self._border else self._fill

    def set_selected(self, selected: bool) -> None:
        """Show or hide the selected state (a 2px accent border and the accent bar)."""
        self._selected = bool(selected)
        self._redraw()

    def _set_hover(self, hover: bool) -> None:
        """Record whether the pointer is over the card and repaint."""
        if hover != self._hover:
            self._hover = hover
            self._redraw()

    def _leave(self, _event) -> None:
        """Drop the hover only when the pointer really left (moving onto a child also sends Leave)."""
        x, y = self.winfo_pointerxy()
        inside = self.winfo_containing(x, y)
        while inside is not None and inside is not self:
            inside = inside.master
        self._set_hover(inside is self)

    def _redraw(self, _event=None) -> None:
        """Repaint the rounded panel to fill the card's current size."""
        canvas = self._canvas
        canvas.delete("all")
        width, height = canvas.winfo_width(), canvas.winfo_height()
        line = 2 if self._selected else 1
        box = stroke_box(0, 0, width, height, line)
        draw_round(canvas, box, CARD_RADIUS - line / 2, self._fill, self.border_color, line)
        if self._selected and height > 4 * self.BAR:  # inner radius = outer radius - gap (concentric corners)
            gap = line + 3
            draw_round(canvas, (gap, gap + CARD_RADIUS - gap, gap + self.BAR, height - CARD_RADIUS),
                       self.BAR / 2, colors()["focus_border"])


# ---------------------------------------------------------------- Pill


class Pill(tk.Canvas):
    """A fully rounded status chip with a soft tinted background and strong readable text."""

    PAD_X = px(12)  # equals the end radius of a 24px pill, so the text starts where the curve ends

    def __init__(self, parent: tk.Misc, text: str, kind: str, ground: str | None = None):
        """Build the pill for one of PILL_KINDS; ground is the color behind it (default: the parent's)."""
        self._ground = ground or background_of(parent)
        super().__init__(parent, background=self._ground, highlightthickness=0, borderwidth=0)
        self._font = bold("caption")
        self.text, self.kind = "", ""
        self.set(text, kind)

    def set(self, text: str, kind: str) -> None:
        """Change the pill's words and kind, resizing it to fit."""
        fill, color = pill_colors(kind, self._ground)
        self.text, self.kind = text, kind
        height = max(px(24), linespace(self, self._font) + px(8))
        width = measure(self, self._font, text) + 2 * self.PAD_X
        self.configure(width=width, height=height)
        self.delete("all")
        draw_round(self, (0, 0, width, height), height / 2, fill)
        self.create_text(width / 2, height / 2, text=text, fill=color, font=self._font)


# ---------------------------------------------------------------- Button


class Button(tk.Canvas):
    """A rounded button with hover, pressed, disabled and keyboard-focus states and an optional shortcut hint.

    The canvas is FOCUS_GAP pixels larger than the visible shape on every side; that margin holds the focus ring.
    """

    HEIGHT = px(40)       # visible shape; with the focus margin the widget is 48 tall
    PAD_X = px(16)        # space between the shape's left edge and the label (and the right edge without a cap)
    HINT_GAP = px(12)     # space between the label and the shortcut key cap
    CAP_EDGE = px(12)     # space between the key cap and the shape's right edge
    CAP_HEIGHT = px(20)   # shortcut key cap
    KEY_DEBOUNCE_MS = 750  # a key activation this soon after the last one is a held key repeating, not a new press

    def __init__(self, parent: tk.Misc, text: str, kind: str = "primary", command=None,
                 shortcut: str | None = None, ground: str | None = None):
        """Build the button; command runs on click release inside it, or once per Space/Return press while focused."""
        if kind not in BUTTON_KINDS:
            raise ValueError(f"Unknown button kind {kind!r}; use one of {', '.join(BUTTON_KINDS)}")
        super().__init__(parent, background=ground or background_of(parent), highlightthickness=0, borderwidth=0,
                         takefocus=1, cursor=hand_cursor(parent))
        self.kind, self.command, self.shortcut = kind, command, shortcut
        self._text = text
        self._font, self._hint_font = bold("body"), theme.font("caption")
        self._enabled, self._hover, self._pressed, self._focused = True, False, False, False
        self._flash_job = None
        self._last_key_ms: float | None = None  # time of the latest Space/Return/Enter press seen, fired or not
        self.clock = time.monotonic  # seconds; used when an event carries no time, and swappable in tests
        self.fill = ""  # the shape's current fill color, kept for tests and for screens that want to match it
        self.bind("<Enter>", lambda _e: self._set_hover(True))
        self.bind("<Leave>", lambda _e: self._set_hover(False))
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<B1-Motion>", lambda e: self._set_hover(self._inside(e.x, e.y)))
        self.bind("<ButtonRelease-1>", self._on_release)
        for key in ("Return", "KP_Enter", "space"):
            self.bind(f"<KeyPress-{key}>", self._on_key)
        self.bind("<FocusIn>", lambda _e: self._set_focus(True))
        self.bind("<FocusOut>", lambda _e: self._set_focus(False))
        self.bind("<Configure>", self._redraw)
        self._resize()

    # --- public

    @property
    def has_focus_ring(self) -> bool:
        """Return True while the focus ring is drawn (keyboard focus on an enabled button)."""
        return self._focused and self._enabled

    def invoke(self):
        """Run the command if the button is enabled, returning what it returns."""
        if self._enabled and self.command is not None:
            return self.command()
        return None

    def set_text(self, text: str) -> None:
        """Change the label and resize the button to fit it."""
        self._text = text
        self._resize()

    def set_enabled(self, enabled: bool) -> None:
        """Enable or disable the button; a disabled button ignores clicks and keys and leaves the Tab order."""
        self._enabled = bool(enabled)
        self._pressed = self._hover = False
        self.configure(takefocus=1 if self._enabled else 0, cursor=hand_cursor(self) if self._enabled else "")
        self._redraw()

    def destroy(self) -> None:
        """Cancel the pending key-press flash, then destroy the widget."""
        if self._flash_job is not None:
            self.after_cancel(self._flash_job)
            self._flash_job = None
        super().destroy()

    # --- events

    def _inside(self, x: int, y: int) -> bool:
        """Return True when a pointer position is over the widget."""
        return 0 <= x < self.winfo_width() and 0 <= y < self.winfo_height()

    def _set_hover(self, hover: bool) -> None:
        """Record whether the pointer is over the button and repaint."""
        self._hover = hover
        self._redraw()

    def _set_focus(self, focused: bool) -> None:
        """Record keyboard focus and repaint the focus ring."""
        self._focused = focused
        self._redraw()

    def _on_press(self, _event) -> None:
        """Show the pressed state; nothing runs until the release."""
        if self._enabled:
            self._pressed = True
            self._redraw()

    def _on_release(self, event) -> None:
        """Run the command when a press is released still inside the button."""
        was_pressed, inside = self._pressed, self._inside(event.x, event.y)
        self._pressed, self._hover = False, inside
        self._redraw()
        if was_pressed and inside:
            self.invoke()

    def _is_repeat(self, event) -> bool:
        """Return True when a key press comes within KEY_DEBOUNCE_MS of the previous one (a held key repeating).

        Tk sends a release before every repeated press of a held key, so presses are told apart by time alone.
        Each repeat restarts the window, so holding a key for any length of time fires the command once.
        """
        now = event.time if event.time else self.clock() * 1000
        repeat = self._last_key_ms is not None and 0 <= now - self._last_key_ms < self.KEY_DEBOUNCE_MS
        self._last_key_ms = now
        return repeat

    def _on_key(self, event) -> str:
        """Flash the pressed state and run the command for a fresh press of Space, Return or keypad Enter."""
        if self._is_repeat(event) or not self._enabled:
            return "break"
        self._pressed = True
        self._redraw()
        if self._flash_job is not None:
            self.after_cancel(self._flash_job)
        self._flash_job = self.after(110, self._end_flash)
        self.invoke()
        return "break"

    def _end_flash(self) -> None:
        """Return from the key-press flash to the resting look."""
        self._flash_job = None
        self._pressed = False
        self._redraw()

    # --- drawing

    def _cap_width(self) -> int:
        """Return the width of the shortcut key cap, or 0 without a shortcut."""
        if not self.shortcut:
            return 0
        return max(self.CAP_HEIGHT, measure(self, self._hint_font, self.shortcut) + px(8))

    def _resize(self) -> None:
        """Ask for exactly the room the label (and key cap) need, plus padding and the focus margin."""
        cap = self._cap_width()
        right = self.HINT_GAP + cap + self.CAP_EDGE if cap else self.PAD_X
        shape = self.PAD_X + measure(self, self._font, self._text) + right
        self.configure(width=shape + 2 * FOCUS_GAP, height=self.HEIGHT + 2 * FOCUS_GAP)
        self._redraw()

    def _state_colors(self) -> tuple[str, str, str]:
        """Return (fill, outline, label) for the current kind and state."""
        c = colors()
        down = self._pressed and self._hover  # held down with the pointer still on it
        over = self._hover or self._pressed
        if not self._enabled:
            if self.kind == "primary":
                return c["accent_disabled"], c["accent_disabled"], c["accent_disabled_label"]
            return c["bg"], c["border"], c["muted_text"]
        if self.kind == "primary":
            if down:
                fill = c["accent_pressed"]
            elif over:
                fill = c["accent_active"]
            else:
                fill = c["accent_fill"]
            return fill, fill, c["accent_label"]
        if self.kind == "secondary":
            if down:
                fill = c["border"]
            elif over:
                fill = c["hover"]
            else:
                fill = c["surface"]
            return fill, c["input_border"], c["button_text"]
        # danger: an outline at rest, filled once the pointer is on it
        if down:
            return c["danger_pressed"], c["danger_pressed"], c["danger_label"]
        if over:
            return c["danger_fill"], c["danger_fill"], c["danger_label"]
        return c["surface"], c["danger_fill"], c["danger_text"]

    def _hint_color(self, fill: str, label: str) -> str:
        """Return the shortcut digit color: muted on the quiet secondary button, the label color elsewhere."""
        if self.kind == "secondary" and self._enabled:
            return strong(colors()["muted_text"], fill, colors()["text"])
        return label

    def _redraw(self, _event=None) -> None:
        """Repaint the shape, label, key cap and focus ring for the current size and state."""
        self.delete("all")
        width = self.winfo_width() if self.winfo_width() > 1 else int(self.cget("width"))
        height = self.winfo_height() if self.winfo_height() > 1 else int(self.cget("height"))
        fill, outline, label = self._state_colors()
        self.fill = fill
        g = FOCUS_GAP
        if self.has_focus_ring:  # 2px ring on the widget's edge, leaving a 2px clear gap around the shape
            draw_round(self, stroke_box(0, 0, width, height, 2), BUTTON_RADIUS + g - 1, "", colors()["focus_border"], 2)
        shape = stroke_box(g, g, width - g, height - g, 1)
        draw_round(self, shape, BUTTON_RADIUS - 0.5, fill, outline)
        middle = height / 2
        text_right = width - g - self.PAD_X
        cap = self._cap_width()
        if cap:
            cap_right = width - g - self.CAP_EDGE
            cap_left = cap_right - cap
            hint = self._hint_color(fill, label)
            cap_top = round(middle - self.CAP_HEIGHT / 2)
            box = stroke_box(cap_left, cap_top, cap_right, cap_top + self.CAP_HEIGHT, 1)
            draw_round(self, box, px(3.5), "", theme.tint(hint, 0.6, toward=fill))
            self.create_text((cap_left + cap_right) / 2, middle, text=self.shortcut, fill=hint, font=self._hint_font)
            text_right = cap_left - self.HINT_GAP
        text_left = g + self.PAD_X
        self.create_text((text_left + text_right) / 2, middle, text=self._text, fill=label, font=self._font)


# ---------------------------------------------------------------- KpiTile


class KpiTile(Card):
    """A Card showing one big number with a muted label under it."""

    def __init__(self, parent: tk.Misc, value: str, label: str, padding: int = px(16), ground: str | None = None,
                 border: bool = True, hover: bool = False):
        """Build the tile with its starting value and label."""
        super().__init__(parent, padding=padding, ground=ground, border=border, hover=hover)
        c = colors()
        common = dict(background=c["surface"], anchor="w", justify="left", borderwidth=0,
                      highlightthickness=0, padx=0, pady=0)
        self.value_label = tk.Label(self.body, text=value, font=theme.font("display"), foreground=c["text"], **common)
        self.caption_label = tk.Label(self.body, text=label, font=theme.font("caption"),
                                      foreground=c["muted_text"], **common)
        set_text(self.caption_label, label)
        self.value_label.pack(fill="x")
        self.caption_label.pack(fill="x", pady=(px(4), 0))
        self.value_label.bind("<Configure>", lambda _e: self._fit_value())

    def set(self, value: str, label: str | None = None) -> None:
        """Show a new value, and a new label when one is given."""
        self.value_label.configure(text=value)
        if label is not None:
            set_text(self.caption_label, label)
        self._fit_value()

    def _fit_value(self) -> None:
        """Use the display size, stepping it down until the number fits the tile (a wide font in a narrow tile)."""
        family, size, weight = theme.font("display")
        room = self.value_label.winfo_width()
        text = self.value_label.cget("text")
        while room > 1 and size > theme.font("section")[1] and measure(self, (family, size, weight), text) > room:
            size -= 1
        if self.value_label.cget("font") != f"{{{family}}} {size} {weight}":
            self.value_label.configure(font=(family, size, weight))
