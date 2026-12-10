# Freight Desk: design

**IS201 capstone, Gabriel + Sophie. Status: Approved and built.** Where the build differs from the plan
below, §15 "As built" says how.
Due Tue Dec 15, 9:30 AM (project). Presentation Thu Dec 17, 9:40 AM.

> Marks used below: **[decided]** means Gabriel or Sophie said it. **[Claude's call]** means a default
> Claude chose, which they can overrule. **[builder]** means it's left to whoever builds it.

---

## 1. Intent: what this is and why

A Python desktop tool for the **transportation coordinator at a school-supply wholesaler** during the
summer back-to-school rush. That's when hundreds of orders a day have to get on a truck before schools
open in August.

**The problem, from Sophie's job at a school-supply wholesaler [decided]:** most orders were fine.
What stopped them was **small information failures** on the purchase order:
- a missing decimal point in the weight,
- a misspelled city or street,
- an address that didn't match the records *exactly*, e.g. "Street" vs "St".

Any one of those stopped the order until the coordinator stepped in by hand to fix it and pick a carrier.
At summer volume, that's where the day goes.

**What the tool does about it [decided]:** it works from the data itself. Every order runs through one
recovery loop:

> **detect the failure → decide whether the data *proves* the fix → fix it and re-price / re-match,
> or set it aside for the coordinator with a clear reason.**

Address and weight failures come first because both change the price. A carrier turning down a load
is a second kind of failure and goes through the same loop. The coordinator only sees what truly needs
a person. Everything else gets fixed, priced, booked and logged on its own.

**Why it matters for the course reading (Bedard et al., "When Using AI Leads to Brain Fry", HBR
Jul–Aug 2026):** the tool must take work *off* the coordinator, not add screens, alerts or information
to manage. See §1.1.

### 1.1 What the article found, and the design rule each finding sets

The authors (BCG, survey of 1,488 U.S. full-time workers) define AI brain fry as mental fatigue from
using or overseeing AI tools beyond a person's cognitive capacity. Freight Desk is rule-based automation,
not an AI model. But it is exactly the kind of tool a person has to *oversee*, so the same findings apply:

| Finding (paraphrased) | Design rule for Freight Desk |
|---|---|
| **Oversight is the most draining kind of AI use.** Heavy oversight meant ~14% more mental effort, ~12% more fatigue, ~19% more information overload | **The coordinator never has to review automatic fixes.** No "approve each fix" step. Fixes are logged and reversible, but nothing pushes them at the user. The tool earns that trust through the two-evidence rule (§7.1) and the answer-key score (§11), not by asking the person to double-check |
| **Using automation to remove routine, repetitive "toil" lowered burnout** (~15%) | The "Street vs St" / missing-decimal fixes are the toil. Removing them is the product |
| **Information overload is strongly linked to brain fry** | No pop-ups, sounds or alerts for anything the tool handled. The only thing asking for attention is the "Needs you" count |
| **Brain fry brought ~33% more decision fatigue and more errors** (minor ~11%, major ~39%) | Each queue item asks for **one decision**, with the options already priced. The coordinator compares; they don't calculate |
| **Tools should demand less intense attention and working memory** | Everything needed to decide is on one panel (evidence, history, prices). Nothing to look up in another window or keep in your head |
| **Productivity dropped once people juggled more than three tools at once** | Freight Desk *replaces* the spreadsheet + address lookup + carrier-rate juggling with one window. It must not become one more thing to watch |
| **Measure impact, not activity** | The report leads with outcomes: % of orders shipped with no human touch, price error caught, cost of declines. It doesn't count clicks or checks run. It also tracks **how many automatic fixes the coordinator undid**. A rising number means the rules are too loose, and that's the tool being honest about its own reliability |

The anti-goal this adds (§3): **the coordinator ends up managing the tool instead of solving the
problem.** One manager in the article described exactly that: working harder to manage the tools than
to solve the problem itself.

## 2. The user and how they work [decided]

- The tool runs **continuously as orders come in**. It isn't a once-a-day batch job.
- The coordinator uses it **like a CRM**:
  1. **"Needs you" queue:** only the orders the tool couldn't resolve. This is the default screen.
  2. **All orders:** look up any order and see everything about it, including a **timeline** of every
     check, fix, price, tender, rejection and decision.
- **Queue order: soonest delivery date first [decided].**
- **Every queue row shows the order's size plainly** (pallets, weight, order value) so a big order
  never surprises the coordinator [decided]. Size does **not** change the sort order.
- **Shipping type: LTL only** (shared-truck, less-than-truckload) [decided]. No full truckloads.

## 3. Goals, non-goals, anti-goals

**Goals**
1. Small mismatches (formatting, abbreviations, misspellings, missing decimals) never stop an order.
2. Every order the tool can settle from the data gets fixed, priced and booked with no human input,
   including rebooking after a carrier declines.
3. Every order it can't settle lands in "Needs you" with: the reason in plain English, the evidence,
   and the options already priced, so the coordinator **decides** instead of **researching**.
4. Every change the tool makes is visible, explained and reversible.
5. Everything is saved and survives closing the program. An end-of-day report and chart are written to disk.

**Non-goals (deliberately left out)**
- Full truckload, parcel (UPS/FedEx), splitting one order across trucks, combining several schools on
  one truck. *(Good "tradeoff we made" material for the memo.)*
- Real address lookup or geocoding services, real carrier APIs/EDI, tracking after pickup, invoicing.
- Logins or multiple users.
- Orders with several different products. **Each order carries one product (SKU)** [Claude's call:
  keeps the weight check honest and explainable].

**Anti-goals (would be a failure even if the code "works")**
- **The tool silently changes something to the wrong value.** A wrong fix that looks confident is worse
  than stopping.
- **The queue is noisier than doing it by hand.** On the messy sample day, no more than ~15% of orders
  should land in "Needs you". If more do, the rules are too timid.
- **A queue item makes the coordinator go research.** Every item must carry its evidence and priced options.
- **The tool can't explain itself.** Every action has a plain-English reason in the timeline.
- **A bad input file crashes the app.**
- **The coordinator becomes the tool's supervisor.** If using it means checking its work, it has added
  oversight instead of removing toil (§1.1).

## 4. Constraints

- **Python only**, using the standard library, **pandas** and **seaborn**. Nothing else without the
  professor's approval. GUI is **tkinter** (standard library). Database is **sqlite3** (standard
  library). Fuzzy text matching is **difflib** (standard library). Tests use **unittest** (standard
  library), so no pytest.
