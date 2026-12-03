"""The only place Freight Desk declares colors and fonts: four presets and the ttk styling built from them."""
from __future__ import annotations

import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

DEFAULT = "dispatch"

PRESETS: dict[str, dict] = {
    "dispatch": {
        "BG": "#F6F1E7", "SURFACE": "#FFFFFF", "TEXT": "#1F2328", "MUTED": "#6B6F76",
        "ACCENT": "#1F4E79", "ON_ACCENT": "#FFFFFF", "DANGER": "#B42318", "OK": "#1E7B4A",
        "BORDER": "#D9D2C3", "FONT_FAMILY": "Helvetica", "FONT_SIZE": 13, "PAD": 10, "ROW_HEIGHT": 30,
    },
    "night": {
        "BG": "#0C0E13", "SURFACE": "#171A21", "TEXT": "#ECEAE4", "MUTED": "#9A9DA6",
        "ACCENT": "#F4A840", "ON_ACCENT": "#1C1008", "DANGER": "#FF8A7A", "OK": "#3DD68C",
        "BORDER": "#2B2F38", "FONT_FAMILY": "Helvetica", "FONT_SIZE": 13, "PAD": 10, "ROW_HEIGHT": 30,
    },
    "bus": {
        "BG": "#FBF6E9", "SURFACE": "#FFFDF7", "TEXT": "#22201C", "MUTED": "#6E6658",
        "ACCENT": "#22201C", "ON_ACCENT": "#FFFFFF", "DANGER": "#C2410C", "OK": "#3F7D3A",
        "BORDER": "#E3D9BF", "FONT_FAMILY": "Verdana", "FONT_SIZE": 12, "PAD": 10, "ROW_HEIGHT": 30,
    },
    "clean": {
        "BG": "#F4F5F7", "SURFACE": "#FFFFFF", "TEXT": "#111827", "MUTED": "#6B7280",
        "ACCENT": "#15803D", "ON_ACCENT": "#FFFFFF", "DANGER": "#DC2626", "OK": "#15803D",
        "BORDER": "#E5E7EB", "FONT_FAMILY": "Helvetica", "FONT_SIZE": 13, "PAD": 14, "ROW_HEIGHT": 36,
    },
}

MONO_CANDIDATES = ("Menlo", "Consolas", "DejaVu Sans Mono", "Liberation Mono", "Courier New")

# What apply() last chose, so font() can follow the live window without being passed a name.
_active: dict = {"name": DEFAULT, "family": None, "mono": None}


def get(name: str) -> dict:
    """Return a copy of the named preset, or of the dispatch preset when the name is unknown."""
    return dict(PRESETS.get(name, PRESETS[DEFAULT]))


def CHART_COLORS(name: str) -> tuple[str, str]:  # noqa: N802 - name fixed by the plan
    """Return (ACCENT, DANGER) for the preset so the saved chart matches the window."""
    preset = get(name)
    return preset["ACCENT"], preset["DANGER"]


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


def resolve_family(wanted: str, available, default: str) -> str:
    """Return the installed spelling of the wanted font family, or the default family if it is missing."""
    lookup = {family.lower(): family for family in available}
    return lookup.get(wanted.lower(), default)


def font(kind: str, name: str | None = None) -> tuple:
    """Return a tkinter font tuple for kind in title, section, body, caption or mono, sized from the preset."""
    name = _active["name"] if name is None else (name if name in PRESETS else DEFAULT)
    preset = get(name)
    is_live = name == _active["name"]
    family = (_active["family"] if is_live else None) or preset["FONT_FAMILY"]
    mono = (_active["mono"] if is_live else None) or "Courier"
    size = preset["FONT_SIZE"]
    scale = {
        "title": (family, size + 7, "bold"),
        "section": (family, size + 2, "bold"),
        "body": (family, size),
        "caption": (family, size - 2),
        "mono": (mono, size - 1),
    }
    if kind not in scale:
        raise ValueError(f"Unknown font kind {kind!r}; use one of {', '.join(scale)}")
    return scale[kind]


def _set_named_fonts(root: tk.Misc, family: str, size: int) -> None:
    """Point Tk's named fonts at the theme family so dialogs and plain widgets match."""
    for named in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont"):
        try:
            current = tkfont.nametofont(named, root=root)
        except tk.TclError:
            continue
        weight = "bold" if named == "TkHeadingFont" else "normal"
        current.configure(family=family, size=size, weight=weight)


def _without_focus(layout: list) -> list:
    """Return a ttk layout with any focus element replaced by its children (no dotted rings on rows)."""
    cleaned = []
    for element, options in layout:
        children = _without_focus(options.get("children", []))
        if element.endswith(".focus"):
            cleaned.extend(children)
            continue
        options = dict(options)
        if children:
            options["children"] = children
        cleaned.append((element, options))
    return cleaned


