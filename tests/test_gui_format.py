from __future__ import annotations

import unittest
from datetime import date, datetime

from freight_desk.gui import format as fmt
from freight_desk.models import BOOKED, CANCELLED, DROPPED, HELD, NEEDS_YOU, NEW
from tests.helpers import make_order

TODAY = date(2026, 7, 28)


class LabelTests(unittest.TestCase):
    def test_po_label_shows_the_copy_number_but_never_the_raw_suffix(self):
        self.assertEqual(fmt.po_label("10517"), "PO 10517")
        self.assertEqual(fmt.po_label("10517#2"), "PO 10517 (copy 2)")
        self.assertEqual(fmt.po_label("10517#x"), "PO 10517")

    def test_size_text_shows_pallets_weight_and_value(self):
        order = make_order(pallets=4, weight_lb=2800.0, order_value_usd=3900.0)
        self.assertEqual(fmt.size_text(order), "4 pallets · 2,800 lb · $3,900")
        self.assertEqual(fmt.size_text(make_order(pallets=1, weight_lb=640.4, order_value_usd=None)),
                         "1 pallet · 640 lb")

    def test_size_text_says_plainly_when_a_part_is_missing(self):
        order = make_order(pallets=None, weight_lb=None, order_value_usd=1200.0)
        self.assertEqual(fmt.size_text(order), "no pallet count · no weight · $1,200")

    def test_money(self):
        self.assertEqual(fmt.money(1180), "$1,180.00")
        self.assertEqual(fmt.money(871.567), "$871.57")
        self.assertEqual(fmt.whole_money(40598.4), "$40,598")

    def test_address_text_is_readable(self):
        self.assertEqual(fmt.address_text("740 N 3RD ST", "MARINETTE", "WI", "54143"),
                         "740 N 3rd St, Marinette, WI 54143")

    def test_receiving_hours_in_twelve_hour_time(self):
        self.assertEqual(fmt.hours_text("7:30-14:30"), "7:30 AM–2:30 PM")
        self.assertEqual(fmt.hours_text("6:00-12:00"), "6:00 AM–12:00 PM")
        self.assertEqual(fmt.hours_text("by appointment"), "by appointment")


class DateTests(unittest.TestCase):
    def test_due_text(self):
        self.assertEqual(fmt.due_text(date(2026, 7, 31), TODAY), "Due Jul 31 · in 3 days")
        self.assertEqual(fmt.due_text(TODAY, TODAY), "Due today")
        self.assertEqual(fmt.due_text(date(2026, 7, 29), TODAY), "Due tomorrow")
        self.assertEqual(fmt.due_text(date(2026, 7, 26), TODAY), "Due Jul 26 · 2 days ago")
        self.assertEqual(fmt.due_text(date(2026, 7, 27), TODAY), "Due Jul 27 · 1 day ago")
        self.assertEqual(fmt.due_text(None, TODAY), "No due date")

    def test_short_due_for_the_queue_card(self):
        self.assertEqual(fmt.due_short(date(2026, 8, 6), TODAY), "Aug 6 · 9 days")
        self.assertEqual(fmt.due_short(TODAY, TODAY), "Today")
        self.assertEqual(fmt.due_short(date(2026, 7, 29), TODAY), "Tomorrow")
        self.assertEqual(fmt.due_short(date(2026, 7, 25), TODAY), "3 days late")
        self.assertEqual(fmt.due_short(None, TODAY), "No due date")

    def test_urgent_means_due_within_a_day_or_missing(self):
        self.assertTrue(fmt.due_urgent(date(2026, 7, 29), TODAY))
        self.assertTrue(fmt.due_urgent(date(2026, 7, 20), TODAY))
        self.assertTrue(fmt.due_urgent(None, TODAY))
        self.assertFalse(fmt.due_urgent(date(2026, 7, 30), TODAY))

    def test_clock_and_day_title(self):
        self.assertEqual(fmt.clock_text(datetime(2026, 7, 28, 7, 5)), "7:05 AM")
        self.assertEqual(fmt.clock_text(datetime(2026, 7, 28, 17, 0)), "5:00 PM")
        self.assertEqual(fmt.day_title(datetime(2026, 7, 28, 10, 45)), "Tue, Jul 28 · 10:45 AM")

    def test_day_name_reads_like_words(self):
        self.assertEqual(fmt.day_name_text("summer_rush_day"), "Summer rush day")


