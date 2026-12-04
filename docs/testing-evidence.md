# Freight Desk: testing evidence

This page is written by `tests/test_scenarios.py` every time the test suite runs. Each scenario feeds a sample day of orders through the real program with no window open (the same code as `python run_day.py <day>`), on a simulated clock, and then checks what the program did against what it should have done. Every sample day comes with an answer key that lists, order by order, the problem that was planted in it and the outcome the program should reach.

Simulated operating date for every run: **2026-07-28** (the program never reads the computer's real date).

**Result: 25 of 25 checks passed.**

| Scenario | What was tested | Expected | Actual | Result |
|---|---|---|---|---|
| 1. Normal case: clean_day | The run uses the day's simulated date, never the computer's | 2026-07-28 | 2026-07-28 | PASS |
| 1. Normal case: clean_day | Orders read from the file | 40 orders, no file errors | 40 orders, 0 file errors | PASS |
| 1. Normal case: clean_day | Every clean order is booked | 40 booked | 40 booked | PASS |
| 1. Normal case: clean_day | Nothing is set aside for the coordinator | 0 need you | 0 need you | PASS |
| 1. Normal case: clean_day | No automatic fixes on clean orders (text clean-up only) | 0 fixes | 0 fixes | PASS |
| 1. Normal case: clean_day | No carrier declined, so declines cost nothing | $0 cost of declines | $0 cost of declines | PASS |
| 1. Normal case: clean_day | Answer key | every order as the key says | 40 of 40 as expected | PASS |
| 2. Different meaningful case: summer_rush_day | The run uses the day's simulated date, never the computer's | 2026-07-28 | 2026-07-28 | PASS |
| 2. Different meaningful case: summer_rush_day | Every planted failure handled as the answer key says | 66 of 66 | 66 of 66 | PASS |
| 2. Different meaningful case: summer_rush_day | Clean orders left unchanged | 0 clean orders changed | 0 of 134 changed | PASS |
| 2. Different meaningful case: summer_rush_day | Orders the first carriers declined are rebooked on the carrier that accepts | 5 of 5 on their designated carrier | 5 of 5 | PASS |
| 2. Different meaningful case: summer_rush_day | The order every carrier declines goes to Needs you | NEEDS_YOU NO_CARRIER_UNDER_CAP | NEEDS_YOU NO_CARRIER_UNDER_CAP | PASS |
| 2. Different meaningful case: summer_rush_day | Share of orders needing a person | 15% or less | 10 of 198 (5%) | PASS |
| 2. Different meaningful case: summer_rush_day | Cost of declines: extra paid after a decline, never negative | $17.04 ($13.30 + $3.74; the 3 that rebooked cheaper add $0) | $17.04 | PASS |
| 2. Different meaningful case: summer_rush_day | Identical duplicate copies dropped | 2 dropped | 2 dropped | PASS |
| 3. Problem cases: problem_files | The run uses the day's simulated date, never the computer's | 2026-07-28 | 2026-07-28 | PASS |
| 3. Problem cases: problem_files | Bad files rejected whole, one message each | 3 file errors | 3 file errors | PASS |
| 3. Problem cases: problem_files | orders_missing_column.csv is rejected with a clear message | names the file: missing column | orders_missing_column.csv: missing column(s): weight_lb | PASS |
| 3. Problem cases: problem_files | orders_empty.csv is rejected with a clear message | names the file: empty file | orders_empty.csv: empty file (headers only, no orders) | PASS |
| 3. Problem cases: problem_files | orders_notes.txt is rejected with a clear message | names the file: not a CSV file | orders_notes.txt: not a CSV file | PASS |
| 3. Problem cases: problem_files | The run finishes and the good files are still processed | 7 orders from 2 good files | 7 orders | PASS |
| 3. Problem cases: problem_files | Unreadable weight '12OO' filled in from the pallet count | booked, weight_lb = 1200 | booked, weight_lb = 1200 | PASS |
| 3. Problem cases: problem_files | Unreadable ship date 'soon' set to the next business day | booked, ship_date = 2026-07-29 | booked, ship_date = 2026-07-29 | PASS |
| 3. Problem cases: problem_files | Same PO with different contents is set aside | NEEDS_YOU DUPLICATE_PO | NEEDS_YOU DUPLICATE_PO | PASS |
| 3. Problem cases: problem_files | Answer key | 3 of 3 planted, 0 clean changed | 3 of 3 planted, 0 clean changed | PASS |

## Answer-key score and day summary

### 1. Normal case: clean_day

- Answer key: 0 of 0 planted failures handled as expected · 0 clean orders wrongly changed
- Day summary: 40 orders · 40 shipped with no human touch (100%) · 0 need you · $0 of price error caught · $0 cost of declines · 0 automatic fixes undone

### 2. Different meaningful case: summer_rush_day

- Answer key: 66 of 66 planted failures handled as expected · 0 clean orders wrongly changed
- Day summary: 198 orders · 188 shipped with no human touch (94%) · 10 need you · $40,598 of price error caught · $17 cost of declines · 0 automatic fixes undone · 2 duplicate copies dropped

### 3. Problem cases: problem_files

- Answer key: 3 of 3 planted failures handled as expected · 0 clean orders wrongly changed
- Day summary: 7 orders · 6 shipped with no human touch (85%) · 1 needs you · $0 of price error caught · $0 cost of declines · 0 automatic fixes undone
- Files rejected at intake:
  - orders_empty.csv: empty file (headers only, no orders)
  - orders_missing_column.csv: missing column(s): weight_lb
  - orders_notes.txt: not a CSV file
