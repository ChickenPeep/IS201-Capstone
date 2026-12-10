"""The only place Freight Desk declares colors and fonts: four presets, their derived colors and type scale.

ttk_styles.py applies them to the window.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:  # tkinter is imported only where a window is styled, so the report can read colors without it
    import tkinter as tk
    from tkinter import ttk

DEFAULT = "dispatch"

PRESETS: dict[str, dict] = {
    "dispatch": {
        "BG": "#F1F4F8", "SURFACE": "#FFFFFF", "TEXT": "#1F2328", "MUTED": "#5F6672",
        "ACCENT": "#1F5AA6", "ON_ACCENT": "#FFFFFF", "DANGER": "#B42318", "OK": "#1E7B4A",
        "ATTENTION": "#B54708", "BORDER": "#D8DEE7", "FONT_FAMILY": "Helvetica", "FONT_SIZE": 13, "PAD": 10,
        "ROW_HEIGHT": 30,
    },
    "night": {
        "BG": "#0C0E13", "SURFACE": "#171A21", "TEXT": "#ECEAE4", "MUTED": "#9A9DA6",
        "ACCENT": "#F4A840", "ON_ACCENT": "#1C1008", "DANGER": "#FF8A7A", "OK": "#3DD68C",
        "ATTENTION": "#FDBA74", "BORDER": "#2B2F38", "FONT_FAMILY": "Helvetica", "FONT_SIZE": 13, "PAD": 10,
        "ROW_HEIGHT": 30,
    },
    "bus": {
        "BG": "#FBF6E9", "SURFACE": "#FFFDF7", "TEXT": "#22201C", "MUTED": "#6E6658",
        "ACCENT": "#22201C", "ON_ACCENT": "#FFFFFF", "DANGER": "#C2410C", "OK": "#3F7D3A",
        "ATTENTION": "#B45309", "BORDER": "#E3D9BF", "FONT_FAMILY": "Verdana", "FONT_SIZE": 12, "PAD": 10,
        "ROW_HEIGHT": 30,
    },
    "clean": {
        "BG": "#F4F5F7", "SURFACE": "#FFFFFF", "TEXT": "#111827", "MUTED": "#6B7280",
        "ACCENT": "#15803D", "ON_ACCENT": "#FFFFFF", "DANGER": "#DC2626", "OK": "#15803D",
        "ATTENTION": "#C2410C", "BORDER": "#E5E7EB", "FONT_FAMILY": "Helvetica", "FONT_SIZE": 13, "PAD": 14,
        "ROW_HEIGHT": 36,
    },
}

MONO_CANDIDATES = ("Menlo", "Consolas", "DejaVu Sans Mono", "Liberation Mono", "Courier New")

AA_TEXT = 4.5     # WCAG AA for body text
AA_LARGE = 3.0    # WCAG AA for large bold text and for meaningful borders
HOVER_MIN = 1.18  # a hover fill must differ at least this much from the card, or the hover can't be seen
AMBER = "#E0A800"  # mixed into the danger color when a preset names no ATTENTION color
VIOLET = "#7C3AED"  # the held pill's hue: "on hold" reads as paused, apart from the orange of needs you

_INITIAL_ACTIVE: dict = {"name": DEFAULT, "family": None, "mono": None}
# What apply() last chose, so font() with no name can follow the live window.
_active: dict = dict(_INITIAL_ACTIVE)
# Tk's own default family, read once before the first apply() overwrites TkDefaultFont; the fallback font.
_system_default_family: str | None = None


def _reset() -> None:
    """Forget what apply() chose, restoring the initial live-theme state (used by tests)."""
    _active.clear()
    _active.update(_INITIAL_ACTIVE)


def active_name() -> str:
    """Return the name of the preset apply() last used, so widgets can read the live colors."""
    return _active["name"]


def get(name: str) -> dict:
    """Return a copy of the named preset, or of the dispatch preset when the name is unknown."""
    return dict(PRESETS.get(name, PRESETS[DEFAULT]))


# The chart's two colors per preset: blue for "fixed automatically", orange for "set aside" (the hue of the
# Needs you pills). Each pair is checked for color-blind separation and 3:1 contrast on its preset's card.
CHART_PAIRS: dict[str, tuple[str, str]] = {
    "dispatch": ("#1F5AA6", "#B54708"),
    "night": ("#5290E6", "#D9823A"),
    "bus": ("#1F5AA6", "#B45309"),
    "clean": ("#2563EB", "#C2410C"),
}


def CHART_COLORS(name: str, paper: bool = False) -> tuple[str, str]:  # noqa: N802 - name fixed by the plan
    """Return the (fixed, set aside) chart colors for the preset's window.

    paper=True is for the saved chart, always on white: a dark preset's pair is too pale there, so it takes
    the default pair."""
    key = name if name in CHART_PAIRS else DEFAULT
    if paper and not _is_light(PRESETS[key]["SURFACE"]):
        key = DEFAULT
    return CHART_PAIRS[key]


def _rgb(color: str) -> tuple[int, int, int]:
    """Turn '#RRGGBB' into three 0-255 integers, raising ValueError for anything else."""
    text = color.strip()
    if len(text) != 7 or not text.startswith("#"):
        raise ValueError(f"Not a #RRGGBB color: {color!r}")
    try:
        return int(text[1:3], 16), int(text[3:5], 16), int(text[5:7], 16)
    except ValueError:
        raise ValueError(f"Not a #RRGGBB color: {color!r}") from None


def tint(color: str, amount: float, toward: str = "#FFFFFF") -> str:
    """Mix a color toward another (white by default) by amount 0..1, e.g. for soft pill backgrounds."""
    amount = min(1.0, max(0.0, float(amount)))
    start, end = _rgb(color), _rgb(toward)
    mixed = (round(a + (b - a) * amount) for a, b in zip(start, end))
    return "#{:02X}{:02X}{:02X}".format(*mixed)


def _luminance(color: str) -> float:
    """Return the WCAG relative luminance of a #RRGGBB color."""
    def channel(value: int) -> float:
        c = value / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    red, green, blue = (channel(v) for v in _rgb(color))
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(a: str, b: str) -> float:
    """Return the WCAG contrast ratio between two #RRGGBB colors, from 1.0 to 21.0."""
    light, dark = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def _readable(color: str, backgrounds: list[str], minimum: float = AA_TEXT, toward: str | None = None) -> str:
    """Return color unchanged if it meets minimum on every background, else the smallest tint that does."""
    def passes(candidate: str) -> bool:
        return all(contrast(candidate, bg) >= minimum for bg in backgrounds)

    if passes(color):
        return color
    directions = ([toward] if toward else []) + ["#000000", "#FFFFFF"]
    for direction in directions:
        for step in range(1, 101):
            candidate = tint(color, step / 100, toward=direction)
            if passes(candidate):
                return candidate
    raise ValueError(f"No readable variant of {color} on {backgrounds}")