class StatusTests(unittest.TestCase):
    def test_status_line(self):
        self.assertEqual(fmt.status_line(214, 205, 3), "214 orders · 205 handled on their own · 3 need you")
        self.assertEqual(fmt.status_line(1, 0, 1), "1 order · 0 handled on their own · 1 needs you")
        self.assertEqual(fmt.status_line(0, 0, 0), "No orders yet")

    def test_status_pill_never_shows_a_raw_code(self):
        for status in (BOOKED, NEEDS_YOU, HELD, CANCELLED, DROPPED, NEW, "READY"):
            text, kind = fmt.status_pill(status)
            self.assertNotIn("_", text)
            self.assertNotEqual(text.upper(), text)
            self.assertIn(kind, ("booked", "needs_you", "held", "cancelled", "dropped", "fixed"))
        self.assertEqual(fmt.status_pill(HELD), ("On hold", "held"))

    def test_empty_state(self):
        title, body = fmt.empty_state(214, 205)
        self.assertEqual(title, "Nothing needs you right now")
        self.assertEqual(body, "205 of 214 orders were handled on their own today.")
        self.assertIn("No orders yet", fmt.empty_state(0, 0)[1])


class OptionTests(unittest.TestCase):
    OPTIONS = [
        {"label": "Book Great Lakes Transit $665.36", "action": "choose_carrier",
         "args": {"carrier_id": "GLT"}, "primary": True, "above_cap": True},
        {"label": "Book Prairie Line $586.54 (declined earlier)", "action": "choose_carrier",
         "args": {"carrier_id": "PRL"}},
        {"label": "Edit a field…", "action": "edit_field", "args": {}},
        {"label": "Hold", "action": "hold", "args": {}},
        {"label": "Cancel", "action": "cancel", "args": {}},
    ]

    def test_option_buttons_map_kind_shortcut_and_group(self):
        specs = fmt.button_specs(self.OPTIONS)
        self.assertEqual([s["kind"] for s in specs], ["primary", "secondary", "secondary", "secondary", "danger"])
        self.assertEqual([s["shortcut"] for s in specs], ["1", "2", "3", "4", "5"])
        self.assertEqual([s["group"] for s in specs], ["decide", "decide", "more", "more", "more"])
        self.assertIs(specs[0]["option"], self.OPTIONS[0])

    def test_a_primary_edit_stays_with_the_decision(self):
        options = [{"label": "Edit a field…", "action": "edit_field", "args": {}, "primary": True},
                   {"label": "Hold", "action": "hold", "args": {}}]
        self.assertEqual([s["group"] for s in fmt.button_specs(options)], ["decide", "more"])

    def test_only_nine_shortcuts(self):
        options = [{"label": f"Book {i}", "action": "choose_carrier", "args": {}} for i in range(11)]
        shortcuts = [s["shortcut"] for s in fmt.button_specs(options)]
        self.assertEqual(shortcuts[:9], [str(i) for i in range(1, 10)])
        self.assertEqual(shortcuts[9:], [None, None])

    def test_primary_index(self):
        self.assertEqual(fmt.primary_index(self.OPTIONS), 0)
        self.assertIsNone(fmt.primary_index([{"label": "Cancel", "action": "cancel", "args": {}}]))

    def test_over_cap_amount_uses_the_latest_cap(self):
        order = make_order(options=[{"carrier_id": "GLT", "price": 665.36}, {"carrier_id": "PRL", "price": 586.54}])
        events = [{"kind": "PRICED", "data": {"cap": 700.0}}, {"kind": "PRICED", "data": {"cap": 642.95}},
                  {"kind": "DECLINED", "data": {"carrier_id": "PRL"}}]
        self.assertAlmostEqual(fmt.over_cap_amount(order, events, "GLT"), 22.41)
        self.assertIsNone(fmt.over_cap_amount(order, events, "PRL"))
        self.assertIsNone(fmt.over_cap_amount(order, [], "GLT"))

    def test_over_cap_question(self):
        self.assertEqual(fmt.over_cap_question(22.41), "This is $22.41 over the cap. Book anyway?")
        self.assertEqual(fmt.over_cap_question(None), "This is over the price cap. Book anyway?")

    def test_over_cap_detail_names_the_carrier_the_price_and_the_cap(self):
        order = make_order(po_number="4600186", order_id="4600186", options=[{"carrier_id": "GLTR", "price": 665.36}])
        self.assertEqual(fmt.over_cap_detail(order, "GLTR", "Great Lakes Transit", 22.41),
                         "Great Lakes Transit charges $665.36. The cap for PO 4600186 is $642.95.")
        self.assertEqual(fmt.over_cap_detail(order, "GLTR", "Great Lakes Transit", None),
                         "Great Lakes Transit charges $665.36 for PO 4600186.")

    def test_address_tiles_name_the_address_they_ship_to(self):
        order = make_order(street="740 FAIRGROUND CT", city="MARINETTE", options=[
            {"label": "As ordered", "carrier_id": "LAKE", "carrier_name": "Lakeshore Carriers", "price": 805.12},
            {"label": "Suggested address", "carrier_id": "LAKE", "carrier_name": "Lakeshore Carriers", "price": 720.12}],
            suggestion={"field": "address", "before": {}, "after": {"street": "2660 CARDINAL DR", "city": "WAUSAU",
                                                                   "state": "WI", "zip": "54401"}})
        cards = fmt.price_cards(order)
        self.assertTrue(cards[0]["detail"].startswith("740 Fairground Ct, Marinette"))
        self.assertTrue(cards[1]["detail"].startswith("2660 Cardinal Dr, Wausau"))

    def test_over_cap_detail_without_a_price_is_still_a_sentence(self):
        order = make_order(order_id="4600186", options=[])
        self.assertEqual(fmt.over_cap_detail(order, "GLTR", "Great Lakes Transit", None),
                         "Great Lakes Transit is over the price cap for PO 4600186.")

    def test_price_cards_flag_problems_in_plain_words(self):
        order = make_order(options=[
            {"label": "As ordered", "carrier_name": None, "price": None, "workable": False,
             "above_cap": False, "note": "No carrier can take it this way", "delivery_date": None, "transit_days": None},
            {"label": "Suggested address", "carrier_name": "Lakeshore Carriers", "carrier_id": "LAKE", "price": 676.72,
             "workable": True, "above_cap": False, "note": "", "delivery_date": "2026-08-03", "transit_days": 2},
            {"label": "Prairie Line", "carrier_name": "Prairie Line", "carrier_id": "PRL", "price": 384.97,
             "workable": False, "above_cap": True, "note": "School closed", "delivery_date": "2026-08-07",
             "transit_days": 3},
        ])
        cards = fmt.price_cards(order, declined={"PRL"})
        self.assertEqual(cards[0]["price"], "—")
        self.assertEqual(cards[0]["flags"], ["No carrier can take it this way"])
        self.assertEqual(cards[1]["price"], "$676.72")
        self.assertEqual(cards[1]["detail"], "Lakeshore Carriers · arrives Aug 3 · 2 days")
        self.assertEqual(cards[1]["flags"], [])
        self.assertEqual(cards[2]["detail"], "arrives Aug 7 · 3 days")
        self.assertEqual(cards[2]["flags"], ["Over the price cap", "Arrives after the due date", "Declined earlier"])


