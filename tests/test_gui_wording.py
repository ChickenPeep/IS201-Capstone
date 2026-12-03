from __future__ import annotations

import unittest

from freight_desk.gui import wording
from tests.helpers import make_order

NAMES = {"C053": "Willowquist Middle School", "C017": "Heronmoor Middle School", "C020": "Kestrelwick High School"}


class ReadableTests(unittest.TestCase):
    def test_customer_codes_become_school_names(self):
        self.assertEqual(wording.readable("New destination for customer C053: 1 MAIN ST, OSHKOSH, WI 54901", NAMES),
                         "New destination for Willowquist Middle School: 1 Main St, Oshkosh, WI 54901")
        self.assertEqual(wording.readable("customer C053's known address", NAMES),
                         "Willowquist Middle School's known address")
        self.assertEqual(wording.readable("Heronmoor Middle School (C017) starts school", NAMES),
                         "Heronmoor Middle School starts school")
        self.assertEqual(wording.readable("is 100% like C020 Kestrelwick High School", NAMES),
                         "is 100% like Kestrelwick High School")

    def test_an_unknown_customer_code_keeps_a_plain_word(self):
        self.assertEqual(wording.readable("customer C999's known address", NAMES), "customer C999's known address")

    def test_uppercase_addresses_read_in_title_case_but_codes_stay(self):
        self.assertEqual(wording.readable("8710 LAKESHORE RD, MARSHFIELD, WI 54449 (12 past orders)", {}),
                         "8710 Lakeshore Rd, Marshfield, WI 54449 (12 past orders)")
        self.assertEqual(wording.readable("ZIP table: 53140 is KENOSHA, WI", {}), "ZIP table: 53140 is Kenosha, WI")
        self.assertEqual(wording.readable("'KEOSHA' is 92% like KENOSHA and the state WI matches", {}),
                         "Keosha is a close match for Kenosha, and the state WI matches")
        self.assertEqual(wording.readable("4510 N HERITAGE CT (7 past orders)", {}), "4510 N Heritage Ct (7 past orders)")
        self.assertEqual(wording.readable("product list: PAP-100 is 900 lb per pallet of FUR-310", {}),
                         "product list: PAP-100 is 900 lb per pallet of FUR-310")
        self.assertEqual(wording.readable("one LTL truck, PO 10 and the ZIP", {}), "one LTL truck, PO 10 and the ZIP")

    def test_big_weights_get_thousands_separators(self):
        self.assertEqual(wording.readable("1050 lb implies 3.5 pallets; 9 pallets implies 2700 lb", {}),
                         "1,050 lb implies 3.5 pallets; 9 pallets implies 2,700 lb")
        self.assertEqual(wording.readable("ZIP 54449 and 980 lb", {}), "ZIP 54449 and 980 lb")

    def test_iso_dates_and_field_names_are_written_for_people(self):
        self.assertEqual(wording.readable("due 2026-07-28, ships 2026-07-30", {}), "due Jul 28, ships Jul 30")
        self.assertEqual(wording.readable("arrival_time, pallets, weight_lb", {}), "arrival time, pallets, weight")


class TimelineWordsTests(unittest.TestCase):
    def test_no_internal_codes_or_status_names_in_event_lines(self):
        self.assertEqual(wording.readable("Fixed the customer: C020X → C020", NAMES),
                         "Matched the school: Kestrelwick High School")
        self.assertEqual(wording.readable("Fixed the status: NEW → DROPPED", NAMES),
                         "Dropped as an exact duplicate of an earlier order with this PO number")
        self.assertEqual(wording.readable("database: PO 4600015 is already there (status READY)", NAMES),
                         "database: PO 4600015 is already there (ready to book)")

    def test_weights_carry_units_and_separators(self):
        self.assertEqual(wording.readable("Fixed the weight: 263 → 2630", NAMES), "Fixed the weight: 263 lb → 2,630 lb")
        self.assertEqual(wording.readable("Fixed the weight: (blank) → 3000", NAMES),
                         "Fixed the weight: (blank) → 3,000 lb")

    def test_a_self_comparison_reads_as_a_match(self):
        self.assertEqual(wording.readable("customer list: 'Kestrelwick High School' is 100% like C020 Kestrelwick "
                                          "High School", NAMES),
                         "customer list: Kestrelwick High School matches exactly")


