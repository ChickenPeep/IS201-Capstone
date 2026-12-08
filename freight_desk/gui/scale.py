"""One number, UI_SCALE, that every size in the window is multiplied by, so the window fits any screen.

The layout was designed in pixels on a Mac, where the system already takes care of Retina screens. Windows does
not: a laptop set to 125% or 150% display scaling has more real pixels per inch, so a fixed 13px font looks tiny.
On a big monitor, fixed sizes also leave the window looking "zoomed out" when it is maximized.

So before the first widget is built, app.py calls setup(root). It works out:
  - dpi:  how much the operating system scales things (1.5 at 150% on Windows; always 1.0 on a Mac),
  - room: how much bigger or smaller this screen is than the 1440x900 screen the layout was made for,
and sets UI_SCALE = dpi * room. px(n) then turns a design size into real pixels, and Tk's font scaling is set
to the same number so text grows with everything else.

This module imports nothing from the rest of the window, so it can be set up before the other modules are
imported (their size constants, such as SPACE = px(8), are worked out when they are imported). Tests never call
setup(), so UI_SCALE stays 1.0 and every size is exactly the designed one.

To try another size by hand, set FREIGHT_DESK_SCALE before starting, e.g. FREIGHT_DESK_SCALE=1.5.
"""
from __future__ import annotations

import os

DESIGN_SCREEN = (1440, 900)  # the screen size, in logical pixels, the layout was polished on
MIN_ROOM, MAX_ROOM = 0.8, 1.6  # never shrink below 80% or grow past 160% for screen size alone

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


def choose_scale(dpi: float, screen_width: int, screen_height: int) -> float:
    """Return UI_SCALE for a screen of this many real pixels at this display scaling.

    The screen size in logical pixels (real pixels / dpi) is compared with the design screen; the smaller of
    the two ratios wins, so the window always fits both ways."""
    logical_w, logical_h = screen_width / dpi, screen_height / dpi
    room = min(logical_w / DESIGN_SCREEN[0], logical_h / DESIGN_SCREEN[1])
    room = max(MIN_ROOM, min(MAX_ROOM, room))
    return round(dpi * room, 3)


def setup(root) -> float:
    """Pick UI_SCALE for the screen the root window is on, and scale Tk's fonts to match. Call before building."""
    global UI_SCALE
    forced = os.environ.get("FREIGHT_DESK_SCALE", "")  # e.g. FREIGHT_DESK_SCALE=1.25 to pick a size by hand
    try:
        UI_SCALE = max(0.5, min(4.0, float(forced)))
    except ValueError:
        dpi = system_dpi_factor(root)
        UI_SCALE = choose_scale(dpi, root.winfo_screenwidth(), root.winfo_screenheight())
    root.tk.call("tk", "scaling", UI_SCALE)  # a font point is UI_SCALE pixels: 13pt text is 13px at scale 1.0
    return UI_SCALE
