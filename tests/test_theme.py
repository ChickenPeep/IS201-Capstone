from __future__ import annotations

import re
import unittest

try:
    import tkinter as tk
except ImportError:  # some Pythons (e.g. Homebrew without python-tk) have no tkinter
    raise unittest.SkipTest("tkinter is not installed, so the window tests are skipped") from None
from tkinter import font as tkfont

from freight_desk.gui import theme, widgets

KEYS = {
    "BG", "SURFACE", "TEXT", "MUTED", "ACCENT", "ON_ACCENT", "DANGER", "OK", "BORDER", "ATTENTION",
    "FONT_FAMILY", "FONT_SIZE", "PAD", "ROW_HEIGHT",
}
COLOR_KEYS = ["BG", "SURFACE", "TEXT", "MUTED", "ACCENT", "ON_ACCENT", "DANGER", "OK", "BORDER", "ATTENTION"]
HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")


class PresetTests(unittest.TestCase):
    def test_exactly_four_presets(self):
        self.assertEqual(set(theme.PRESETS), {"dispatch", "night", "bus", "clean"})

    def test_every_preset_has_all_fourteen_keys(self):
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
            "dispatch": ("#F1F4F8 #FFFFFF #1F2328 #5F6672 #1F5AA6 #FFFFFF #B42318 #1E7B4A #D8DEE7 #B54708", "Helvetica", 13, 10, 30),
            "night": ("#0C0E13 #171A21 #ECEAE4 #9A9DA6 #F4A840 #1C1008 #FF8A7A #3DD68C #2B2F38 #FDBA74", "Helvetica", 13, 10, 30),
            "bus": ("#FBF6E9 #FFFDF7 #22201C #6E6658 #22201C #FFFFFF #C2410C #3F7D3A #E3D9BF #B45309", "Verdana", 12, 10, 30),
            "clean": ("#F4F5F7 #FFFFFF #111827 #6B7280 #15803D #FFFFFF #DC2626 #15803D #E5E7EB #C2410C", "Helvetica", 13, 14, 36),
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
        self.assertEqual(theme.PRESETS["dispatch"]["BG"], "#F1F4F8")

    def test_chart_colors_are_blue_for_fixed_and_the_needs_you_orange_for_set_aside(self):
        self.assertEqual(theme.CHART_COLORS("dispatch"), ("#1F5AA6", "#B54708"))
        self.assertEqual(theme.CHART_COLORS("night"), ("#5290E6", "#D9823A"))
        self.assertEqual(theme.CHART_COLORS("nope"), theme.CHART_COLORS("dispatch"))
        self.assertEqual(set(theme.CHART_PAIRS), set(theme.PRESETS))


class HoverAndChartTests(unittest.TestCase):
    def test_hover_is_visible_on_the_card_in_every_preset(self):
        for name in theme.PRESETS:
            c = theme.palette(name)
            with self.subTest(name=name):
                self.assertGreaterEqual(theme.contrast(c["hover"], c["surface"]), 1.18)

    def test_chart_colors_show_on_the_card_and_apart_from_each_other_in_every_preset(self):
        for name in theme.PRESETS:
            surface = theme.palette(name)["surface"]
            fixed, set_aside = theme.CHART_COLORS(name)
            with self.subTest(name=name):
                for color in (fixed, set_aside):
                    self.assertGreaterEqual(theme.contrast(color, surface), theme.AA_LARGE)
                for color in theme.CHART_COLORS(name, paper=True):  # the saved chart, always on white
                    self.assertGreaterEqual(theme.contrast(color, "#FFFFFF"), theme.AA_LARGE)
                red, _green, blue = theme._rgb(fixed)
                self.assertGreater(blue, red, "fixed is a blue")
                red, _green, blue = theme._rgb(set_aside)
                self.assertGreater(red, blue, "set aside is an orange")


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


