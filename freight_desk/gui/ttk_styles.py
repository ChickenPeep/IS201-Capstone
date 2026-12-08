"""The ttk styling of the whole window, built from a theme preset's derived colors and type scale.

theme.py declares every color and font; this module only applies them (see theme.apply).
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from freight_desk.gui.theme import tint
from freight_desk.gui.scale import px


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


def _three_states(disabled: str, pressed: str, active: str) -> list:
    """Return a ttk state map list for disabled, pressed and hover colors, in priority order."""
    return [("disabled", disabled), ("pressed", pressed), ("active", active)]


def build(root: tk.Tk, c: dict, p: dict, fonts: dict) -> ttk.Style:
    """Style root and every ttk widget on top of clam from palette c, preset p and the type scale fonts."""
    bg, surface, text, border, accent = c["bg"], c["surface"], c["text"], c["border"], c["accent"]
    muted, hover, on_sel = c["muted_text"], c["hover"], c["selection_text"]
    pad, size = px(p["PAD"]), p["FONT_SIZE"]
    family = fonts["body"][0]
    body, bold = fonts["body"], (family, size, "bold")

    style = ttk.Style(root)
    style.theme_use("clam")

    # Window and plain-tk widgets (Text, Listbox, Menu, new Toplevels) follow the preset too.
    root.configure(background=bg)
    for pattern, value in (
        ("*Toplevel.background", bg),
        ("*Text.background", surface), ("*Text.foreground", text),
        ("*Text.selectBackground", accent), ("*Text.selectForeground", on_sel),
        ("*Text.insertBackground", text), ("*Text.highlightColor", c["focus_border"]),
        ("*Text.highlightBackground", c["input_border"]), ("*Text.relief", "flat"),
        ("*Listbox.background", surface), ("*Listbox.foreground", text),
        ("*Listbox.selectBackground", accent), ("*Listbox.selectForeground", on_sel),
        ("*Listbox.relief", "flat"), ("*Listbox.highlightThickness", 0),
        ("*TCombobox*Listbox.background", surface), ("*TCombobox*Listbox.foreground", text),
        ("*TCombobox*Listbox.selectBackground", accent), ("*TCombobox*Listbox.selectForeground", on_sel),
        ("*Menu.background", surface), ("*Menu.foreground", text),
        ("*Menu.activeBackground", accent), ("*Menu.activeForeground", on_sel),
    ):
        root.option_add(pattern, value)

    # Base: everything starts on the page background with theme text and no bevels.
    style.configure(".", background=bg, foreground=text, font=body, bordercolor=border,
                    lightcolor=bg, darkcolor=bg, troughcolor=bg, focuscolor=accent,
                    selectbackground=accent, selectforeground=on_sel,
                    insertcolor=text, fieldbackground=surface, relief="flat")
    style.map(".", foreground=[("disabled", muted)])

    # Frames and cards. BORDER stays for decorative lines; inputs get the stronger input_border.
    style.configure("TFrame", background=bg)
    style.configure("Card.TFrame", background=surface, bordercolor=border, relief="solid", borderwidth=1)
    style.configure("TLabelframe", background=bg, bordercolor=border, lightcolor=bg, darkcolor=bg)
    style.configure("TLabelframe.Label", background=bg, foreground=muted, font=fonts["caption"])
    style.configure("TSeparator", background=border)

    # Labels: a small type scale with named styles, for the page and for cards (SURFACE).
    style.configure("TLabel", background=bg, foreground=text, font=body)
    style.configure("Card.TLabel", background=surface, foreground=text, font=body)
    for prefix, ground in (("", bg), ("Card", surface)):
        style.configure(f"{prefix}Title.TLabel", background=ground, foreground=text, font=fonts["title"])
        style.configure(f"{prefix}Section.TLabel", background=ground, foreground=text, font=fonts["section"])
        style.configure(f"{prefix}Muted.TLabel", background=ground, foreground=muted, font=body)
        style.configure(f"{prefix}Caption.TLabel", background=ground, foreground=muted, font=fonts["caption"])
        style.configure(f"{prefix}Danger.TLabel", background=ground, foreground=c["danger_text"], font=body)
        style.configure(f"{prefix}Ok.TLabel", background=ground, foreground=c["ok_text"], font=body)

    # Buttons: quiet default, filled Accent and Danger, each with hover, pressed and disabled states.
    button_pad = (pad + 6, pad // 2 + 1)
    style.configure("TButton", background=surface, foreground=c["button_text"], bordercolor=c["input_border"],
                    lightcolor=surface, darkcolor=surface, focuscolor=accent, focusthickness=1,
                    padding=button_pad, font=body, relief="flat", anchor="center")
    flat = _three_states(bg, border, hover)
    style.map("TButton", background=flat, lightcolor=flat, darkcolor=flat,
              bordercolor=[("disabled", border), ("focus", c["focus_border"])],
              foreground=[("disabled", muted)])
    for key in ("accent", "danger"):
        style_name = f"{key.title()}.TButton"
        fill, label = c[f"{key}_fill"], c[f"{key}_label"]
        states = _three_states(c[f"{key}_disabled"], c[f"{key}_pressed"], c[f"{key}_active"])
        style.configure(style_name, background=fill, foreground=label, bordercolor=fill, lightcolor=fill,
                        darkcolor=fill, focuscolor=label, padding=button_pad, font=bold)
        style.map(style_name, background=states, lightcolor=states, darkcolor=states, bordercolor=states,
                  foreground=[("disabled", c[f"{key}_disabled_label"])])

    # Text inputs: SURFACE field, a resting border that reads at 3:1, ACCENT on focus.
    field_pad = (pad // 2 + 2, pad // 2)
    for style_name in ("TEntry", "TCombobox", "TSpinbox"):
        style.configure(style_name, fieldbackground=surface, foreground=text, background=surface,
                        bordercolor=c["input_border"], lightcolor=surface, darkcolor=surface,
                        arrowcolor=muted, insertcolor=text, padding=field_pad,
                        selectbackground=accent, selectforeground=on_sel)
        style.map(style_name,
                  bordercolor=[("focus", c["focus_border"])],
                  lightcolor=[("focus", c["focus_border"])],
                  darkcolor=[("focus", c["focus_border"])],
                  fieldbackground=[("readonly", surface), ("disabled", bg)],
                  foreground=[("disabled", muted), ("readonly", text)],
                  selectbackground=[("readonly !focus", surface), ("focus", accent)],
                  selectforeground=[("readonly !focus", text), ("focus", on_sel)],
                  background=[("active", hover), ("pressed", border)],
                  arrowcolor=[("active", text), ("disabled", border)])

    # Check and radio buttons.
    for style_name in ("TCheckbutton", "TRadiobutton"):
        style.configure(style_name, background=bg, foreground=text, indicatorbackground=surface,
                        indicatorforeground=on_sel, indicatormargin=(0, 0, pad // 2, 0), font=body)
        style.map(style_name,
                  indicatorbackground=[("selected", accent), ("active", hover)],
                  background=[("active", bg)])

    # Table: rows on SURFACE, generous height, solid ACCENT selection, quiet bold headings.
    style.configure("Treeview", background=surface, fieldbackground=surface, foreground=text,
                    rowheight=px(p["ROW_HEIGHT"]), bordercolor=border, lightcolor=surface,
                    darkcolor=surface, borderwidth=1, font=body, relief="flat")
    style.map("Treeview", background=[("selected", accent)], foreground=[("selected", on_sel)])
    style.layout("Treeview.Item", _without_focus(style.layout("Treeview.Item")))
    style.configure("Treeview.Heading", background=bg, foreground=c["heading_text"], bordercolor=border,
                    lightcolor=bg, darkcolor=bg, relief="flat", padding=(pad // 2 + 2, pad // 2),
                    font=(family, size - 1, "bold"))
    heading = [("pressed", border), ("active", c["heading_hover"])]
    style.map("Treeview.Heading", background=heading, lightcolor=heading, darkcolor=heading)

    # Tabs: unselected tabs sit on the page, the selected one lifts onto SURFACE with an ACCENT label.
    style.configure("TNotebook", background=bg, bordercolor=border, lightcolor=bg, darkcolor=bg,
                    borderwidth=0, tabmargins=(0, 0, 0, 0))
    style.configure("TNotebook.Tab", background=bg, foreground=muted, bordercolor=border,
                    lightcolor=bg, darkcolor=bg, padding=(pad + 6, pad // 2 + 1), font=body,
                    focuscolor=bg)
    style.map("TNotebook.Tab",
              background=[("selected", surface), ("active", hover)],
              lightcolor=[("selected", surface), ("active", hover)],
              foreground=[("selected", c["tab_selected_text"]), ("active", c["tab_active_text"])],
              expand=[("selected", (0, 0, 0, 0))])

    # Scrollbars (only the combobox list uses ttk's; the screens use parts.ThinBar): a slim thumb, no arrows.
    thumb_rest, thumb_hover = tint(border, 0.35, toward=muted), c["input_border"]
    for orient, sticky in (("Vertical", "ns"), ("Horizontal", "we")):
        style.layout(f"{orient}.TScrollbar", [(f"{orient}.Scrollbar.trough", {"sticky": sticky, "children": [
            (f"{orient}.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})])
        style.configure(f"{orient}.TScrollbar", background=thumb_rest, troughcolor=surface, bordercolor=surface,
                        lightcolor=thumb_rest, darkcolor=thumb_rest, gripcount=0, arrowsize=px(10), relief="flat")
        thumb = [("pressed", thumb_hover), ("active", thumb_hover)]
        style.map(f"{orient}.TScrollbar", background=thumb, lightcolor=thumb, darkcolor=thumb)

    # Progress bars.
    style.configure("Horizontal.TProgressbar", background=accent, troughcolor=border,
                    bordercolor=border, lightcolor=accent, darkcolor=accent)
    return style