- Must run on the professor's machine, Windows or Mac, unknown. Target **Python 3.10+**. `requirements.txt`
  lists only `pandas` and `seaborn` (seaborn brings matplotlib with it).
  - Gabriel's Mac: Python 3.14.7, tkinter 9.0 works, **pandas is not installed yet** (install is build step 1).
- **Published as a downloadable public GitHub repo** (assignment Option 1): `ChickenPeep/IS201-Capstone`.
  It must include the app, sample data, and a README with a short description plus clear run
  instructions for Windows and Mac. Before submitting, the link must be checked by cloning fresh and
  following the README exactly.
- Both partners must be able to explain every part, so prefer plain, readable code over clever code.
- Scope should be about 3–6+ hours of focused work with a coding agent.
- **No real company branding.** The app never names or imitates Sophie's former employer. The sample
  data is a fictional wholesaler with **made-up carrier names**. The memo may describe Sophie's experience.

## 5. Approaches considered

| | Approach | Trade-off | |
|---|---|---|---|
| **A** | **Desktop window app (tkinter)** with tabs, watching an inbox folder | Feels like a real CRM, 100% Python, nothing extra to install. Plain look unless styled, and screens are hard to auto-test | **Picked** |
| B | Local web page served by Python's `http.server` | Best looking, but half HTML/JavaScript (two languages to explain), more moving parts, +1–2 h | |
| C | Command-line menus | Simplest and most testable, but doesn't feel like a CRM, and "watch orders arrive while working a queue" is awkward in a terminal | |