class NewDestinationTests(unittest.TestCase):
    def test_the_headline_says_school_and_the_evidence_adds_the_usual_address(self):
        order = make_order(reason_code="ADDR_NEW_DESTINATION", street="740 FAIRGROUND CT", city="MARINETTE",
                           state="WI", zip="54143",
                           reason_text="New destination: this customer has never shipped here",
                           evidence=["New destination for customer C053: 740 FAIRGROUND CT, MARINETTE, WI 54143"],
                           suggestion={"field": "address", "after": {"street": "2660 CARDINAL DR", "city": "WAUSAU",
                                                                     "state": "WI", "zip": "54401"},
                                       "evidence": ["customer C053's usual address is 2660 CARDINAL DR, WAUSAU, WI "
                                                    "54401 (14 past orders)", "740 FAIRGROUND CT is new"]})
        self.assertEqual(wording.readable(order.reason_text, NAMES), "New destination: this school has never shipped here")
        self.assertEqual(wording.evidence_lines(order, NAMES),
                         ["Ships to 740 Fairground Ct, Marinette, WI 54143; usually 2660 Cardinal Dr, Wausau "
                          "(14 past orders)"])


class SuggestionEvidenceTests(unittest.TestCase):
    def test_a_new_destination_box_does_not_repeat_the_usual_address(self):
        order = make_order(reason_code="ADDR_NEW_DESTINATION",
                           suggestion={"field": "address", "after": {"street": "2660 CARDINAL DR", "city": "WAUSAU"},
                                       "evidence": ["customer C053's usual address is 2660 CARDINAL DR, WAUSAU, WI "
                                                    "54401 (14 past orders)",
                                                    "740 FAIRGROUND CT, MARINETTE, WI 54143 is a real address in the ZIP "
                                                    "table but new for this customer, so it may be a new building"]},
                           street="740 FAIRGROUND CT", city="MARINETTE", state="WI", zip="54143")
        self.assertEqual(wording.suggestion_evidence(order, NAMES),
                         ["It's a real address in the ZIP table but new for this school, so it may be a new building"])

    def test_other_suggestions_keep_all_their_evidence(self):
        order = make_order(reason_code="ADDR_ZIP_WRONG", suggestion={"field": "zip", "after": "53705",
                                                                     "evidence": ["ZIP table: one", "address history"]})
        self.assertEqual(wording.suggestion_evidence(order, NAMES), ["ZIP table: one", "Address history"])


class NearMatchTests(unittest.TestCase):
    def test_similarity_reads_without_percentages_or_stray_quotes(self):
        self.assertEqual(wording.readable("'8710 LAESHORE RD' is 97% like 8710 LAKESHORE RD and the ZIP 54449 matches",
                                          {}),
                         "8710 Laeshore Rd is a near-exact match for 8710 Lakeshore Rd, and the ZIP 54449 matches")
        self.assertEqual(wording.readable("product list: 'PAP100' is 92% like PAP-100 (Copy and construction paper)",
                                          {}),
                         "product list: PAP100 is a close match for PAP-100 (Copy and construction paper)")


class FixTextTests(unittest.TestCase):
    def test_fixes_are_described_without_codes(self):
        self.assertEqual(wording.fix_text({"field": "customer_id", "before": "C020X", "after": "C020",
                                           "order_id": "10001"}, NAMES), "Matched the school: Kestrelwick High School")
        self.assertEqual(wording.fix_text({"field": "status", "before": "NEW", "after": "DROPPED",
                                           "order_id": "x", "po_number": "4600015"}, NAMES),
                         "Dropped as an exact duplicate of PO 4600015")
        self.assertEqual(wording.fix_text({"field": "weight_lb", "before": 263.0, "after": 2630.0,
                                           "order_id": "1"}, NAMES), "Weight: 263 lb → 2,630 lb")
        self.assertEqual(wording.fix_text({"field": "street", "before": "8710 LAESHORE RD",
                                           "after": "8710 LAKESHORE RD", "order_id": "1"}, NAMES),
                         "Street: 8710 Laeshore Rd → 8710 Lakeshore Rd")


class NowTextTests(unittest.TestCase):
    def test_the_current_value_is_written_for_people(self):
        order = make_order(weight_lb=1050.0, order_value_usd=2100.0, pallets=9, street="8710 LAKESHORE RD")
        self.assertEqual(wording.now_text(order, "weight_lb"), "1,050 lb")
        self.assertEqual(wording.now_text(order, "order_value_usd"), "$2,100")
        self.assertEqual(wording.now_text(order, "pallets"), "9 pallets")
        self.assertEqual(wording.now_text(order, "street"), "8710 Lakeshore Rd")
        self.assertEqual(wording.now_text(order, "due_date"), "Aug 20, 2026")
        self.assertEqual(wording.now_text(make_order(weight_lb=None), "weight_lb"), "blank")