def _is_light(color: str) -> bool:
    """Return True when dark text reads better on this color than white does."""
    return contrast(color, "#000000") > contrast(color, "#FFFFFF")


def palette(name: str) -> dict:
    """Return every color apply() uses for the preset, with text colors nudged to meet WCAG AA where they sit."""
    p = get(name)
    bg, surface, text, muted = p["BG"], p["SURFACE"], p["TEXT"], p["MUTED"]
    accent, on_accent, danger, ok, border = p["ACCENT"], p["ON_ACCENT"], p["DANGER"], p["OK"], p["BORDER"]
    page = [bg, surface]
    hover = tint(surface, 0.45, toward=border)
    for _ in range(20):  # on dark presets the border is close to the card, so lean toward the text until it shows
        if contrast(hover, surface) >= HOVER_MIN:
            break
        hover = tint(hover, 0.04, toward=text)
    heading_hover = tint(bg, 0.5, toward=border)
    colors = {
        "bg": bg, "surface": surface, "text": text, "border": border,
        "accent": accent, "hover": hover, "heading_hover": heading_hover,
        "muted_text": _readable(muted, page, toward=text),
        "danger_text": _readable(danger, page, toward=text),
        # needs a decision, but isn't an emergency: orange, so red is left for what is due today or destructive
        "attention_text": _readable(p.get("ATTENTION", tint(danger, 0.5, toward=AMBER)), page, toward=text),
        "ok_text": _readable(ok, page, toward=text),
        "held_text": _readable(tint(danger, 0.9, toward=VIOLET), page, toward=text),
        "button_text": _readable(text, [surface, hover, border]),
        "heading_text": _readable(muted, [bg, heading_hover, border], toward=text),
        "tab_active_text": _readable(text, [hover]),
        "tab_selected_text": _readable(accent, [surface], toward=text),
        "selection_text": _readable(on_accent, [accent]),
        "input_border": _readable(border, page, AA_LARGE, toward=muted),
        "focus_border": _readable(accent, page, AA_LARGE),
    }
    danger_label = on_accent if _is_light(danger) == _is_light(accent) else (text if _is_light(danger) else "#FFFFFF")
    for key, fill, label in (("accent", accent, on_accent), ("danger", danger, danger_label)):
        toward = "#FFFFFF" if _is_light(fill) else "#000000"
        active, pressed = tint(fill, 0.14, toward=toward), tint(fill, 0.28, toward=toward)
        disabled = tint(fill, 0.6, toward=bg)
        colors.update({
            f"{key}_fill": fill, f"{key}_active": active, f"{key}_pressed": pressed, f"{key}_disabled": disabled,
            f"{key}_label": _readable(label, [fill, active, pressed]),
            f"{key}_disabled_label": _readable(tint(label, 0.45, toward=disabled), [disabled], toward=text),
        })
    return colors


