"""Freight Desk's hand-drawn component kit (cards, pills, buttons, KPI tiles, toasts), styled only from theme.py."""
from __future__ import annotations

import math
import time
import tkinter as tk
from functools import lru_cache

from freight_desk.gui import theme

REDUCED_MOTION = False  # True makes toasts appear and disappear at once, with no slide or fade

# Spacing rule: gaps between components and panel padding are multiples of 8; spacing inside one
# component (label to key cap, glyph to text, a pill's side padding) may take a 4px half-step (4, 12).
CARD_RADIUS = 10
BUTTON_RADIUS = 8
FOCUS_GAP = 4  # clear margin around every Button that holds its focus ring, so focusing never moves the layout

PILL_KINDS = ("booked", "needs_you", "held", "cancelled", "dropped", "fixed")
# Which palette color each pill kind is built from.
_PILL_BASE = {
    "booked": "ok_text", "needs_you": "danger_text", "held": "muted_text",
    "cancelled": "muted_text", "dropped": "muted_text", "fixed": "accent",
}
BUTTON_KINDS = ("primary", "secondary", "danger")


# ---------------------------------------------------------------- helpers


def enable_hidpi() -> None:
    """Ask Windows to draw this program at full resolution so text isn't blurry; does nothing elsewhere."""
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        pass


@lru_cache(maxsize=None)
def _palette_for(name: str) -> dict:
    """Return theme.palette(name), computed once per preset because it runs contrast searches."""
    return theme.palette(name)


def _colors() -> dict:
    """Return the derived colors of the preset the window was styled with."""
    return _palette_for(theme.active_name())


def _bold(kind: str) -> tuple:
    """Return the theme font of this kind in bold, e.g. for button labels."""
    family, size = theme.font(kind)[:2]
    return (family, size, "bold")


def _measure(widget: tk.Misc, font: tuple, text: str) -> int:
    """Return how many pixels wide text is in this font."""
    return int(widget.tk.call("font", "measure", font, text))


def _linespace(widget: tk.Misc, font: tuple) -> int:
    """Return the height of one line of this font in pixels."""
    return int(widget.tk.call("font", "metrics", font, "-linespace"))