class EvidenceTests(unittest.TestCase):
    def test_a_line_that_repeats_the_headline_keeps_only_what_is_new(self):
        order = make_order(reason_code="DATES_BACKWARDS", reason_text="Due date before ship date",
                           evidence=["Due date before ship date: due 2026-07-28, ships 2026-07-30"])
        self.assertEqual(wording.evidence_lines(order, {}), ["Due Jul 28, ships Jul 30"])

    def test_other_lines_are_only_made_readable(self):
        order = make_order(reason_code="ADDR_NEW_DESTINATION", reason_text="New destination: never shipped here",
                           evidence=["New destination for customer C053: 1 MAIN ST, OSHKOSH, WI 54901"])
        self.assertEqual(wording.evidence_lines(order, NAMES),
                         ["New destination for Willowquist Middle School: 1 Main St, Oshkosh, WI 54901"])

    def test_a_duplicate_says_which_fields_differ(self):
        order = make_order(reason_code="DUPLICATE_PO", reason_text="Duplicate PO number, contents differ",
                           evidence=["Duplicate PO number, contents differ: arrival_time, pallets, weight_lb"])
        self.assertEqual(wording.evidence_lines(order, {}),
                         ["Differs from the first copy in: arrival time, pallets, weight"])


class DuplicateRowsTests(unittest.TestCase):
    def test_rows_compare_the_differing_fields_as_entered(self):
        first = make_order(entered={"pallets": "3", "weight_lb": "1,000 lb", "arrival_time": "09:10", "zip": "54901"})
        copy = make_order(po_number="10001", reason_code="DUPLICATE_PO",
                          evidence=["Duplicate PO number, contents differ: arrival_time, pallets, weight_lb"],
                          entered={"pallets": "4", "weight_lb": "1200", "arrival_time": "11:45", "zip": "54901"})
        self.assertEqual(wording.duplicate_rows(copy, first), [
            ("Arrived", "9:10 AM", "11:45 AM"), ("Pallets", "3", "4"), ("Weight (lb)", "1,000 lb", "1200")])

    def test_no_first_copy_means_no_rows(self):
        self.assertEqual(wording.duplicate_rows(make_order(reason_code="DUPLICATE_PO"), None), [])


class RecommendedNoteTests(unittest.TestCase):
    def options(self, primary_above_cap, action="choose_carrier"):
        return [{"action": action, "primary": True, "above_cap": primary_above_cap,
                 "args": {"carrier_id": "GLTR"}, "label": "Book Great Lakes Transit $665.36"},
                {"action": "choose_carrier", "args": {"carrier_id": "LAKE"}, "label": "Book Lakeshore"}]

    def test_a_recommendation_gives_its_reason(self):
        self.assertEqual(wording.recommended_note(self.options(False), {"LAKE"}),
                         "Recommended: price and reliability")
        self.assertEqual(wording.recommended_note(self.options(False, "confirm"), set()),
                         "Recommended: we never change a real address without you")
        self.assertEqual(wording.recommended_note(self.options(False, "accept_suggestion"), set()),
                         "Recommended: the school's usual address")

    def test_over_the_cap_after_declines_it_says_so_honestly_next_to_the_over_the_cap_flag(self):
        self.assertEqual(wording.recommended_note(self.options(True), {"LAKE"}), "Cheapest that hasn't declined")

    def test_over_the_cap_without_declines_says_over_the_cap(self):
        self.assertEqual(wording.recommended_note(self.options(True), set()), "Cheapest choice")


class FileProblemTests(unittest.TestCase):
    def test_banner_headings_are_accurate(self):
        self.assertEqual(wording.INBOX_UNREADABLE, "A file in the inbox couldn't be read")
        self.assertIn("is it open in another program?", wording.INBOX_UNMOVABLE)

    def test_the_inbox_heading_names_what_went_wrong(self):
        move = [{"file": "a.csv", "count": 0, "errors": ["a"], "problem": "move"}]
        read = [{"file": "b.csv", "count": 0, "errors": ["b"], "problem": "read"}]
        columns = [{"file": "c.csv", "count": 0, "errors": ["c: missing column(s): zip"]}]
        self.assertEqual(wording.inbox_heading(move), wording.INBOX_UNMOVABLE)
        self.assertEqual(wording.inbox_heading(read + columns), wording.INBOX_UNREADABLE)
        self.assertEqual(wording.inbox_heading(move + read), wording.INBOX_MIXED)


if __name__ == "__main__":
    unittest.main()