class RecommendedCardTests(unittest.TestCase):
    def test_the_recommended_choice_points_at_its_price_card(self):
        carriers = make_order(reason_code="NO_CARRIER_UNDER_CAP",
                              options=[{"label": "Lakeshore Carriers", "carrier_id": "LAKE"},
                                       {"label": "Great Lakes Transit", "carrier_id": "GLT"}])
        choices = [{"label": "Book Great Lakes Transit $665.36", "action": "choose_carrier",
                    "args": {"carrier_id": "GLT"}, "primary": True}]
        self.assertEqual(fmt.recommended_card(carriers, choices), 1)
        address = make_order(reason_code="ADDR_NEW_DESTINATION",
                             options=[{"label": "As ordered"}, {"label": "Suggested address"}])
        confirm = [{"label": "Book as ordered", "action": "confirm", "args": {}, "primary": True}]
        accept = [{"label": "Use suggested fix", "action": "accept_suggestion", "args": {}, "primary": True}]
        self.assertEqual(fmt.recommended_card(address, confirm), 0)
        self.assertEqual(fmt.recommended_card(address, accept), 1)
        self.assertIsNone(fmt.recommended_card(address, [{"label": "Hold", "action": "hold", "args": {}}]))


class EditTests(unittest.TestCase):
    def test_edit_fields_have_plain_names_and_no_po(self):
        names = dict(fmt.EDIT_FIELDS)
        self.assertNotIn("po_number", names)
        self.assertEqual(names["weight_lb"], "Weight (lb)")
        self.assertEqual(names["zip"], "ZIP code")
        self.assertTrue(all("_" not in label for label in names.values()))

    def test_default_field_follows_the_reason(self):
        self.assertEqual(fmt.default_edit_field("WEIGHT_DECIMAL"), "weight_lb")
        self.assertEqual(fmt.default_edit_field("DATES_BACKWARDS"), "due_date")
        self.assertEqual(fmt.default_edit_field("ADDR_ZIP_WRONG"), "zip")
        self.assertEqual(fmt.default_edit_field("TOO_BIG_FOR_LTL"), "pallets")
        self.assertEqual(fmt.default_edit_field(None), "weight_lb")

    def test_field_text_is_what_a_person_would_type(self):
        order = make_order(weight_lb=1800.0, due_date=date(2026, 8, 20), pallets=None)
        self.assertEqual(fmt.field_text(order, "weight_lb"), "1800")
        self.assertEqual(fmt.field_text(order, "due_date"), "2026-08-20")
        self.assertEqual(fmt.field_text(order, "pallets"), "")
        self.assertEqual(fmt.field_text(make_order(weight_lb=12.5), "weight_lb"), "12.5")

    def test_suggestion_text(self):
        zip_fix = {"field": "zip", "before": "57703", "after": "53703"}
        self.assertEqual(fmt.suggestion_text(zip_fix), "ZIP code: 57703 → 53703")
        address = {"field": "address",
                   "before": {"street": "740 FAIRGROUND CT", "city": "MARINETTE", "state": "WI", "zip": "54143"},
                   "after": {"street": "2660 CARDINAL DR", "city": "WAUSAU", "state": "WI", "zip": "54401"}}
        self.assertEqual(fmt.suggestion_text(address),
                         "Address: 740 Fairground Ct, Marinette, WI 54143 → 2660 Cardinal Dr, Wausau, WI 54401")