**Picked A [decided].** Why: the coordinator works a queue all day, which is a window-app job, and it
keeps the whole project in Python. **Plus a headless mode** [Claude's call]: `run_day.py` processes a
whole sample day with no window, prints a summary and writes the report. That way the professor can
grade even if tkinter misbehaves on his machine, and the tests and evidence come from the same engine.

## 6. Data

All sample data is simulated, **generated by a script with a fixed random seed** (so it's the same on
every machine), and **committed to the repo** so the professor doesn't have to generate it. Region:
Wisconsin and neighboring states, shipped from one warehouse in northeast Wisconsin [Claude's call].

### 6.1 Reference files (`data/reference/`)

| File | What it holds | Key columns |
|---|---|---|
| `zip_codes.csv` | ZIP → place, used to check addresses and compute distance | `zip, city, state, lat, lon` |
| `customers.csv` | Schools and districts | `customer_id, school_name, district, first_day_of_school` |
| `ship_to.csv` | Each customer's **known** delivery addresses and receiving facts | `customer_id, street, city, state, zip, has_dock, receiving_hours, closed_from, closed_to` |
| `products.csv` | What's shipped | `sku, description, freight_class, lb_per_pallet` |
| `carriers.csv` | Fictional LTL carriers | `carrier_id, name, states_served, rate_multiplier, min_charge, fuel_pct, liftgate_available, liftgate_fee, limited_access_fee, max_weight_lb, daily_capacity, on_time_pct, insurance_expires, blocked` |
| `order_history.csv` | The last 90 days of shipped orders. This is the **address history** the address fixes and the "New destination" screen cite ("last 14 orders went to …"), and the source of each carrier's **lane experience** (shipments per destination state) [Claude's call] | `po_number, customer_id, ship_date, street, city, state, zip, sku, pallets, weight_lb, carrier_id` |
| `rate_table.csv` | LTL base rate per 100 lb by freight class and distance band | `freight_class, miles_min, miles_max, rate_per_cwt` |
| `settings.json` | Every business rule's number in one place | price cap %, LTL limits, similarity thresholds, scoring weights, coordinator name, etc. |

### 6.2 Orders (incoming purchase orders)

CSV files, one row per order:
`po_number, customer_id, school_name, street, city, state, zip, sku, pallets, weight_lb, order_value_usd, ship_date, due_date, arrival_time`

`arrival_time` is when the order "comes in" during the simulated day.

### 6.3 Scenario + answer key (what makes testing honest)

- `carrier_responses.csv`: `po_number, carrier_id, response (accept|decline)`. Anything not listed
  **accepts**. Rejections come from this file, **never from random chance**, so every run gives
  identical results and tests can compare expected with actual exactly.
- `answer_key.csv`: written by the generator alongside each sample day. For every planted failure it
  records the PO, the failure, and the expected outcome (e.g. `auto_fixed weight_lb 18000→1800`,
  `needs_you NEW_DESTINATION`, `clean`).

### 6.4 Dates and the clock [Claude's call]

The sample orders are August back-to-school orders, but the professor will run the tool in December or
later. So **the tool never uses the computer's real date.** Each sample day has a small `day.json`
(`operating_date`, e.g. `2026-07-28`, plus the day's start and end times). Everything that says "today"
(past ship dates, insurance validity, capacity, the report folder name) uses that date and a
**simulated clock** that starts at the day's start time. The demo feed advances the clock, and
`run_day.py` steps through it the same way. Tests pin the date by loading a day. Without this,
every sample order would look "past due" on the grader's machine and the answer key would break.

### 6.5 Sample days shipped in the repo (`data/sample/`)

1. **`clean_day`**: about 40 orders with formatting noise only ("Street" vs "St", case, punctuation),
   and every carrier accepts. *Normal scenario.*
2. **`summer_rush_day`**: about 200 orders, roughly 20–25% carrying planted failures across every type in §7,
   plus a handful of carrier declines, including one order where every carrier under the cap declines.
   *Different meaningful scenario.*
3. **`problem_files`**: deliberately broken inputs: a missing column, a non-numeric weight, an empty
   file, a non-CSV file, a duplicate PO with different contents. *Problem scenario.*
   - **File-level problems** (missing column, empty, not a CSV, unreadable) reject the whole file with a
     clear message.
   - **Cell-level problems** (a weight like "12OO", an unreadable date) don't reject the file. That value
     is treated as missing, its raw text is kept for the timeline, and the normal rules take over
     (e.g. `WEIGHT_MISSING` → estimated from pallets) [Claude's call: one bad cell shouldn't hold up
     a whole file of good orders].

## 7. The recovery loop

```
order arrives (inbox file or demo feed)
  → read + validate file (bad file → rejected with a clear message, app keeps running)
  → CLEAN UP text (always, silently logged)
  → ORDER CHECKS (address, customer, product, weight, pallets, dates, duplicates)
        ├─ data proves the fix → APPLY FIX, log before→after + evidence ─┐
        │                                                                ├─► re-run ALL order checks (max 3 passes)
        └─ data can't prove it → NEEDS YOU (reason + evidence + options)  │
     no failures ◄──────────────────────────────────────────────────────┘
  → PRICE every carrier on corrected data (cheapest eligible = the "benchmark")
  → SCHEDULE CHECKS, per carrier: delivery day = ship date + that carrier's transit days
        (school closed that day? due date missed?) → carriers that can't work are filtered out
        (an order with no workable carrier at all → NEEDS YOU, see §7.3)
  → MATCH (filters, then score; hardest-to-cover orders first, §7.5)
  → OFFER to best carrier ─► declines → next best, while price ≤ cap
        └─ none left under cap → NEEDS YOU ("no carrier under cap", remaining options priced)
  → BOOKED
```
**Why the checks come in two groups:** whether the school is closed on delivery day, or the due date
can be met, depends on the carrier's transit time. So those checks can only run once carriers are priced [Claude's call].

**Why "re-run all checks" instead of fixing and moving on:** one fix can create another problem. A
corrected weight can push an order over the LTL limit, or change the price enough to break the cap.
After 3 passes with no stable result, the order goes to "Needs you" as "couldn't settle" [Claude's call].

**Order statuses:** `NEW → CHECKING → READY → OFFERED → BOOKED`, or `NEEDS_YOU`, `HELD`, `CANCELLED`.

### 7.1 The confidence rule (the heart of the tool) [Claude's call, built on Gabriel's "fix when confident"]

**A fix is applied only when at least two separate pieces of evidence agree** (e.g. the ZIP table *and*
this customer's address history; or the product list *and* an exact 10× ratio). One signal alone sets
the order aside. Every fix is logged with **before → after → evidence**, and the coordinator can undo it.

### 7.2 Text clean-up (Sophie's "Street vs St" problem)

Before any comparison, addresses are standardized: uppercase, punctuation stripped, whitespace collapsed,
standard postal abbreviations (STREET→ST, AVENUE→AVE, ROAD→RD, DRIVE→DR, BOULEVARD→BLVD, LANE→LN,
COURT→CT, NORTH→N, SOUTH→S, EAST→E, WEST→W, SUITE→STE, …). "123 Main Street." and "123 MAIN ST"
become identical. That's **not** counted as a fix. It's logged once as "cleaned".

### 7.3 Failure catalogue

| Code | Detected when | Fixed automatically when (two pieces of evidence) | Otherwise → Needs you |
|---|---|---|---|
| `ADDR_MISSING_FIELD` | street, city, state or ZIP blank | The rest of the address matches exactly one of this customer's known addresses (similarity ≥ 0.90) → fill it in from that address | "Address incomplete" + closest known addresses |
| `ADDR_CITY_MISSPELLED` | city ≠ the ZIP's city | City similarity to the ZIP's city ≥ 0.85 **and** state matches → use the ZIP's spelling | falls through to ZIP checks |
| `ADDR_ZIP_WRONG` | ZIP not in the table, or doesn't match city/state | A ZIP one digit or one swap away matches the city+state **and** is one of this customer's known ZIPs → fix ZIP | "ZIP doesn't match" + candidates, priced |
| `ADDR_STREET_MISSPELLED` | street not in this customer's known addresses | Similarity to a known street at the same ZIP ≥ 0.90 → use the known street | treated as possible new destination |
| `ADDR_NEW_DESTINATION` | address is internally valid (ZIP, city, state agree) but nothing like this customer's known addresses | **Never fixed.** A real address may be a new building [Claude's call] | "New destination" + priced both ways (as ordered vs. usual address) |
| `CUSTOMER_UNKNOWN` | `customer_id` not found | School name similarity ≥ 0.90 **and** ZIP matches that customer's known address → fix ID | "Unknown customer" |
| `SKU_UNKNOWN` | SKU not in products | SKU similarity ≥ 0.90 (e.g. missing dash) **and** expected weight fits within tolerance → fix SKU | "Unknown product, can't check weight or class" |
| `WEIGHT_MISSING` | blank, zero or negative | Pallets × `lb_per_pallet` from the product list → fill in, labeled **"estimated"** [Claude's call] | (pallets also missing) "No weight or pallets" |
| `WEIGHT_DECIMAL` | weight ÷ expected ≈ **10** or **0.1** (within ±8%) | Ratio + product list → divide/multiply by 10 (**Sophie's missing decimal**) | |
| `WEIGHT_UNITS` | weight ÷ expected ≈ **0.4536** (kg entered as lb) | Ratio + product list → convert | |
| `WEIGHT_PALLET_MISMATCH` | weight outside ±25% of expected, not a clean ratio | Weight ÷ `lb_per_pallet` lands within 0.1 pallet of a whole number N (N no more than 10) → **pallets** were wrong, set to N | "Weight and pallets disagree" + what each implies |
| `PALLETS_MISSING` | blank or zero | Weight ÷ `lb_per_pallet` within 0.1 pallet of a whole number N (N no more than 10) → set to N | |
| `TOO_BIG_FOR_LTL` | after fixes, > 12,000 lb or > 10 pallets, or any pallet > 2,500 lb | Never: it needs a full truck, which is out of scope | "Too big for a shared truck, book a full truck by hand" |
| `SHIP_DATE_MISSING` / past | blank, or before today | Company rule: next business day, logged [Claude's call] | |
| `DUE_DATE_MISSING` | blank | Company rule: 3 business days before that school's `first_day_of_school`, logged [Claude's call] | |
| `DATES_BACKWARDS` | due before ship | Never | "Due date before ship date" |
| `SCHOOL_CLOSED` *(schedule check)* | a carrier's delivery day falls in the address's `closed_from–closed_to` | **Move the ship date later** so delivery lands on the first open day, **if** that's still ≤ due date. Then capacity, insurance and price are re-checked for the new ship date [Claude's call] | "School closed until X, order due Y" |
| `DEADLINE_UNREACHABLE` *(schedule check)* | no eligible carrier's delivery day is ≤ due date | Never | "Can't make the date" + fastest option priced |

`receiving_hours` is shown on the order panel for the coordinator. No rule uses it [Claude's call].
"Address history" evidence comes from `order_history.csv` (§6.1).
| `DUPLICATE_PO` | PO number seen before | Identical contents (ignoring spaces, capitals and the time it arrived) → drop the copy, logged | Different contents → "Duplicate PO number, contents differ" |

Thresholds live in `settings.json` and get tuned against the answer key [builder].

### 7.4 Pricing (LTL only)

- **Distance:** straight-line (haversine) miles from the warehouse ZIP to the destination ZIP, × 1.2 road factor.
- **Base:** `max(min_charge, weight_lb / 100 × rate_per_cwt[class, distance band] × carrier.rate_multiplier)`.
- **+ fuel:** base × `fuel_pct`.
- **+ school fees, always considered** [Claude's call, real LTL practice]: schools count as
  **limited-access** deliveries, so every carrier charges its `limited_access_fee`. If the ship-to has
  **no dock**, add `liftgate_fee`, and only carriers with `liftgate_available` qualify.
- **Transit days:** `1 + ceil(miles / 350)` business days [builder may refine].

**Two money numbers, kept separate** (this fixes the "price cap punishes the wrong thing" problem):
- **Benchmark** = cheapest eligible price **on the corrected data**. The cap compares against this,
  **not** against the original quote, which was built on bad data.
- **Price cap:** never book above **benchmark + 10%** [Claude's call, set in `settings.json`].
- The report shows **"price error caught"** (what the order would have been priced at with the data as
  entered, minus the corrected price, where both can be computed) and **"cost of declines"** separately.
  Cost of declines only counts orders a carrier turned down: for each, the booked price minus the price
  of the first carrier offered, never below $0. A day with no declines shows $0.

### 7.5 Carrier matching

1. **Filter (hard limits):** not `blocked`; insurance valid through ship date; serves the destination
   state; `max_weight_lb` ≥ weight; liftgate if needed; capacity left today; transit fits the due date.
2. **Score** the rest [Claude's call, weights in settings]: price 50%, on-time record 30%, lane
   experience 20%, each scaled 0–1 across the eligible carriers.
3. **Booking happens in rounds, hardest first** [Claude's call]. The engine runs on a **tick** (each
   inbox check in the GUI, or each 15 simulated minutes in the demo feed and `run_day.py`). On each
   tick, every order that became ready since the last tick is booked together, starting with the
   **fewest eligible carriers** (ties: soonest due date, then PO number, so results are identical every
   run). That way easy orders don't use up the only carrier a hard order could have used. Orders
   booked in an earlier round are never re-planned. `run_day.py` and the GUI's demo feed use the same
   tick sequence, so they produce the same results from the same day.
4. **Capacity:** each booking uses one of that carrier's `daily_capacity` slots for the ship date. No overbooking.
5. **Declines:** a declined carrier is excluded for that order, and the next-best carrier gets the offer.
   The chain stops when the next price would break the cap, or no carriers are left.

## 8. What the coordinator can do (assignment: "≥3 meaningful actions that work together")

1. **Bring orders in:** automatic (the inbox folder is checked every few seconds), plus an **Import file**
   button, plus a **Demo feed** that drips a sample day in by `arrival_time`. That makes the
   queue fill and clear live during the presentation.
2. **Work the "Needs you" queue:** each item offers only the actions that fit its reason:
   **accept the suggested fix**, **edit a field**, **choose a carrier** from the priced list (an above-cap
   choice asks "are you sure?"), **hold**, or **cancel**. Every decision is saved with who, when and why,
   and the order goes back through the loop.
3. **Look up any order:** search by PO, school, ZIP or carrier; see its timeline; **undo an automatic
   fix** [Claude's call on how undo works]: the original value comes back, that fix is **blocked** for
   that order so the loop can't silently re-apply it, and the order goes to "Needs you" showing both
   values. If the order was already booked, undo also cancels the booking and gives back the
   carrier's capacity slot (logged). Every undo counts toward the report's "fixes undone" number.
4. **Produce the day's report:** a button, and automatically at the end of `run_day.py`.

## 9. What lasts after the program closes

- **`freight_desk.db`** (sqlite): `orders` (current state), `events` (the timeline, append-only),
  `decisions` (coordinator actions), `bookings`, `capacity_used`.
- **`output/reports/<date>/`**:
  - `summary.txt`: plain-English day summary, leading with impact: orders, % shipped with no human
    touch, how many need you, price error caught, cost of declines, automatic fixes undone by the coordinator.
  - `bookings.csv`, `needs_you.csv`, `fixes.csv` (every fix with before/after/evidence).
  - `outcomes_by_failure.png`: **seaborn** chart: for each failure type, how many were fixed
    automatically vs set aside.
- A copy of one generated report is committed under `docs/sample-output/` so the professor can see the
  output without running anything.
- **Databases and "a day"** [Claude's call]:
  - The GUI keeps its working database at `freight_desk.db`. A **Start new day** button (pick a sample
    day) archives the old file to `output/archive/` and starts fresh, so coordinator decisions are never
    silently lost.
  - `run_day.py` never touches the GUI's database. It writes its own `output/runs/<sample-day>/freight_desk.db`,
    replaced on each run. Re-running a day replaces that run's results and never double-books.
  - `DUPLICATE_PO` checks against every order in the current database. Importing the same file twice
    therefore drops the identical copies, logged, which is the correct behavior.

## 10. Screens (tkinter + ttk)

Fixed **structure** below. The **look** (colors, fonts, spacing) gets chosen from mockups Gabriel reacts
to at the start of the GUI step [decided: Gabriel owns the look].

```
┌ Freight Desk ─────────────── today: 214 orders · 205 handled on their own · 3 need you ┐
│ [Needs you (3)] [All orders] [Report]                        [Import file] [Demo feed ▶] │
├──────────────────────────────────────────────────────────────────────────────────────────┤
│ ! PO 10541  Oak Ridge HS   due 8/5   4 pallets · 2,800 lb · $3,900   School closed to 8/10 │
│ ! PO 10533  Lincoln MS     due 8/6   9 pallets · 6,300 lb · $8,200   No carrier under cap  │
│ ! PO 10482  Appleton Elem. due 8/7   2 pallets · 1,100 lb · $1,450   New destination       │
├──────────────────────────────────────────────────────────────────────────────────────────┤
│ PO 10482 · New destination                                                               │
│ Ships to 880 Commerce Dr, Appleton WI 54914 (real address)                               │
│ This customer's last 14 orders went to 1200 Oak St, Oshkosh WI 54901                      │
│ As ordered: $1,180 (Badger Freight, 2 days)  |  Usual address: $1,240                    │
│ [Book as ordered] [Change to usual address] [Hold] [Cancel]                              │
└──────────────────────────────────────────────────────────────────────────────────────────┘
```
- **All orders:** a searchable table with a status filter. Selecting an order shows its timeline.
- **Report:** today's numbers, the outcomes chart (drawn by the window, `gui/chart.py`), and a **Save report** button.

## 11. Testing

- **Unit tests (unittest):** each clean-up rule, each check, each fix rule (including the "two pieces of
  evidence" guard), pricing math, filters, scoring, hardest-first, capacity, decline chain, cap.
- **The three required scenarios**, run headless against the sample days:
  1. **Normal:** `clean_day`. Expect every order booked, 0 need you, 0 fixes (only "cleaned").
  2. **Different meaningful:** `summer_rush_day`. Expect **every planted failure handled exactly as the
     answer key says**, **zero clean orders changed**, declines rebooked, and the all-decline order in
     "Needs you".
  3. **Problem cases:** `problem_files`. Expect each bad file rejected with a clear message, the app
     still running, and the duplicate-with-different-contents set aside.
- **`tests/test_scenarios.py` writes `docs/testing-evidence.md`:** a table of *what was tested /
  expected / actual / pass*, plus the answer-key score (e.g. "caught 47 of 47 planted failures, 0 clean
  orders wrongly changed"). This is the testing evidence for the submission. GUI screenshots are added by hand.
- **Fresh-clone check before submitting:** clone the public repo into an empty folder and follow the
  README word for word (install, run app, run headless, run tests).

## 12. Repo layout [Claude's call]

```
README.md                 what it does, install, run (Windows + Mac), sample data, tests
requirements.txt          pandas>=2.0, seaborn>=0.13
app.py                    opens the window
run_day.py                headless: process a sample day, print summary, write report
freight_desk/
  startup.py              plain start-up checks (Python version, tkinter, packages)
  settings.py             loads settings.json
  models.py dates.py      the order record and statuses; business-day dates
  reference.py            loads the reference tables
  intake.py               read + validate order files
  cleanup.py              text standardization (§7.2)
  rules/                  detect failures and make confident fixes with evidence (§7.1, §7.3):
                          runner.py (passes), address.py, weight.py, dates_rules.py, duplicates.py
  pricing.py              distance, LTL price, fees, transit (§7.4)
  carriers.py             filters, scoring, hardest-first, offers, declines (§7.5)
  engine.py               the recovery loop, statuses, re-run passes (§7)
  store.py                sqlite: orders, events, decisions, bookings, capacity
  report.py               pandas summary + seaborn chart (§9)
  clock.py day.py         the simulated clock and sample-day feed (§6.4, §6.5)
  answer_check.py         scores a run against the day's answer key
  gui/                    tkinter screens (§10)
data/reference/ data/sample/ data/inbox/
tools/make_sample_data.py fixed-seed generator + answer keys
tests/
docs/design.md  docs/testing-evidence.md  docs/sample-output/
```
`.gitignore`: the live `freight_desk.db`, `output/`, `data/inbox/*`, `__pycache__/`.

## 13. What the build should hand the team for the other deliverables

Not code, but the design makes these easy:
- **Strategic Impact Memo:** report numbers (% handled automatically, price error caught), the
  brain-fry argument (§1.1: an honest point is that this is rule-based automation, not an AI model, yet
  the oversight findings still apply because a person oversees it), the tradeoffs (§3 non-goals), the careful-thought example (the confidence
  rule, or "never overwrite a real address"), and what must change before a company relied on it
  (real address data instead of the simulated table, real carrier rates, tuning thresholds on real orders).
- **Testing evidence:** `docs/testing-evidence.md` + screenshots.
- **AI Use Memo / contribution notes / 5–8 min demo:** the demo feed gives a live "queue fills and
  clears" moment, and the missing-decimal order (18,000 lb → 1,800 lb, price ~$1,900 → ~$310) is the
  headline example.

## 14. Left to the builder

Exact similarity thresholds and tolerances (tune against the answer key), rate-table numbers, fee
amounts, transit formula details, inbox-check interval, widget specifics, sample-data volumes within
the ranges given.

## 15. As built

The build follows this design. These are the places where building it changed or sharpened the plan,
one line each, in plain words:

- **Pallet counts.** A weight "proves" a pallet count only when it lands within 0.1 pallet of a whole
  number, not within 10%, so a big order can't prove almost any count.
- **Two stories, no guess.** When a slipped decimal (or kg typed as lb) and a different pallet count
  both explain a weight, the order is set aside with both readings instead of picking one.
- **Shared-truck limit.** A pallet count above 10 is never taken as proof of anything.
- **Street spelling.** A street is corrected only when the house number matches exactly; a different
  number is treated as a possible new destination, with the known address offered as a suggestion.
- **Suites.** A trailing suite, unit or room number doesn't make an address look new.
- **Settling.** An order whose checks come back clean after the last pass is settled, not "couldn't settle".
- **Duplicate POs.** A second copy of a PO is kept as its own record (PO#2), so both can be seen.
  Copies are compared on what was ordered, not on when they arrived, so a re-sent PO is dropped.
  A copy with different contents can be booked as a separate order; a cancelled order never counts
  as the earlier copy.
- **Price cap.** A carrier priced above the cap is skipped and the next carrier under the cap is still
  offered; the cap is a ceiling, not a stop.
- **Price error caught.** The "as entered" price ignores carrier capacity and weight limits, because it
  is a what-if price.
- **Cost of declines.** Only orders a carrier turned down count: booked price minus the first carrier
  offered, never below $0 (§7.4).
- **Picking a carrier.** The coordinator can choose a carrier only when the reason is about carriers
  (no carrier fits, none under the cap, school closed, can't make the date). A carrier that already said no is marked
  "(declined earlier)" and is never the recommended choice.
- **Edits.** A typed edit is read exactly the way an order file is read, and it clears earlier OKs only
  for the part of the order it changed (address, weight or dates).
- **Undo.** An undone fix is never suggested again on its own; Needs you shows both values. When the
  fix had filled a blank, using the fixed value is the recommended choice, since a blank can't be
  priced. A dropped or cancelled order is closed, so its fixes show no Undo.
- **Closures.** If a booking that moved the ship date for a school closure is cancelled (by Hold or
  Undo), the original ship date comes back.
- **Hold.** A held order shows Release, Edit and Cancel on the All orders screen.
- **Keyboard safety.** A held-down key acts once: a key press within 750 ms of the last one does
  nothing, and after a decision the keyboard goes to the queue list, not the next order's button.
- **Look.** Everything is Python: four built-in looks (`dispatch`, `night`, `bus`, `clean`) chosen in
  `settings.json`, all with readable contrast, and the report chart drawn live inside the window.
- **Chart.** One bar per failure type, split into fixed automatically and set aside.
- **Windows.** Font points are drawn as pixels (13pt = 13px), the same layout as on the Mac, so no
  display scaling can clip a label (text is smaller on high-DPI laptops), and touchpad scrolling moves
  in whole steps.
- **Start-up.** An old Python, a missing tkinter or package, or a broken `settings.json` ends in one
  plain sentence instead of an error dump.