class ContrastTests(unittest.TestCase):
    def test_contrast_extremes_and_symmetry(self):
        self.assertAlmostEqual(theme.contrast("#000000", "#FFFFFF"), 21.0, places=2)
        self.assertAlmostEqual(theme.contrast("#FFFFFF", "#FFFFFF"), 1.0, places=2)
        self.assertAlmostEqual(theme.contrast("#1F4E79", "#F6F1E7"), theme.contrast("#F6F1E7", "#1F4E79"))

    def test_contrast_known_value(self):
        # #777777 on white is the classic "just misses AA" grey: 4.48:1.
        self.assertAlmostEqual(theme.contrast("#777777", "#FFFFFF"), 4.48, places=2)

    def test_every_configured_pair_meets_its_minimum_in_every_preset(self):
        for name in theme.PRESETS:
            pairs = theme.text_pairs(name)
            self.assertGreater(len(pairs), 30)
            for what, fg, bg, minimum in pairs:
                with self.subTest(name=name, what=what):
                    self.assertGreaterEqual(theme.contrast(fg, bg), minimum, f"{fg} on {bg}")

    def test_relaxed_minimum_only_for_large_bold_text_and_borders(self):
        for name in theme.PRESETS:
            for what, _fg, _bg, minimum in theme.text_pairs(name):
                if minimum < 4.5:
                    with self.subTest(name=name, what=what):
                        self.assertEqual(minimum, 3.0)
                        self.assertTrue(what.startswith(("title", "border")), what)

    def test_brief_values_survive_derivation(self):
        # Derived on-background variants must not rewrite the presets themselves.
        self.assertEqual(theme.PRESETS["dispatch"]["MUTED"], "#5F6672")
        self.assertEqual(theme.PRESETS["clean"]["DANGER"], "#DC2626")