def apply(root: tk.Tk, name: str) -> ttk.Style:
    """Style the whole window from the named preset on top of ttk's clam theme and return the style."""
    p = get(name)
    bg, surface, text, muted = p["BG"], p["SURFACE"], p["TEXT"], p["MUTED"]
    accent, on_accent, danger, border = p["ACCENT"], p["ON_ACCENT"], p["DANGER"], p["BORDER"]
    pad, size = p["PAD"], p["FONT_SIZE"]

    families = tkfont.families(root)
    fallback = tkfont.nametofont("TkDefaultFont", root=root).actual("family")
    family = resolve_family(p["FONT_FAMILY"], families, fallback)
    installed_mono = [resolve_family(c, families, "") for c in MONO_CANDIDATES]
    mono = next((m for m in installed_mono if m), tkfont.nametofont("TkFixedFont", root=root).actual("family"))
    _active.update(name=name if name in PRESETS else DEFAULT, family=family, mono=mono)
    _set_named_fonts(root, family, size)

    body, caption = font("body"), font("caption")
    hover = tint(surface, 0.45, toward=border)
    style = ttk.Style(root)
    style.theme_use("clam")

    # Window and plain-tk widgets (Text, Listbox, Menu, new Toplevels) follow the preset too.
    root.configure(background=bg)
    for pattern, value in (
        ("*Toplevel.background", bg),
        ("*Text.background", surface), ("*Text.foreground", text),
        ("*Text.selectBackground", accent), ("*Text.selectForeground", on_accent),
        ("*Text.insertBackground", text), ("*Text.highlightColor", accent),
        ("*Text.highlightBackground", border), ("*Text.relief", "flat"),
        ("*Listbox.background", surface), ("*Listbox.foreground", text),
        ("*Listbox.selectBackground", accent), ("*Listbox.selectForeground", on_accent),
        ("*Listbox.relief", "flat"), ("*Listbox.highlightThickness", 0),
        ("*TCombobox*Listbox.background", surface), ("*TCombobox*Listbox.foreground", text),
        ("*TCombobox*Listbox.selectBackground", accent), ("*TCombobox*Listbox.selectForeground", on_accent),
        ("*Menu.background", surface), ("*Menu.foreground", text),
        ("*Menu.activeBackground", accent), ("*Menu.activeForeground", on_accent),
    ):
        root.option_add(pattern, value)

    # Base: everything starts on the page background with theme text and no bevels.
    style.configure(".", background=bg, foreground=text, font=body, bordercolor=border,
                    lightcolor=bg, darkcolor=bg, troughcolor=bg, focuscolor=accent,
                    selectbackground=accent, selectforeground=on_accent,
                    insertcolor=text, fieldbackground=surface, relief="flat")
    style.map(".", foreground=[("disabled", muted)])

    # Frames and cards.
    style.configure("TFrame", background=bg)
    style.configure("Card.TFrame", background=surface, bordercolor=border, relief="solid", borderwidth=1)
    style.configure("TLabelframe", background=bg, bordercolor=border, lightcolor=bg, darkcolor=bg)
    style.configure("TLabelframe.Label", background=bg, foreground=muted, font=font("caption"))
    style.configure("TSeparator", background=border)

    # Labels: a small type scale with named styles, on the page and on cards.
    style.configure("TLabel", background=bg, foreground=text, font=body)
    style.configure("Title.TLabel", font=font("title"))
    style.configure("Section.TLabel", font=font("section"))
    style.configure("Muted.TLabel", foreground=muted)
    style.configure("Caption.TLabel", foreground=muted, font=caption)
    style.configure("Danger.TLabel", foreground=danger)
    style.configure("Ok.TLabel", foreground=p["OK"])
    style.configure("Card.TLabel", background=surface)
    style.configure("CardMuted.TLabel", background=surface, foreground=muted)
    style.configure("CardSection.TLabel", background=surface, font=font("section"))

    # Buttons: quiet default, filled Accent and Danger, each with hover, pressed and disabled states.
    button_pad = (pad + 6, pad // 2 + 1)
    style.configure("TButton", background=surface, foreground=text, bordercolor=border,
                    lightcolor=surface, darkcolor=surface, focuscolor=accent, focusthickness=1,
                    padding=button_pad, font=body, relief="flat", anchor="center")
    style.map("TButton",
              background=[("disabled", bg), ("pressed", border), ("active", hover)],
              lightcolor=[("disabled", bg), ("pressed", border), ("active", hover)],
              darkcolor=[("disabled", bg), ("pressed", border), ("active", hover)],
              bordercolor=[("focus", accent)],
              foreground=[("disabled", muted)])
    danger_text = on_accent if _is_light(danger) == _is_light(accent) else _readable_on(danger, text)
    for style_name, fill, label in (("Accent.TButton", accent, on_accent), ("Danger.TButton", danger, danger_text)):
        toward = "#FFFFFF" if _is_light(fill) else "#000000"
        active, pressed = tint(fill, 0.14, toward=toward), tint(fill, 0.28, toward=toward)
        disabled = tint(fill, 0.6, toward=bg)
        style.configure(style_name, background=fill, foreground=label, bordercolor=fill, lightcolor=fill,
                        darkcolor=fill, focuscolor=label, padding=button_pad, font=(family, size, "bold"))
        style.map(style_name,
                  background=[("disabled", disabled), ("pressed", pressed), ("active", active)],
                  lightcolor=[("disabled", disabled), ("pressed", pressed), ("active", active)],
                  darkcolor=[("disabled", disabled), ("pressed", pressed), ("active", active)],
                  bordercolor=[("disabled", disabled), ("pressed", pressed), ("active", active)],
                  foreground=[("disabled", tint(label, 0.45, toward=disabled))])

    # Text inputs: white field, hairline border that turns ACCENT on focus.
    field_pad = (pad // 2 + 2, pad // 2)
    for style_name in ("TEntry", "TCombobox", "TSpinbox"):
        style.configure(style_name, fieldbackground=surface, foreground=text, background=surface,
                        bordercolor=border, lightcolor=surface, darkcolor=surface, arrowcolor=muted,
                        insertcolor=text, padding=field_pad, selectbackground=accent,
                        selectforeground=on_accent)
        style.map(style_name,
                  bordercolor=[("focus", accent)],
                  lightcolor=[("focus", accent)],
                  darkcolor=[("focus", accent)],
                  fieldbackground=[("readonly", surface), ("disabled", bg)],
                  foreground=[("disabled", muted), ("readonly", text)],
                  selectbackground=[("readonly !focus", surface), ("focus", accent)],
                  selectforeground=[("readonly !focus", text), ("focus", on_accent)],
                  background=[("active", hover), ("pressed", border)],
                  arrowcolor=[("active", text), ("disabled", border)])

    # Check and radio buttons.
    for style_name in ("TCheckbutton", "TRadiobutton"):
        style.configure(style_name, background=bg, foreground=text, indicatorbackground=surface,
                        indicatorforeground=on_accent, indicatormargin=(0, 0, pad // 2, 0), font=body)
        style.map(style_name,
                  indicatorbackground=[("selected", accent), ("active", hover)],
                  background=[("active", bg)])

    # Table: rows on SURFACE, generous height, solid ACCENT selection, quiet bold headings.
    style.configure("Treeview", background=surface, fieldbackground=surface, foreground=text,
                    rowheight=p["ROW_HEIGHT"], bordercolor=border, lightcolor=surface,
                    darkcolor=surface, borderwidth=1, font=body, relief="flat")
    style.map("Treeview",
              background=[("selected", accent)],
              foreground=[("selected", on_accent)])
    style.layout("Treeview.Item", _without_focus(style.layout("Treeview.Item")))
    style.configure("Treeview.Heading", background=bg, foreground=muted, bordercolor=border,
                    lightcolor=bg, darkcolor=bg, relief="flat", padding=(pad // 2 + 2, pad // 2),
                    font=(family, size - 1, "bold"))
    style.map("Treeview.Heading",
              background=[("pressed", border), ("active", tint(bg, 0.5, toward=border))],
              lightcolor=[("active", tint(bg, 0.5, toward=border))],
              darkcolor=[("active", tint(bg, 0.5, toward=border))])

    # Tabs: unselected tabs sit on the page, the selected one lifts onto SURFACE with an ACCENT label.
    style.configure("TNotebook", background=bg, bordercolor=border, lightcolor=bg, darkcolor=bg,
                    borderwidth=0, tabmargins=(0, 0, 0, 0))
    style.configure("TNotebook.Tab", background=bg, foreground=muted, bordercolor=border,
                    lightcolor=bg, darkcolor=bg, padding=(pad + 6, pad // 2 + 1), font=body,
                    focuscolor=bg)
    style.map("TNotebook.Tab",
              background=[("selected", surface), ("active", hover)],
              lightcolor=[("selected", surface), ("active", hover)],
              foreground=[("selected", accent), ("active", text)],
              expand=[("selected", (0, 0, 0, 0))])

    # Scrollbars: slim thumb in BORDER on a page-colored trough, darker on hover.
    for orient in ("Vertical", "Horizontal"):
        style.configure(f"{orient}.TScrollbar", background=border, troughcolor=bg, bordercolor=bg,
                        lightcolor=border, darkcolor=border, arrowcolor=muted, gripcount=0,
                        arrowsize=size, relief="flat")
        style.map(f"{orient}.TScrollbar",
                  background=[("pressed", muted), ("active", tint(border, 0.35, toward=muted))],
                  lightcolor=[("pressed", muted), ("active", tint(border, 0.35, toward=muted))],
                  darkcolor=[("pressed", muted), ("active", tint(border, 0.35, toward=muted))],
                  arrowcolor=[("active", text)])

    # Progress bars.
    style.configure("Horizontal.TProgressbar", background=accent, troughcolor=border,
                    bordercolor=border, lightcolor=accent, darkcolor=accent)
    return style


def _readable_on(fill: str, dark_text: str) -> str:
    """Return white or the theme's dark text, whichever reads better on the fill."""
    return dark_text if _is_light(fill) else "#FFFFFF"


def _is_light(color: str) -> bool:
    """Return True when a color is light enough that dark text reads better on it."""
    red, green, blue = _rgb(color)
    return (0.299 * red + 0.587 * green + 0.114 * blue) > 150
