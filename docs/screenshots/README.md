# Freight Desk screenshots and the UX review

Every screen of the window, shot from a temporary copy of the app after `summer_rush_day` ran to 5:00 PM
(198 orders, 188 handled on their own, 10 need you). Nothing here touched the real `freight_desk.db` or
`data/inbox`.

- `1280-*.png` and `1920-*.png`: each state at 1280×800 and 1920×1080, in the Dispatch look.
- `look-dispatch.png`, `look-night.png`, `look-bus.png`, `look-clean.png`: the Needs you screen in each of
  the four looks, for Gabriel to pick from. `settings.json` stays on `dispatch` until he answers.
- `night-report.png`, `bus-report.png`: the Report screen in the dark look and in the wide-font look.

The chart inside the window is drawn by the window itself (`gui/chart.py`) in the look's font and colors:
blue for fixed automatically, the Needs you orange for set aside. Bars grow in, and pointing at a row says
who handled it. The chart Save report writes (seaborn) has the same design, always on white, so it prints and
pastes into documents cleanly. The `report` shots were retaken after this redesign.

| File | What it shows |
|---|---|
| `queue-new-destination` | A school shipping somewhere new: the suggested address and both prices as tiles |
| `queue-no-carrier` | Every carrier under the cap declined: six carriers as rows, the honest pick on top |
| `queue-school-closed` | The school is closed past the due date: three carriers as tiles |
| `queue-weight-pallets` | Weight and pallets disagree: no price yet, so Edit a field is the main choice |
| `queue-duplicate` | Duplicate PO: this copy next to the first copy, field by field |
| `queue-deadline` | No carrier can make the due date |
| `edit-dialog-error` | Edit a field, with a refused value explained under the box |
| `over-cap-confirm` | The one question asked before booking over the cap |
| `toast-after-hold` | The quiet confirmation after the coordinator's own action |
| `inbox-banner` | A file in the inbox that isn't a CSV: a plain banner, not a popup |
| `orders-timeline` | All orders: an order's facts, its automatic fix with Undo, and its timeline |
| `orders-after-undo` | The same order after Undo: back in Needs you, the fix marked Undone |
| `orders-search` | Searching by carrier name |
| `report` | Today's numbers and the outcomes chart |
| `queue-empty` | Nothing needs you |

## How the screens were scored

Each screen was scored out of 10 against the impeccable critique checklist, applied to a desktop tkinter
app: visual hierarchy, spacing rhythm, alignment, contrast (WCAG AA for text), copy, empty and error
states, consistency between screens, and cognitive load (one decision at a time, nothing to remember from
another screen). A screen passes at 9.

| Screen | Round 1 | Round 2 | Round 3 | Round 4 | Round 5 | Round 6 | Round 7 (final) |
|---|---|---|---|---|---|---|---|
| Needs you: new destination | 6.5 | 8 | 8.5 | 8.5 | 8.5 | 8.5 | 9 |
| Needs you: many carriers (over the cap) | 6.5 | 8.5 | 9 | 8.5 | 9 | 9 | 9 |
| Needs you: price tiles (school closed) | 6 | 8.5 | 9 | 9 | 8.5 | 9 | 9 |
| Needs you: weight and pallets | 7 | 8 | 8.5 | 9 | 9 | 9 | 9 |
| Needs you: duplicate PO | 5.5 | 8.5 | 9 | 9 | 9 | 9 | 9 |
| Needs you: the card list | 7 | 8 | 8 | 8 | 8.5 | 9 | 9 |
| Edit dialog with a refusal | 7 | 8.5 | 8.5 | 8.5 | 9 | 9 | 9 |
| Over-the-cap question | 7 | 8.5 | 9 | 9 | 9 | 9 | 9 |
| Toast | 6 | 8 | 8 | 8 | 9 | 9 | 9 |
| Inbox problem banner | 5 | 9 | 9 | 9 | 9 | 9 | 9 |
| Empty queue | 8 | 9 | 9 | 9 | 9 | 9 | 9 |
| All orders: timeline and fix | 7 | 8.5 | 8.5 | 8.5 | 8.5 | 9 | 9 |
| All orders: after Undo | 7 | 8.5 | 9 | 9 | 9 | 9 | 9 |
| All orders: search | 7 | 7 | 8.5 | 8.5 | 8 | 9 | 9 |
| Report (Dispatch) | 7.5 | 8.5 | 9 | 9 | 8.5 | 8.5 | 9 |
| Report (Night) | 5 | 8 | 8 | 8 | 9 | 9 | 9 |
| Report (Bus) | 7 | 7.5 | 7.5 | 7.5 | 9 | 9 | 9 |
| Night look | 6 | 8 | 8.5 | 9 | 9 | 9 | 9 |
| Bus look | 7 | 7.5 | 7.5 | 7.5 | 8.5 | 8.5 | 9 |
| Clean look | 8.5 | 9 | 9 | 9 | 9 | 9 | 9 |