class FontTests(unittest.TestCase):
    def test_type_scale_for_dispatch(self):
        self.assertEqual(theme.font("title", "dispatch"), ("Helvetica", 20, "bold"))
        self.assertEqual(theme.font("section", "dispatch"), ("Helvetica", 15, "bold"))
        self.assertEqual(theme.font("body", "dispatch"), ("Helvetica", 13))
        self.assertEqual(theme.font("caption", "dispatch"), ("Helvetica", 11))
        mono = theme.font("mono", "dispatch")
        self.assertEqual(mono[1], 12)

    def test_display_size_for_kpi_numbers(self):
        self.assertEqual(theme.font("display", "dispatch"), ("Helvetica", 28, "bold"))
        self.assertEqual(theme.font("display", "bus"), ("Verdana", 27, "bold"))

    def test_type_scale_follows_preset_size(self):
        self.assertEqual(theme.font("title", "bus"), ("Verdana", 19, "bold"))
        self.assertEqual(theme.font("caption", "bus"), ("Verdana", 10))

    def test_explicit_name_ignores_live_state(self):
        theme._active.update(name="dispatch", family="Comic Sans MS", mono="Papyrus")
        try:
            self.assertEqual(theme.font("body", "dispatch"), ("Helvetica", 13))
            self.assertEqual(theme.font("mono", "dispatch"), ("Courier", 12))
        finally:
            theme._reset()

    def test_active_name_defaults_to_dispatch(self):
        theme._reset()
        self.assertEqual(theme.active_name(), "dispatch")

    def test_reset_restores_initial_state(self):
        theme._active.update(name="night", family="X", mono="Y")
        theme._reset()
        self.assertEqual(theme._active, {"name": "dispatch", "family": None, "mono": None})
        self.assertEqual(theme.font("body"), ("Helvetica", 13))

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
        widgets.pin_text_scaling(self.root)  # as app.py does, so Windows lays out the same 13px text
        self.root.withdraw()

    def tearDown(self):
        self.root.destroy()
        theme._reset()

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

    def test_named_styles_fonts_and_colors(self):
        for name in theme.PRESETS:
            with self.subTest(name=name):
                style = theme.apply(self.root, name)
                palette = theme.palette(name)
                family = theme.font("body")[0]
                self.assertEqual(_font(self.root, style.lookup("Title.TLabel", "font")), (family, theme.get(name)["FONT_SIZE"] + 7, "bold"))
                self.assertEqual(_font(self.root, style.lookup("Section.TLabel", "font")), (family, theme.get(name)["FONT_SIZE"] + 2, "bold"))
                self.assertEqual(_hex(self.root, style.lookup("Muted.TLabel", "foreground")), palette["muted_text"])
                self.assertEqual(_hex(self.root, style.lookup("Title.TLabel", "foreground")), theme.get(name)["TEXT"])
                for entry in ("TEntry", "TCombobox"):
                    self.assertEqual(_hex(self.root, style.lookup(entry, "bordercolor", ["focus"])), palette["focus_border"])
                    self.assertEqual(_hex(self.root, style.lookup(entry, "bordercolor")), palette["input_border"])
                self.assertEqual(_hex(self.root, style.lookup("Danger.TButton", "foreground")), palette["danger_label"])
                for named in ("TkDefaultFont", "TkTextFont", "TkHeadingFont"):
                    self.assertEqual(tkfont.nametofont(named, root=self.root).cget("family"), family)

    def test_card_label_variants_sit_on_surface(self):
        style = theme.apply(self.root, "dispatch")
        surface = theme.get("dispatch")["SURFACE"]
        for variant in ("Card", "CardMuted", "CardSection", "CardTitle", "CardCaption", "CardDanger", "CardOk"):
            with self.subTest(variant=variant):
                self.assertEqual(_hex(self.root, style.lookup(f"{variant}.TLabel", "background")), surface)

    def test_live_styles_meet_contrast(self):
        """Read colors back from ttk itself, state by state, so this checks what apply() really set."""
        checks = [
            # style, state, foreground option, background option, minimum
            ("TLabel", [], "foreground", "background", 4.5),
            ("Muted.TLabel", [], "foreground", "background", 4.5),
            ("Caption.TLabel", [], "foreground", "background", 4.5),
            ("Danger.TLabel", [], "foreground", "background", 4.5),
            ("Ok.TLabel", [], "foreground", "background", 4.5),
            ("Title.TLabel", [], "foreground", "background", 3.0),
            ("Section.TLabel", [], "foreground", "background", 4.5),
            ("TLabelframe.Label", [], "foreground", "background", 4.5),
        ] + [(f"{v}.TLabel", [], "foreground", "background", 3.0 if v == "CardTitle" else 4.5)
             for v in ("Card", "CardMuted", "CardSection", "CardTitle", "CardCaption", "CardDanger", "CardOk")] + [
            (button, state, "foreground", "background", 4.5)
            for button in ("TButton", "Accent.TButton", "Danger.TButton")
            for state in ([], ["active"], ["pressed"], ["disabled"])
        ] + [
            ("TEntry", [], "foreground", "fieldbackground", 4.5),
            ("TEntry", ["disabled"], "foreground", "fieldbackground", 4.5),
            ("TCombobox", ["readonly"], "foreground", "fieldbackground", 4.5),
            ("TCombobox", ["focus"], "selectforeground", "selectbackground", 4.5),
            ("TCheckbutton", [], "foreground", "background", 4.5),
            ("Treeview", [], "foreground", "fieldbackground", 4.5),
            ("Treeview", ["selected"], "foreground", "background", 4.5),
            ("Treeview.Heading", [], "foreground", "background", 4.5),
            ("Treeview.Heading", ["active"], "foreground", "background", 4.5),
            ("Treeview.Heading", ["pressed"], "foreground", "background", 4.5),
            ("TNotebook.Tab", [], "foreground", "background", 4.5),
            ("TNotebook.Tab", ["active"], "foreground", "background", 4.5),
            ("TNotebook.Tab", ["selected"], "foreground", "background", 4.5),
        ]
        for name in theme.PRESETS:
            style = theme.apply(self.root, name)
            for style_name, state, fg_option, bg_option, minimum in checks:
                with self.subTest(name=name, style=style_name, state=state):
                    fg = _hex(self.root, style.lookup(style_name, fg_option, state))
                    bg = _hex(self.root, style.lookup(style_name, bg_option, state))
                    self.assertGreaterEqual(theme.contrast(fg, bg), minimum, f"{fg} on {bg}")
            with self.subTest(name=name, check="window bg"):
                self.assertGreaterEqual(theme.contrast(theme.get(name)["TEXT"], _hex(self.root, self.root.cget("background"))), 4.5)

    def test_fallback_family_is_the_original_system_font(self):
        original = tkfont.nametofont("TkDefaultFont", root=self.root).actual("family")
        theme.apply(self.root, "dispatch")
        self.assertEqual(theme._system_default_family, original)
        # A second apply must not mistake the theme's own family for the system default.
        theme.apply(self.root, "bus")
        self.assertEqual(theme._system_default_family, original)

    def test_apply_unknown_falls_back_to_dispatch(self):
        theme.apply(self.root, "nope")
        self.assertEqual(self.root.cget("background").upper(), "#F1F4F8")

    def test_apply_resolves_family_against_installed_fonts(self):
        theme.apply(self.root, "bus")
        family = theme.font("body")[0]
        self.assertIn(family.lower(), [f.lower() for f in tkfont.families(self.root)])


def _hex(root: tk.Misc, color: str) -> str:
    """Normalize any Tk color (name or hex) to uppercase #RRGGBB."""
    red, green, blue = (value // 257 for value in root.winfo_rgb(str(color)))
    return f"#{red:02X}{green:02X}{blue:02X}"


def _font(root: tk.Misc, spec) -> tuple:
    """Turn a ttk font lookup into (family, size[, 'bold']) for comparison."""
    actual = tkfont.Font(root=root, font=spec)
    family, size, weight = actual.cget("family"), actual.cget("size"), actual.cget("weight")
    return (family, size, "bold") if weight == "bold" else (family, size)


def _colors(state_map) -> list[str]:
    """Pull the color values out of a ttk style map."""
    return [str(entry[-1]) for entry in state_map]


if __name__ == "__main__":
    unittest.main()