class MessageTests(unittest.TestCase):
    def test_plain_message_writes_iso_dates_as_short_dates(self):
        self.assertEqual(fmt.plain_message("Booked: ships 2026-07-30, arrives 2026-08-03"),
                         "Booked: ships Jul 30, arrives Aug 3")


class OutcomeTests(unittest.TestCase):
    def test_outcome_toast_for_each_result(self):
        booked = make_order(status=BOOKED, price=1180.0, carrier_id="BADG", order_id="10001")
        self.assertEqual(fmt.outcome_toast(booked, "Badger Freight"),
                         ("PO 10001 booked with Badger Freight for $1,180.00", "ok"))
        self.assertEqual(fmt.outcome_toast(make_order(status=HELD, order_id="10001"), None),
                         ("PO 10001 is on hold", "info"))
        self.assertEqual(fmt.outcome_toast(make_order(status=CANCELLED, order_id="10001#2"), None),
                         ("PO 10001 (copy 2) cancelled", "info"))
        text, kind = fmt.outcome_toast(make_order(status=NEEDS_YOU, reason_code="SCHOOL_CLOSED", order_id="1"), None)
        self.assertEqual((text, kind), ("PO 1 still needs you: School closed", "info"))

    def test_event_glyphs_cover_every_kind_with_a_tone(self):
        for kind in ("ARRIVED", "CLEANED", "FIX", "PRICED", "OFFERED", "DECLINED", "DECISION", "UNBOOKED",
                     "BOOKED", "NEEDS_YOU", "HELD", "CANCELLED", "DROPPED", "SOMETHING_NEW"):
            glyph, tone = fmt.event_glyph(kind)
            self.assertTrue(glyph)
            self.assertIn(tone, ("ok", "danger", "accent", "muted"))
        self.assertEqual(fmt.event_glyph("DECLINED")[1], "danger")
        self.assertEqual(fmt.event_glyph("BOOKED")[1], "ok")


if __name__ == "__main__":
    unittest.main()
