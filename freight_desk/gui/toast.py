"""The Toast: a small non-blocking banner that confirms the coordinator's own actions, then leaves by itself."""
from __future__ import annotations

import math
import tkinter as tk

from freight_desk.gui import drawing, theme
from freight_desk.gui.drawing import CARD_RADIUS, background_of, bold, colors, draw_round, pill_colors, stroke_box
from freight_desk.gui.scale import px


class Toast:
    """A small banner drawn inside the window (at a spot the window chooses), which slides and fades in, then leaves.

    It is a canvas placed over the window rather than a window of its own: a separate borderless window gets the
    system's own (much larger) corner rounding on macOS and can't show see-through corners there. The corners are
    painted in the colors underneath them, and the fade blends the banner's colors from the color underneath.
    """

    FADE_MS = 200     # length of the slide/fade in, and of the slide/fade out
    HOLD_MS = 2400    # how long the banner stays fully shown
    FRAME_MS = 16     # one animation frame (about 60 per second)
    RISE = px(12)         # how far the banner slides up as it arrives
    MARGIN = px(24)       # gap to the window's right and bottom edges
    PAD = px(16)          # padding inside the banner, left and right
    PAD_Y = px(12)        # least padding above and below the message; the height then rounds up to the 8px grid
    DOT = px(24)          # the glyph's soft circle
    GLYPH_GAP = px(12)    # circle to message
    MAX_TEXT = px(360)    # longer messages wrap onto more lines
    GLYPHS = {"ok": "✓", "info": "i", "danger": "!"}
    _PILL_KIND = {"ok": "booked", "info": "fixed", "danger": "needs_you"}

    def __init__(self, root: tk.Misc, anchor=None):
        """Prepare a toast for this window; nothing is shown until show().

        anchor() may return (right x, middle y) in window pixels for where the banner should sit (a spot with no
        controls under it); without it the banner sits at the window's bottom-right.
        """
        self.root = root
        self.anchor = anchor
        # The timer the animation runs on; tests swap in a fake one so they never wait on real time.
        self.schedule, self.unschedule = root.after, root.after_cancel
        self.window: tk.Canvas | None = None  # the banner while it is shown
        self.pending: str | None = None  # id of the next scheduled step, or None when idle
        self.text = ""
        self._ground = ""
        self._target = (0, 0, 0, 0)
        self._fading: list[tuple[int, str, str]] = []  # (item, option, final color) that the fade blends in
        self._text_height = 0  # the message's height, from the last _measure

    def show(self, text: str, kind: str = "ok") -> None:
        """Show text as a banner (kind ok, info or danger), replacing any banner already showing."""
        if kind not in self.GLYPHS:
            raise ValueError(f"Unknown toast kind {kind!r}; use ok, info or danger")
        self._hide()  # a newer message replaces the old banner outright
        self.text = text
        self.root.update_idletasks()  # measure the window as it is now
        self._open_canvas()
        width, height = self._measure(text)
        if self.anchor is not None:
            right, middle, *rest = self.anchor()
            if rest:  # a lowest edge the banner must stay above (the work under a title row): trim the padding
                room = round(2 * (rest[0] - middle))  # to fit, as long as the message keeps a little air around it
                if self._text_height + px(8) <= room < height:
                    height = room
            x, y = round(right - width), round(middle - height / 2)
        else:
            x = self.root.winfo_width() - self.MARGIN - width
            y = self.root.winfo_height() - self.MARGIN - height
        self._target = (width, height, x, y)
        self._draw(text, kind)
        if drawing.REDUCED_MOTION:
            self._place(0, 1.0)
            self.pending = self.schedule(self.HOLD_MS, self._hide)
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
                self.unschedule(self.pending)
            except tk.TclError:
                pass  # the window is already being torn down
            self.pending = None

    def _alive(self) -> bool:
        """Return True while the banner still exists."""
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
            self.pending = self.schedule(self.FRAME_MS, self._step, frame + 1, entering)
        elif entering:
            self.pending = self.schedule(self.HOLD_MS, self._step, 0, False)
        else:
            self._hide()

    def _hide(self) -> None:
        """Cancel what is scheduled and remove the banner."""
        self._cancel()
        banner, self.window = self.window, None
        if banner is not None and banner.winfo_exists():
            banner.destroy()

    def _on_destroyed(self, event, path: str) -> None:
        """Forget the banner and stop its animation when something else destroys it (e.g. a screen rebuild)."""
        if str(event.widget) == path and self.window is not None and str(self.window) == path:
            self.window = None
            self._cancel()

    def _place(self, offset: float, opacity: float) -> None:
        """Put the banner offset pixels below its resting spot, on top of the window, at this opacity (0..1)."""
        if not self._alive():
            return
        width, height, x, y = self._target
        self.window.place(x=x, y=round(y + offset), width=width, height=height)
        tk.Misc.tkraise(self.window)  # the widget, above its siblings (Canvas.lift would raise an item)
        for item, option, final in self._fading:
            self.window.itemconfigure(item, **{option: theme.tint(final, 1 - opacity, toward=self._ground)})

    # --- drawing

    def _open_canvas(self) -> None:
        """Create a fresh, not yet placed banner canvas over the window."""
        canvas = tk.Canvas(self.root, background=colors()["bg"], highlightthickness=0, borderwidth=0)
        self.window = canvas
        path = str(canvas)
        canvas.bind("<Destroy>", lambda event: self._on_destroyed(event, path))

    def _under(self, fx: float, fy: float) -> str:
        """Return the color the window shows at a point of the banner's resting box (as fractions of its size)."""
        width, height, x, y = self._target
        point = (self.root.winfo_rootx() + x + round(fx * (width - 1)),
                 self.root.winfo_rooty() + y + round(fy * (height - 1)))
        widget = self.root.winfo_containing(*point)
        if widget is None or widget is self.window:
            return colors()["bg"]
        return background_of(widget)

    def _measure(self, text: str) -> tuple[int, int]:
        """Return the banner's width and height for a message."""
        probe = self.window.create_text(0, 0, text=text, anchor="nw", font=theme.font("body"), width=self.MAX_TEXT)
        _left, _top, right, text_height = self.window.bbox(probe)
        self.window.delete(probe)
        self._text_height = text_height
        width =self.PAD + self.DOT + self.GLYPH_GAP + right + self.PAD
        grid = px(8)
        height = max(px(48), math.ceil((text_height + 2 * self.PAD_Y) / grid) * grid)
        return int(width), int(height)

    def _draw(self, text: str, kind: str) -> None:
        """Paint the banner: corners in the colors underneath, the rounded panel, the glyph and the message."""
        c = colors()
        canvas = self.window
        canvas.delete("all")
        width, height, _x, _y = self._target
        self._ground = self._under(0.5, 0.5)
        canvas.configure(background=self._ground)
        r = CARD_RADIUS
        for fx, fy in ((0, 0), (1, 0), (0, 1), (1, 1)):  # what shows past each rounded corner
            left, top = fx * (width - r), fy * (height - r)
            canvas.create_rectangle(left, top, left + r, top + r, fill=self._under(fx, fy), outline="")
        soft, strong = pill_colors(self._PILL_KIND[kind], c["surface"])
        panel = draw_round(canvas, stroke_box(0, 0, width, height, 1), CARD_RADIUS - 0.5, c["surface"],
                           c["input_border"])
        middle = height / 2
        circle = canvas.create_oval(self.PAD, middle - self.DOT / 2, self.PAD + self.DOT, middle + self.DOT / 2,
                                    fill=soft, outline="")
        glyph = canvas.create_text(self.PAD + self.DOT / 2, middle, text=self.GLYPHS[kind], fill=strong,
                                   font=bold("body"))
        message = canvas.create_text(self.PAD + self.DOT + self.GLYPH_GAP, middle, text=text, anchor="w",
                                     fill=c["text"], font=theme.font("body"), width=self.MAX_TEXT)
        self._fading = [(panel, "fill", c["surface"]), (panel, "outline", c["input_border"]),
                        (circle, "fill", soft), (glyph, "fill", strong), (message, "fill", c["text"])]