def text_pairs(name: str) -> list[tuple[str, str, str, float]]:
    """List every (what, foreground, background, minimum ratio) pair apply() configures for the preset."""
    c = palette(name)
    bg, surface, text, hover = c["bg"], c["surface"], c["text"], c["hover"]
    pairs = [
        ("title on page", text, bg, AA_LARGE), ("title on card", text, surface, AA_LARGE),
        ("text on page", text, bg, AA_TEXT), ("text on card", text, surface, AA_TEXT),
        ("section on page", text, bg, AA_TEXT), ("section on card", text, surface, AA_TEXT),
        ("labelframe label", c["muted_text"], bg, AA_TEXT),
        ("checkbutton", text, bg, AA_TEXT),
        ("disabled text on page", c["muted_text"], bg, AA_TEXT),
        ("entry text", text, surface, AA_TEXT), ("entry disabled", c["muted_text"], bg, AA_TEXT),
        ("entry selection", c["selection_text"], c["accent"], AA_TEXT),
        ("table text", text, surface, AA_TEXT), ("table selection", c["selection_text"], c["accent"], AA_TEXT),
        ("menu and list selection", c["selection_text"], c["accent"], AA_TEXT),
        ("heading", c["heading_text"], bg, AA_TEXT),
        ("heading hover", c["heading_text"], c["heading_hover"], AA_TEXT),
        ("heading pressed", c["heading_text"], c["border"], AA_TEXT),
        ("tab", c["muted_text"], bg, AA_TEXT),
        ("tab hover", c["tab_active_text"], hover, AA_TEXT),
        ("tab selected", c["tab_selected_text"], surface, AA_TEXT),
        ("button", c["button_text"], surface, AA_TEXT),
        ("button hover", c["button_text"], hover, AA_TEXT),
        ("button pressed", c["button_text"], c["border"], AA_TEXT),
        ("button disabled", c["muted_text"], bg, AA_TEXT),
        ("border resting input on card", c["input_border"], surface, AA_LARGE),
        ("border resting input on page", c["input_border"], bg, AA_LARGE),
        ("border focused input on card", c["focus_border"], surface, AA_LARGE),
        ("border focused input on page", c["focus_border"], bg, AA_LARGE),
    ]
    for role in ("muted", "danger", "ok"):
        pairs += [(f"{role} on page", c[f"{role}_text"], bg, AA_TEXT),
                  (f"{role} on card", c[f"{role}_text"], surface, AA_TEXT)]
    for key in ("accent", "danger"):
        for state in ("fill", "active", "pressed"):
            pairs.append((f"{key} button {state}", c[f"{key}_label"], c[f"{key}_{state}"], AA_TEXT))
        pairs.append((f"{key} button disabled", c[f"{key}_disabled_label"], c[f"{key}_disabled"], AA_TEXT))
    return pairs


def resolve_family(wanted: str, available, default: str) -> str:
    """Return the installed spelling of the wanted font family, or the default family if it is missing."""
    lookup = {family.lower(): family for family in available}
    return lookup.get(wanted.lower(), default)


def _scale(family: str, mono: str, size: int) -> dict:
    """Return the type scale (display, title, section, body, caption, mono) for one family and base size."""
    return {
        "display": (family, size + 15, "bold"),  # big KPI numbers
        "title": (family, size + 7, "bold"),
        "section": (family, size + 2, "bold"),
        "body": (family, size),
        "caption": (family, size - 2),
        "mono": (mono, size - 1),
    }


def font(kind: str, name: str | None = None) -> tuple:
    """Return a font tuple for display, title, section, body, caption or mono: the live window's with no name, the preset's own with one."""
    if name is None:
        preset = get(_active["name"])
        family = _active["family"] or preset["FONT_FAMILY"]
        mono = _active["mono"] or "Courier"
    else:
        preset = get(name)
        family, mono = preset["FONT_FAMILY"], "Courier"
    scale = _scale(family, mono, preset["FONT_SIZE"])
    if kind not in scale:
        raise ValueError(f"Unknown font kind {kind!r}; use one of {', '.join(scale)}")
    return scale[kind]


def _set_named_fonts(root: tk.Misc, family: str, size: int) -> None:
    """Point Tk's named fonts at the theme family so dialogs and plain widgets match."""
    import tkinter as tk
    from tkinter import font as tkfont

    for named in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont"):
        try:
            current = tkfont.nametofont(named, root=root)
        except tk.TclError:
            continue
        weight = "bold" if named == "TkHeadingFont" else "normal"
        current.configure(family=family, size=size, weight=weight)


def apply(root: tk.Tk, name: str) -> ttk.Style:
    """Style the whole window from the named preset on top of ttk's clam theme and return the style."""
    from tkinter import font as tkfont

    from freight_desk.gui import ttk_styles

    global _system_default_family
    p, c = get(name), palette(name)
    size = p["FONT_SIZE"]

    families = tkfont.families(root)
    if _system_default_family is None:
        _system_default_family = tkfont.nametofont("TkDefaultFont", root=root).actual("family")
    family = resolve_family(p["FONT_FAMILY"], families, _system_default_family)
    installed_mono = [resolve_family(m, families, "") for m in MONO_CANDIDATES]
    mono = next((m for m in installed_mono if m), tkfont.nametofont("TkFixedFont", root=root).actual("family"))
    _active.update(name=name if name in PRESETS else DEFAULT, family=family, mono=mono)
    _set_named_fonts(root, family, size)
    fonts = _scale(family, mono, size)

    return ttk_styles.build(root, c, p, fonts)