Earlier rounds were re-scored after three outside reviews (rounds 5, 6 and 7) found what an earlier, kinder read had let
pass: a suggested address sliced through its letters at 1280 in Bus, a carrier row cut in half, a white rim
on every chart bar in Night, a toast sitting on the Cancel button, a clipped "$40,598" in Bus, and internal
codes still in some timeline lines. The second review caught the carrier search cutting the due date off,
a tinted suggestion box cropped under its last line, a "Recommended" with no reason, the card list cut
through a line, and a save toast repeating the Report screen's own "Saved to" line. The third caught the usual
address shown three or four times on a new destination, a lone "here" ending Bus's headline, Bus's status line
breaking in two at 1280, and the report's last chart label sliced at the scroll edge.

## What changed in each round

**Round 1 (the window as built in task 16b).** Solid structure, but: stock gray scrollbars with arrows;
the top queue card cut off at the scroll edge; evidence showing codes ("customer C053"), capital-letter
addresses and field names like `weight_lb`; every priced choice shown twice (a tile and a button);
"Recommended" colliding with the carrier name in narrow tiles and warnings clipped in the carrier rows;
a raw decoder error in the inbox banner; a toast that macOS clipped into a pill with no border; a white
chart block in Night.

**Round 2.**
- Each price tile carries its own Book button, and the tiles sit in a footer that stays in view, so a
  choice appears once. Long carrier lists stay as rows, with details that wrap instead of clipping.
- The panel's title is the school name, with the PO and size under it, so it no longer wraps mid-name.
- Evidence and fixes read like sentences: school names, normal capitals, "Jul 31", "weight", and no line
  repeats the headline above it. A duplicate PO shows a first-copy vs this-copy table.
- The pick when every carrier under the cap declined says "Cheapest that hasn't declined", next to its
  "Over the price cap" warning. The over-cap question names the carrier, its price and the cap.
- Slim rounded scrollbars everywhere (the order list got one too). The queue draws a hairline where cards
  are scrolled out of view and always shows a little of the next card.
- The toast is drawn inside the window, so it keeps the 10px corner rule and its border.
- Plain sentences for inbox and file problems; the banner heading says whether a file couldn't be read or
  couldn't be moved out of the inbox.
- The chart is drawn in the look's own colors and font. Held pills got their own amber tint. Dialogs are
  one flat panel instead of a card inside a window. The empty queue offers See all orders.

**Round 3.**
- On a tall window the choices now sit right under the facts, and are pinned only when the panel has to
  scroll (round 2 left a big gap at 1920×1080).
- A search or filter that hides the selected order clears the detail, and results start at the top
  (round 2 still showed a stale order beside the search results).
- The recommendation sits beside the tile's name; the ship line no longer repeats an address the evidence
  already gave; weights get thousands separators; the chart legend lines up with its title.

**Round 4 (all four looks).**
- Bus (Verdana) squeezed the Import file button. The top bar now gives its buttons room first, and the
  status line breaks only between its parts.
- On Night, shapes drawn without an explicit outline picked up the system's text color, which drew a white
  ring around the selected sidebar entry and its badge. Every shape now sets its outline.
- Tile details wrap between their parts ("arrives Aug 7"), never inside one.

