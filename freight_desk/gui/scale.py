"""One number, UI_SCALE, that every size in the window is multiplied by: the operating system's display scaling.

The layout was designed in pixels on a Mac, where the system already takes care of Retina screens. Windows does
not: a laptop set to 125% or 150% display scaling has more real pixels per inch, so a fixed 13px font looks tiny.
So before the first widget is built, app.py calls setup(root), which reads the display scaling (1.5 at 150% on
Windows; always 1.0 on a Mac) and sets UI_SCALE to it. px(n) turns a design size into real pixels, and Tk's font
scaling is set to the same number so text grows with everything else.

The screen's resolution does not change UI_SCALE, the same as any other Windows app: a bigger or sharper monitor
at the same display scaling gives the window more room (more rows, wider panels), not bigger buttons. Windows
users who want everything bigger raise the display scaling, which this follows.

This module imports nothing from the rest of the window, so it can be set up before the other modules are
imported (their size constants, such as SPACE = px(8), are worked out when they are imported). Tests never call
setup(), so UI_SCALE stays 1.0 and every size is exactly the designed one.

To try another size by hand, set FREIGHT_DESK_SCALE before starting, e.g. FREIGHT_DESK_SCALE=1.5.
"""
from __future__ import annotations

import os

UI_SCALE = 1.0


def px(size: float) -> int:
    """Turn a design size in pixels into real pixels on this screen (rounded, and never 0 unless size is 0)."""
    if size == 0:
        return 0
    scaled = round(size * UI_SCALE)
    if scaled == 0:
        return 1 if size > 0 else -1
    return scaled


def enable_hidpi() -> None:
    """Ask Windows to draw this program at full resolution so text isn't blurry; does nothing elsewhere.

    Because the program now says it handles scaling itself, setup() must scale the window up by the Windows
    display-scaling setting, or everything comes out smaller than the rest of the system."""
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        pass


def system_dpi_factor(root) -> float:
    """Return the operating system's display scaling: 1.0 at 100%, 1.25 at 125%, 1.5 at 150%, and so on."""
    system = root.tk.call("tk", "windowingsystem")
    if system == "aqua":
        return 1.0  # macOS already draws in points and handles Retina screens by itself
    try:
        import ctypes
        dpi = ctypes.windll.user32.GetDpiForSystem()  # Windows 10 and later
        if dpi:
            return dpi / 96
    except (AttributeError, OSError):
        pass
    return max(1.0, float(root.winfo_fpixels("1i")) / 96)  # older Windows and Linux: pixels per inch / 96


def choose_scale(dpi: float) -> float:
    """Return UI_SCALE for this display scaling: the scaling itself, kept between 1.0 and 4.0."""
    return round(max(1.0, min(4.0, dpi)), 3)


def setup(root) -> float:
    """Pick UI_SCALE from the display scaling, and scale Tk's fonts to match. Call before building."""
    global UI_SCALE
    forced = os.environ.get("FREIGHT_DESK_SCALE", "")  # e.g. FREIGHT_DESK_SCALE=1.25 to pick a size by hand
    try:
        UI_SCALE = max(0.5, min(4.0, float(forced)))
    except ValueError:
        dpi = system_dpi_factor(root)
        UI_SCALE = choose_scale(dpi)
    root.tk.call("tk", "scaling", UI_SCALE)  # a font point is UI_SCALE pixels: 13pt text is 13px at scale 1.0
    return UI_SCALE
