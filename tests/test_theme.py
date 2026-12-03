from __future__ import annotations

import re
import tkinter as tk
import unittest
from tkinter import font as tkfont

from freight_desk.gui import theme

KEYS = {
    "BG", "SURFACE", "TEXT", "MUTED", "ACCENT", "ON_ACCENT", "DANGER", "OK", "BORDER",
    "FONT_FAMILY", "FONT_SIZE", "PAD", "ROW_HEIGHT",
}
COLOR_KEYS = ["BG", "SURFACE", "TEXT", "MUTED", "ACCENT", "ON_ACCENT", "DANGER", "OK", "BORDER"]
HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")


class PresetTests(unittest.TestCase):
    def test_exactly_four_presets(self):
        self.assertEqual(set(theme.PRESETS), {"dispatch", "night", "bus", "clean"})

    def test_every_preset_has_all_thirteen_keys(self):
        for name, preset in theme.PRESETS.items():
            with self.subTest(name=name):
                self.assertEqual(set(preset), KEYS)

    def test_every_color_is_valid_hex(self):
        for name, preset in theme.PRESETS.items():
            for key in COLOR_KEYS:
                with self.subTest(name=name, key=key):
                    self.assertRegex(preset[key], HEX)

    def test_exact_values_from_brief(self):
        expected = {
            "dispatch": ("#F6F1E7 #FFFFFF #1F2328 #6B6F76 #1F4E79 #FFFFFF #B42318 #1E7B4A #D9D2C3", "Helvetica", 13, 10, 30),
            "night": ("#0C0E13 #171A21 #ECEAE4 #9A9DA6 #F4A840 #1C1008 #FF8A7A #3DD68C #2B2F38", "Helvetica", 13, 10, 30),
            "bus": ("#FBF6E9 #FFFDF7 #22201C #6E6658 #22201C #FFFFFF #C2410C #3F7D3A #E3D9BF", "Verdana", 12, 10, 30),
            "clean": ("#F4F5F7 #FFFFFF #111827 #6B7280 #15803D #FFFFFF #DC2626 #15803D #E5E7EB", "Helvetica", 13, 14, 36),
        }
        for name, (colors, family, size, pad, row) in expected.items():
            with self.subTest(name=name):
                preset = theme.PRESETS[name]
                self.assertEqual([preset[k] for k in COLOR_KEYS], colors.split())
                self.assertEqual(
                    (preset["FONT_FAMILY"], preset["FONT_SIZE"], preset["PAD"], preset["ROW_HEIGHT"]),
                    (family, size, pad, row),
                )

    def test_get_known_and_unknown(self):
        self.assertEqual(theme.get("night"), theme.PRESETS["night"])
        self.assertEqual(theme.get("nope"), theme.PRESETS["dispatch"])

    def test_get_returns_a_copy(self):
        theme.get("dispatch")["BG"] = "#000000"
        self.assertEqual(theme.PRESETS["dispatch"]["BG"], "#F6F1E7")

    def test_chart_colors_are_accent_and_danger(self):
        self.assertEqual(theme.CHART_COLORS("dispatch"), ("#1F4E79", "#B42318"))
        self.assertEqual(theme.CHART_COLORS("night"), ("#F4A840", "#FF8A7A"))
        self.assertEqual(theme.CHART_COLORS("nope"), theme.CHART_COLORS("dispatch"))


class TintTests(unittest.TestCase):
    def test_zero_and_one(self):
        self.assertEqual(theme.tint("#1F4E79", 0), "#1F4E79")
        self.assertEqual(theme.tint("#1F4E79", 1), "#FFFFFF")

    def test_halfway_to_white(self):
        self.assertEqual(theme.tint("#000000", 0.5), "#808080")

    def test_toward_a_background(self):
        self.assertEqual(theme.tint("#FFFFFF", 1, toward="#0C0E13"), "#0C0E13")
        self.assertEqual(theme.tint("#FF0000", 0.5, toward="#000000"), "#800000")

    def test_amount_is_clamped_and_output_is_hex(self):
        self.assertEqual(theme.tint("#1F4E79", 2), "#FFFFFF")
        self.assertEqual(theme.tint("#1F4E79", -1), "#1F4E79")
        self.assertRegex(theme.tint("#b42318", 0.85), HEX)

    def test_rejects_bad_hex(self):
        with self.assertRaises(ValueError):
            theme.tint("blue", 0.5)


class FontTests(unittest.TestCase):
    def test_type_scale_for_dispatch(self):
        self.assertEqual(theme.font("title", "dispatch"), ("Helvetica", 20, "bold"))
        self.assertEqual(theme.font("section", "dispatch"), ("Helvetica", 15, "bold"))
        self.assertEqual(theme.font("body", "dispatch"), ("Helvetica", 13))
        self.assertEqual(theme.font("caption", "dispatch"), ("Helvetica", 11))
        mono = theme.font("mono", "dispatch")
        self.assertEqual(mono[1], 12)

    def test_type_scale_follows_preset_size(self):
        self.assertEqual(theme.font("title", "bus"), ("Verdana", 19, "bold"))
        self.assertEqual(theme.font("caption", "bus"), ("Verdana", 10))

    def test_unknown_kind_raises(self):
        with self.assertRaises(ValueError):
            theme.font("huge", "dispatch")

    def test_family_fallback_when_missing(self):
        self.assertEqual(theme.resolve_family("Helvetica", ["Helvetica", "Arial"], "Sans"), "Helvetica")
        self.assertEqual(theme.resolve_family("Verdana", ["Arial"], "Sans"), "Sans")

    def test_family_match_ignores_case(self):
        self.assertEqual(theme.resolve_family("helvetica", ["Helvetica"], "Sans"), "Helvetica")


class ApplyTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"no display: {error}")
        self.root.withdraw()

    def tearDown(self):
        self.root.destroy()
        theme._active.update(name="dispatch", family=None)

    def test_apply_every_preset(self):
        for name, preset in theme.PRESETS.items():
            with self.subTest(name=name):
                style = theme.apply(self.root, name)
                self.assertEqual(style.theme_use(), "clam")
                self.assertEqual(int(style.lookup("Treeview", "rowheight")), preset["ROW_HEIGHT"])
                self.assertEqual(style.lookup("Treeview", "fieldbackground").upper(), preset["SURFACE"])
                self.assertEqual(style.lookup("Accent.TButton", "background").upper(), preset["ACCENT"])
                self.assertEqual(style.lookup("Danger.TButton", "background").upper(), preset["DANGER"])
                self.assertEqual(self.root.cget("background").upper(), preset["BG"])
                selected = style.map("Treeview", "background")
                self.assertIn(preset["ACCENT"], [c.upper() for c in _colors(selected)])
                default = tkfont.nametofont("TkDefaultFont", root=self.root)
                self.assertEqual(default.cget("size"), preset["FONT_SIZE"])

    def test_apply_unknown_falls_back_to_dispatch(self):
        theme.apply(self.root, "nope")
        self.assertEqual(self.root.cget("background").upper(), "#F6F1E7")

    def test_apply_resolves_family_against_installed_fonts(self):
        theme.apply(self.root, "bus")
        family = theme.font("body")[0]
        self.assertIn(family.lower(), [f.lower() for f in tkfont.families(self.root)])


def _colors(state_map) -> list[str]:
    """Pull the color values out of a ttk style map."""
    return [str(entry[-1]) for entry in state_map]


if __name__ == "__main__":
    unittest.main()