**Round 5 (after an outside review).**
- The "As ordered" and "Suggested address" tiles name the address each one ships to, so the decision's key
  fact is on the tile itself. Same carrier either way, so those tiles don't repeat it.
- A panel too tall for the window is cut between lines, never through one: the suggestion box shows its
  title and change together or not at all, a carrier row is shown whole or not at all, and a hairline marks
  where more is out of view. One constant sets the gap between the facts and the choices.
- The chart's bars have no white rim (seaborn drew one in its "white" style).
- The toast sits at the right end of the screen's title row, where there is nothing to click, instead of
  over the bottom-right of the panel.
- Timeline, fixes and the edit dialog say "Matched the school: Kestrelwick High School", "Dropped as an
  exact duplicate of PO …", "263 lb → 2,630 lb", "(ready to book)", "Now: 1,050 lb", and no line compares a
  name with itself. The over-cap line has a real sentence even when a price is missing.
- Held pills are amber in every look, clearly apart from Needs you (Bus included).
- KPI numbers shrink to fit their tile in a wide font. A carrier search shows the carrier on each row.
- The weight refusal is shorter ("like 1,800"), so it no longer leaves "lb" alone on a line.

**Round 6 (after a second outside review).**
- A carrier search no longer adds the carrier to every row when every row has the same carrier (the search
  box already says it). When it does add one, it goes after the due date, and the school name is shortened
  first: the due date is never cut.
- The suggestion box is shown whole or not at all (with even padding), so no tinted box is cropped.
- "Recommended" gives its reason, at the bottom of the tile so every tile's price stays on the same line:
  "we never change a real address without you", "the school's usual address", or "best on price and
  reliability".
- The card list ends between two cards, with a hairline marking more below.
- Tile warning "Misses the due date" fits on one line.
- On the Report screen, Save report updates its "Saved to" line without a toast; elsewhere it still toasts.
- New destination: the headline says "school", and the line under it adds what the headline doesn't: where
  it ships and where this school usually receives ("…; usually 2660 Cardinal Dr, Wausau (14 past orders)").
- Near matches read "8710 Laeshore Rd is a near-exact match for 8710 Lakeshore Rd" (no percentages, no
  stray quotes).

**Round 7 (after a third outside review).**
- The suggestion box no longer repeats the usual address (or its past orders) in a bullet. (Its other bullet
  still restated the ordered address; fixed in round 8.)
- Labels built to wrap keep their last two words together. (KPI captions, dialog text and text set later
  were not covered yet; fixed in round 8.)
- The top status line stays on one line at 1280 in every look: when "handled on their own" doesn't fit it
  becomes "on their own", and only then breaks between parts. The content column's side gutter is 24px.
- The Report page ends between chart rows (the chart reports where its rows are), with a hairline below.
- A carrier's recommendation read "Recommended: best value" (changed in round 8).

**Round 8 (final; the screenshots in this folder are from this round).**
- The suggestion box's remaining bullet no longer restates the ordered address: "It's a real address in the
  ZIP table but new for this school, so it may be a new building."
- One helper puts every wrapping text on screen (labels, KPI captions, dialog text, problem messages, the
  report summary): it keeps a house number with its street, short two-word names ("Prairie Line"), and the
  last two words together, using no-break spaces.
- A tile's detail keeps each " · " with the part after it ("· arrives Aug 3").
- A carrier's recommendation reads "Recommended: price and reliability".
Scores stay at 9 for every screen; this round removed the remaining repeats and lone words the third review
found.

## Known small things left

- At 1280×800 the suggestion box of a new destination is one scroll away (the panel is cut cleanly above it,
  and the tiles name both addresses). The card list column can end higher than the decision panel, because
  it ends between cards.
- Every button keeps a 4px focus margin, so button edges sit 4px right of the text above them.
- Screenshots and checks were made on macOS only. The toast's corner colors and fade are sampled from what
  sits under it, which was not checked on Windows or Linux.
- In these captures dialogs have no drop shadow (the capture leaves it out); on screen macOS draws one.