def _background_of(widget: tk.Misc) -> str:
    """Return the background color a widget paints as #RRGGBB, or the page color for ttk widgets that have none."""
    try:
        color = widget.cget("background")
        red, green, blue = (value // 257 for value in widget.winfo_rgb(color))
    except tk.TclError:
        return _colors()["bg"]
    return "#{:02X}{:02X}{:02X}".format(red, green, blue)


def _hand_cursor(widget: tk.Misc) -> str:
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


def _draw_round(canvas: tk.Canvas, box: tuple, radius: float, fill: str, outline: str = "", width: int = 1) -> int:
    """Draw one rounded rectangle on a canvas and return its item id."""
    return canvas.create_polygon(rounded_rect_points(*box, radius), fill=fill, outline=outline, width=width)


def _stroke_box(left: int, top: int, right: int, bottom: int, line: int) -> tuple:
    """Return the coordinates for a line of this width whose outer edge is exactly the given pixel box.

    Tk paints a 1px line on the pixel just right of / below its coordinate (macOS shifts it half a pixel),
    and a 2px line one pixel either side, so the far edges sit one pixel in from right and bottom.
    """
    near = line // 2
    return (left + near, top + near, right - 1 - (line - 1) // 2, bottom - 1 - (line - 1) // 2)


def _strong(color: str, background: str, toward: str) -> str:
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
    colors = theme.palette(name) if name else _colors()
    base = colors[_PILL_BASE[kind]]
    fill = theme.tint(base, 0.86, toward=background)
    return fill, _strong(base, fill, colors["text"])


# ---------------------------------------------------------------- Card


class Card(tk.Frame):
    """A rounded SURFACE panel with a 1px border; put its contents in card.body."""

    def __init__(self, parent: tk.Misc, padding: int = 16, ground: str | None = None, **kwargs):
        """Build the card; padding is the space from border to card.body (at least 4), ground the color behind it."""
        ground = ground or _background_of(parent)
        super().__init__(parent, background=ground, **kwargs)
        self._selected = False
        self._canvas = tk.Canvas(self, background=ground, highlightthickness=0, borderwidth=0, width=1, height=1)
        self._canvas.place(x=0, y=0, relwidth=1, relheight=1)
        self.body = tk.Frame(self, background=_colors()["surface"])
        inset = max(padding, 4)
        self.body.pack(fill="both", expand=True, padx=inset, pady=inset)
        self._canvas.bind("<Configure>", self._redraw)

    @property
    def border_color(self) -> str:
        """Return the border color: ACCENT when selected, the quiet BORDER otherwise."""
        return _colors()["focus_border"] if self._selected else _colors()["border"]

    def set_selected(self, selected: bool) -> None:
        """Show or hide the selected state (a 2px accent border)."""
        self._selected = bool(selected)
        self._redraw()

    def _redraw(self, _event=None) -> None:
        """Repaint the rounded surface to fill the card's current size."""
        canvas = self._canvas
        canvas.delete("all")
        width, height = canvas.winfo_width(), canvas.winfo_height()
        line = 2 if self._selected else 1
        box = _stroke_box(0, 0, width, height, line)
        _draw_round(canvas, box, CARD_RADIUS - line / 2, _colors()["surface"], self.border_color, line)


# ---------------------------------------------------------------- Pill


class Pill(tk.Canvas):
    """A fully rounded status chip with a soft tinted background and strong readable text."""

    PAD_X = 12  # equals the end radius of a 24px pill, so the text starts where the curve ends

    def __init__(self, parent: tk.Misc, text: str, kind: str, ground: str | None = None):
        """Build the pill for one of PILL_KINDS; ground is the color behind it (default: the parent's)."""
        self._ground = ground or _background_of(parent)
        super().__init__(parent, background=self._ground, highlightthickness=0, borderwidth=0)
        self._font = _bold("caption")
        self.text, self.kind = "", ""
        self.set(text, kind)

    def set(self, text: str, kind: str) -> None:
        """Change the pill's words and kind, resizing it to fit."""
        fill, color = pill_colors(kind, self._ground)
        self.text, self.kind = text, kind
        height = max(24, _linespace(self, self._font) + 8)
        width = _measure(self, self._font, text) + 2 * self.PAD_X
        self.configure(width=width, height=height)
        self.delete("all")
        _draw_round(self, (0, 0, width, height), height / 2, fill)
        self.create_text(width / 2, height / 2, text=text, fill=color, font=self._font)


# ---------------------------------------------------------------- Button


class Button(tk.Canvas):
    """A rounded button with hover, pressed, disabled and keyboard-focus states and an optional shortcut hint.

    The canvas is FOCUS_GAP pixels larger than the visible shape on every side; that margin holds the focus ring.
    """

    HEIGHT = 40       # visible shape; with the focus margin the widget is 48 tall
    PAD_X = 16        # space between the shape's left edge and the label (and the right edge without a cap)
    HINT_GAP = 12     # space between the label and the shortcut key cap
    CAP_EDGE = 12     # space between the key cap and the shape's right edge
    CAP_HEIGHT = 20   # shortcut key cap
    KEY_DEBOUNCE_MS = 500  # a key activation this soon after the last one is a held key repeating, not a new press

    def __init__(self, parent: tk.Misc, text: str, kind: str = "primary", command=None,
                 shortcut: str | None = None, ground: str | None = None):
        """Build the button; command runs on click release inside it, or once per Space/Return press while focused."""
        if kind not in BUTTON_KINDS:
            raise ValueError(f"Unknown button kind {kind!r}; use one of {', '.join(BUTTON_KINDS)}")
        super().__init__(parent, background=ground or _background_of(parent), highlightthickness=0, borderwidth=0,
                         takefocus=1, cursor=_hand_cursor(parent))
        self.kind, self.command, self.shortcut = kind, command, shortcut
        self._text = text
        self._font, self._hint_font = _bold("body"), theme.font("caption")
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
        self.configure(takefocus=1 if self._enabled else 0, cursor=_hand_cursor(self) if self._enabled else "")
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
        return max(self.CAP_HEIGHT, _measure(self, self._hint_font, self.shortcut) + 8)

    def _resize(self) -> None:
        """Ask for exactly the room the label (and key cap) need, plus padding and the focus margin."""
        cap = self._cap_width()
        right = self.HINT_GAP + cap + self.CAP_EDGE if cap else self.PAD_X
        shape = self.PAD_X + _measure(self, self._font, self._text) + right
        self.configure(width=shape + 2 * FOCUS_GAP, height=self.HEIGHT + 2 * FOCUS_GAP)
        self._redraw()

    def _state_colors(self) -> tuple[str, str, str]:
        """Return (fill, outline, label) for the current kind and state."""
        c = _colors()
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
            return _strong(_colors()["muted_text"], fill, _colors()["text"])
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
            _draw_round(self, _stroke_box(0, 0, width, height, 2), BUTTON_RADIUS + g - 1, "", _colors()["focus_border"], 2)
        shape = _stroke_box(g, g, width - g, height - g, 1)
        _draw_round(self, shape, BUTTON_RADIUS - 0.5, fill, outline)
        middle = height / 2
        text_right = width - g - self.PAD_X
        cap = self._cap_width()
        if cap:
            cap_right = width - g - self.CAP_EDGE
            cap_left = cap_right - cap
            hint = self._hint_color(fill, label)
            cap_top = round(middle - self.CAP_HEIGHT / 2)
            box = _stroke_box(cap_left, cap_top, cap_right, cap_top + self.CAP_HEIGHT, 1)
            _draw_round(self, box, 3.5, "", theme.tint(hint, 0.6, toward=fill))
            self.create_text((cap_left + cap_right) / 2, middle, text=self.shortcut, fill=hint, font=self._hint_font)
            text_right = cap_left - self.HINT_GAP
        text_left = g + self.PAD_X
        self.create_text((text_left + text_right) / 2, middle, text=self._text, fill=label, font=self._font)


# ---------------------------------------------------------------- KpiTile


class KpiTile(Card):
    """A Card showing one big number with a muted label under it."""

    def __init__(self, parent: tk.Misc, value: str, label: str, padding: int = 16, ground: str | None = None):
        """Build the tile with its starting value and label."""
        super().__init__(parent, padding=padding, ground=ground)
        c = _colors()
        common = dict(background=c["surface"], anchor="w", justify="left", borderwidth=0,
                      highlightthickness=0, padx=0, pady=0)
        self.value_label = tk.Label(self.body, text=value, font=theme.font("display"), foreground=c["text"], **common)
        self.caption_label = tk.Label(self.body, text=label, font=theme.font("caption"),
                                      foreground=c["muted_text"], **common)
        self.value_label.pack(fill="x")
        self.caption_label.pack(fill="x", pady=(4, 0))

    def set(self, value: str, label: str | None = None) -> None:
        """Show a new value, and a new label when one is given."""
        self.value_label.configure(text=value)
        if label is not None:
            self.caption_label.configure(text=label)


# ---------------------------------------------------------------- Toast


class Toast:
    """A small non-blocking banner at the window's bottom-right that slides and fades in, waits, then leaves."""

    FADE_MS = 200     # length of the slide/fade in, and of the slide/fade out
    HOLD_MS = 2400    # how long the banner stays fully shown
    FRAME_MS = 16     # one animation frame (about 60 per second)
    RISE = 12         # how far the banner slides up as it arrives
    MARGIN = 24       # gap to the window's right and bottom edges
    PAD = 16          # padding inside the banner, left and right
    PAD_Y = 12        # least padding above and below the message; the height then rounds up to the 8px grid
    DOT = 24          # the glyph's soft circle
    GLYPH_GAP = 12    # circle to message
    MAX_TEXT = 360    # longer messages wrap onto more lines
    GLYPHS = {"ok": "\u2713", "info": "i", "danger": "!"}
    _PILL_KIND = {"ok": "booked", "info": "fixed", "danger": "needs_you"}

    def __init__(self, root: tk.Misc):
        """Prepare a toast for this window; nothing is shown until show()."""
        self.root = root
        self.window: tk.Toplevel | None = None
        self.canvas: tk.Canvas | None = None
        self.pending: str | None = None  # id of the next scheduled step, or None when idle
        self.text = ""
        self._ground = ""
        self._can_fade = True
        self._target = (0, 0, 0, 0)

    def show(self, text: str, kind: str = "ok") -> None:
        """Show text as a banner (kind ok, info or danger), replacing any banner already showing."""
        if kind not in self.GLYPHS:
            raise ValueError(f"Unknown toast kind {kind!r}; use ok, info or danger")
        self._hide()  # a newer message replaces the old banner outright
        self.text = text
        self.root.update_idletasks()  # measure the window now, before a banner exists that an idle pass could map
        right = self.root.winfo_rootx() + self.root.winfo_width() - self.MARGIN
        bottom = self.root.winfo_rooty() + self.root.winfo_height() - self.MARGIN
        self._open_window()
        width, height = self._draw(text, kind)
        self.window.update_idletasks()  # map the drawn banner while it is still invisible (macOS needs this to paint it)
        self._target = (width, height, right - width, bottom - height)
        if REDUCED_MOTION:
            self._place(0, 1.0)
            self.pending = self.root.after(self.HOLD_MS, self._hide)
            return
        self._place(self.RISE, 0.0)
        self._step(0, entering=True)

    def destroy(self) -> None:
        """Cancel any pending step and remove the banner."""
        self._hide()

    # --- animation

    def _cancel(self) -> None:
        """Cancel the next scheduled step, if any."""
        if self.pending is not None:
            try:
                self.root.after_cancel(self.pending)
            except tk.TclError:
                pass  # the window is already being torn down
            self.pending = None

    def _alive(self) -> bool:
        """Return True while the banner window still exists."""
        return self.window is not None and bool(self.window.winfo_exists())

    def _step(self, frame: int, entering: bool) -> None:
        """Draw one animation frame and schedule the next one, the hold, or the hide."""
        self.pending = None
        if not self._alive():
            return
        frames = max(1, round(self.FADE_MS / self.FRAME_MS))
        progress = frame / frames
        if entering:
            eased = 1 - (1 - progress) ** 3  # ease out: quick start, gentle landing
            self._place(self.RISE * (1 - eased), eased)
        else:
            eased = progress ** 2  # ease in: gentle start, quick exit
            self._place(self.RISE * eased, 1 - eased)
        if frame < frames:
            self.pending = self.root.after(self.FRAME_MS, self._step, frame + 1, entering)
        elif entering:
            self.pending = self.root.after(self.HOLD_MS, self._step, 0, False)
        else:
            self._hide()

    def _hide(self) -> None:
        """Cancel what is scheduled and remove the banner window (never withdraw: on macOS that blackens the clear corners)."""
        self._cancel()
        window, self.window, self.canvas = self.window, None, None
        if window is not None and window.winfo_exists():
            window.destroy()

    def _on_destroyed(self, event, path: str) -> None:
        """Forget the banner and stop its animation when something else destroys its window (e.g. a screen rebuild)."""
        if str(event.widget) == path and self.window is not None and str(self.window) == path:
            self.window, self.canvas = None, None
            self._cancel()

    def _place(self, offset: float, alpha: float) -> None:
        """Move the banner offset pixels below its resting spot and set its opacity where the platform allows."""
        if not self._alive():
            return
        width, height, x, y = self._target
        self.window.geometry(f"{width}x{height}+{x}+{round(y + offset)}")
        self._set_alpha(alpha)

    def _set_alpha(self, alpha: float) -> None:
        """Set the banner's opacity, remembering when the platform can't, so it then only slides."""
        if not self._can_fade:
            return
        try:
            self.window.attributes("-alpha", alpha)
        except tk.TclError:
            self._can_fade = False

    # --- window and drawing

    def _open_window(self) -> None:
        """Create a fresh borderless banner window that starts invisible, so it can never flash at a default spot."""
        window = tk.Toplevel(self.root)
        self.window = window
        window.overrideredirect(True)
        self._set_alpha(0.0)
        if window.tk.call("tk", "windowingsystem") != "aqua":
            # Where -alpha may do nothing (X11 without a compositor) the first map happens off-screen instead.
            # Not on macOS: a geometry set before the first map leaves the banner blank there.
            window.geometry("+-10000+-10000")
        window.transient(self.root)
        self._ground = self._clear_corners(window)
        self.canvas = tk.Canvas(window, background=self._ground, highlightthickness=0, borderwidth=0)
        self.canvas.pack(fill="both", expand=True)
        path = str(window)
        window.bind("<Destroy>", lambda event: self._on_destroyed(event, path))

    def _clear_corners(self, window: tk.Toplevel) -> str:
        """Make the window see-through outside the rounded banner where the platform allows; return the canvas background."""
        system = window.tk.call("tk", "windowingsystem")
        try:
            if system == "aqua":
                window.attributes("-transparent", True)
                window.configure(background="systemTransparent")
                return "systemTransparent"
            if system == "win32":
                key = _colors()["bg"]  # a color the banner itself never paints
                window.attributes("-transparentcolor", key)
                return key
        except tk.TclError:
            pass
        return _background_of(self.root)

    def _draw(self, text: str, kind: str) -> tuple[int, int]:
        """Paint the banner (glyph in a soft circle, then the message) and return its size."""
        c = _colors()
        canvas = self.canvas
        canvas.delete("all")
        soft, strong = pill_colors(self._PILL_KIND[kind], c["surface"])
        text_x = self.PAD + self.DOT + self.GLYPH_GAP
        message = canvas.create_text(text_x, 0, text=text, anchor="nw", fill=c["text"],
                                     font=theme.font("body"), width=self.MAX_TEXT)
        _left, _top, right, text_height = canvas.bbox(message)
        width = right + self.PAD
        height = max(48, math.ceil((text_height + 2 * self.PAD_Y) / 8) * 8)
        canvas.coords(message, text_x, (height - text_height) / 2)
        background = _draw_round(canvas, _stroke_box(0, 0, width, height, 1), CARD_RADIUS - 0.5,
                                 c["surface"], c["input_border"])
        middle = height / 2
        circle = canvas.create_oval(self.PAD, middle - self.DOT / 2, self.PAD + self.DOT, middle + self.DOT / 2,
                                    fill=soft, outline="")
        glyph = canvas.create_text(self.PAD + self.DOT / 2, middle, text=self.GLYPHS[kind], fill=strong,
                                   font=_bold("body"))
        canvas.tag_lower(background)
        canvas.tag_raise(circle, background)
        canvas.tag_raise(glyph, circle)
        canvas.configure(width=width, height=height)
        return int(width), int(height)
