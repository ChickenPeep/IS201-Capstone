"""The Toast: a small non-blocking banner that confirms the coordinator's own actions, then leaves by itself."""
from __future__ import annotations

import math
import tkinter as tk

from freight_desk.gui import drawing, theme
from freight_desk.gui.drawing import CARD_RADIUS, background_of, bold, colors, draw_round, pill_colors, stroke_box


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
        # The timer the animation runs on; tests swap in a fake one so they never wait on real time.
        self.schedule, self.unschedule = root.after, root.after_cancel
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
            self.pending = self.schedule(self.FRAME_MS, self._step, frame + 1, entering)
        elif entering:
            self.pending = self.schedule(self.HOLD_MS, self._step, 0, False)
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
                key = colors()["bg"]  # a color the banner itself never paints
                window.attributes("-transparentcolor", key)
                return key
        except tk.TclError:
            pass
        return background_of(self.root)

    def _draw(self, text: str, kind: str) -> tuple[int, int]:
        """Paint the banner (glyph in a soft circle, then the message) and return its size."""
        c = colors()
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
        background = draw_round(canvas, stroke_box(0, 0, width, height, 1), CARD_RADIUS - 0.5,
                                 c["surface"], c["input_border"])
        middle = height / 2
        circle = canvas.create_oval(self.PAD, middle - self.DOT / 2, self.PAD + self.DOT, middle + self.DOT / 2,
                                    fill=soft, outline="")
        glyph = canvas.create_text(self.PAD + self.DOT / 2, middle, text=self.GLYPHS[kind], fill=strong,
                                   font=bold("body"))
        canvas.tag_lower(background)
        canvas.tag_raise(circle, background)
        canvas.tag_raise(glyph, circle)
        canvas.configure(width=width, height=height)
        return int(width), int(height)
