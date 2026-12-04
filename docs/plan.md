# Freight Desk Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build Freight Desk, a tkinter desktop tool that checks every LTL purchase order for small information failures, fixes the ones the data proves, prices and books carriers (rebooking on declines), and puts only the rest in a "Needs you" queue. It also writes a lasting database, report and seaborn chart.

**Architecture:** A pure-Python engine (`freight_desk/`) holds all the logic and is fully unit-tested. Rules live in `freight_desk/rules/`, one module per area, each with `check()` and `fix()`. The engine runs them in passes, prices with `pricing.py`, books in hardest-first rounds with `carriers.py`, and persists to sqlite through `store.py`. Two thin front ends share it: `app.py` (tkinter GUI) and `run_day.py` (headless, for grading and tests). Sample data comes from a fixed-seed generator with an answer key.

**Tech Stack:** Python 3.10+, standard library (tkinter/ttk, sqlite3, difflib, unittest, json, csv, dataclasses), pandas, seaborn (+matplotlib, which comes with it).

**Spec:** `docs/design.md`. Read it before any task. Section numbers below (§) refer to it.

## Global Constraints

- Only the standard library, `pandas` and `seaborn` (matplotlib comes with seaborn). No other third-party imports, anywhere, including tests. Tests use `unittest`, not pytest.
- Python **3.10+**: use `from __future__ import annotations` in every module. No 3.11+ only syntax or stdlib (`tomllib`, `ExceptionGroup`, `typing.Self`).
- Run everything from the repo root with the venv: `.venv/bin/python` (Mac). README also gives the Windows form.
- The tool **never** reads the computer's real date. "Today" is always `ctx.today` / `SimClock` (§6.4).
- **Every automatic fix carries ≥ 2 evidence strings** (§7.1). `Fix.__post_init__` enforces it.
- All thresholds and money numbers come from `Settings` (`data/reference/settings.json`). None hard-coded in rules.
- **No real company names or branding.** Carriers and schools are fictional (§4).
- matplotlib must use the `Agg` backend in `report.py` (`matplotlib.use("Agg")` before importing pyplot), so headless runs never open a window.
- Branch: all work on `build/freight-desk`, merged to `main` by PR at the end (Task 17).
- Commit messages end with: `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Plain, readable code. Both students must be able to explain every function. A docstring on every public function says what it does in one sentence.

## Review Focus

The inputs most likely to bite a real user that the spec implies but doesn't spell out. Each has a test in the owning task:

1. **ZIP+4 and Excel-dropped leading zeros** ("54901-1234", "4901" for a 0-leading ZIP). Should normalize to 5 digits, not be flagged "unknown ZIP". → Task 3 `test_zip_normalizes_plus4_and_leading_zero`.
2. **Whitespace and case in PO numbers and SKUs** (" 10482 ", "pap-100"). The same PO must still be caught as a duplicate, and the SKU found. → Task 3 `test_po_and_sku_trimmed_and_uppercased`, Task 6 `test_duplicate_detected_despite_whitespace`.
3. **Mixed date formats** ("7/28/2026", "2026-07-28"). Both should parse. Unparseable → missing, raw kept. → Task 3 `test_dates_parse_both_formats_and_bad_becomes_none`.
4. **Weights with commas or units** ("1,800", "1800 lb"). Should parse to 1800. → Task 3 `test_weight_parses_commas_and_units`.
5. **Coordinator edits a field to another bad value.** The order must go back through the checks and land in "Needs you" with the *new* reason, never book bad data. → Task 11 `test_edit_to_bad_value_returns_to_queue_with_new_reason`.

---

## File map

```
requirements.txt                       pandas, seaborn
app.py                                 starts the GUI
run_day.py                             headless run of one sample day
freight_desk/__init__.py
freight_desk/settings.py               Settings + load_settings
freight_desk/models.py                 dataclasses: Order, Failure, Fix, Quote, reference rows
freight_desk/dates.py                  business days + date parsing
freight_desk/reference.py              Reference + load_reference (pandas)
freight_desk/intake.py                 read + validate order CSVs
freight_desk/cleanup.py                text standardization + similarity
freight_desk/rules/__init__.py         Context, ORDER_RULES, apply_fix
freight_desk/rules/runner.py           run_order_checks (passes)
freight_desk/rules/address.py          customer + address rules
freight_desk/rules/weight.py           SKU, weight, pallets, too-big rules
freight_desk/rules/dates_rules.py      ship/due/backwards rules
freight_desk/rules/duplicates.py       duplicate PO rule
freight_desk/pricing.py                distance, LTL price, fees, transit, schedule
freight_desk/carriers.py               filters, scoring, capacity, hardest-first rounds, declines
freight_desk/store.py                  sqlite persistence
freight_desk/engine.py                 the recovery loop + coordinator actions
freight_desk/clock.py                  SimClock
freight_desk/day.py                    Day, load_day, DayFeed, FileResponses
freight_desk/report.py                 pandas summary + seaborn chart
freight_desk/answer_check.py           compare a run to the answer key
freight_desk/gui/{__init__,theme,widgets,main_window,queue_tab,orders_tab,report_tab}.py   (theme = Task 15, widgets = 16a)
tools/make_sample_data.py              fixed-seed generator (reference + 3 days + keys)
data/reference/*.csv, settings.json    generated reference data
data/sample/{clean_day,summer_rush_day,problem_files}/
data/inbox/.gitkeep
tests/fixtures/reference/*.csv         tiny hand-written reference set for unit tests
tests/test_*.py
docs/testing-evidence.md               written by the scenario tests
docs/sample-output/                    one committed report
README.md
```

---

### Task 1: Skeleton, settings, models, dates

**Files:**
- Create: `requirements.txt`, `freight_desk/__init__.py`, `freight_desk/settings.py`, `freight_desk/models.py`, `freight_desk/dates.py`, `data/reference/settings.json`, `data/inbox/.gitkeep`
- Test: `tests/__init__.py`, `tests/test_foundation.py`

**Interfaces:**
- Produces:
  - `Settings` dataclass with these fields and defaults (also written to `settings.json`):
    `warehouse_zip="54956", price_cap_pct=10.0, ltl_max_lb=12000, ltl_max_pallets=10, max_lb_per_pallet=2500, city_similarity=0.85, street_similarity=0.90, name_similarity=0.90, sku_similarity=0.90, ratio_tolerance=0.08, weight_band=0.25, pallet_round_tolerance=0.10, max_passes=3, score_weight_price=0.5, score_weight_on_time=0.3, score_weight_lane=0.2, road_factor=1.2, transit_miles_per_day=350, due_days_before_school=3, tick_minutes=15, inbox_poll_seconds=3, coordinator_name="Coordinator", default_day="summer_rush_day"`
  - `load_settings(path: Path) -> Settings`: missing keys keep defaults; unknown keys raise `ValueError`.
  - `models.py`:
    - Status constants `NEW, READY, BOOKED, NEEDS_YOU, HELD, CANCELLED, DROPPED` (strings equal to their names).
    - `ZipInfo(zip, city, state, lat: float, lon: float)`
    - `Customer(customer_id, school_name, district, first_day_of_school: date)`
    - `ShipTo(customer_id, street, city, state, zip, has_dock: bool, receiving_hours: str, closed_from: date|None, closed_to: date|None)`
    - `Product(sku, description, freight_class: int, lb_per_pallet: float)`
    - `Carrier(carrier_id, name, states_served: frozenset[str], rate_multiplier: float, min_charge: float, fuel_pct: float, liftgate_available: bool, liftgate_fee: float, limited_access_fee: float, max_weight_lb: float, daily_capacity: int, on_time_pct: float, insurance_expires: date, blocked: bool)`
    - `Failure(code: str, field: str|None, message: str)` (frozen)
    - `Fix(code: str, field: str, before: object, after: object, evidence: list[str])`. `__post_init__` raises `ValueError` if `len(evidence) < 2`.
    - `Quote(carrier_id: str, price: float, breakdown: dict[str, float], transit_days: int, ship_date: date, delivery_date: date, workable: bool = True, problem: str|None = None)`
    - `Order` dataclass, fields: `po_number, customer_id, school_name, street, city, state, zip, sku: str; pallets: int|None; weight_lb: float|None; order_value_usd: float|None; ship_date: date|None; due_date: date|None; arrival_time: str` (HH:MM) `; entered: dict[str, str]` (raw text as read) `; status: str = NEW; reason_code: str|None = None; reason_text: str = ""; evidence: list[str]; suggestion: dict|None = None` (a Fix as dict, for "accept suggested fix") `; options: list[dict]` (priced choices: `{"label", "carrier_id", "price", "delivery_date", "address"}`) `; confirmed: set[str]` (codes the coordinator OK'd) `; blocked_fixes: set[str]` (codes undone) `; carrier_id: str|None = None; price: float|None = None; benchmark: float|None = None; entered_price: float|None = None; delivery_date: date|None = None`. Methods `to_dict() -> dict` and `Order.from_dict(d) -> Order`, JSON-safe (dates as ISO strings, sets as sorted lists).
  - `dates.py`: `parse_date(raw: str|None) -> date|None` (accepts `YYYY-MM-DD` and `M/D/YYYY`, otherwise None), `next_business_day(d) -> date`, `add_business_days(d, n) -> date`, `subtract_business_days(d, n) -> date` (Mon–Fri, no holidays).

- [ ] **Step 1: Branch + requirements.** `git checkout -b build/freight-desk`. Write `requirements.txt` with exactly `pandas` and `seaborn` on two lines.
- [ ] **Step 2: Write failing tests** in `tests/test_foundation.py`:
  - `test_settings_defaults_and_override`: write `{"price_cap_pct": 15}` to a temp file → `load_settings(p).price_cap_pct == 15` and `.ltl_max_lb == 12000`.
  - `test_settings_unknown_key_rejected`: `{"bogus": 1}` → `ValueError`.
  - `test_fix_requires_two_evidence`: `Fix("X","weight_lb",1,2,["only one"])` raises `ValueError`. With two strings, OK.
  - `test_order_round_trip`: an Order with dates, sets and a suggestion → `Order.from_dict(json.loads(json.dumps(o.to_dict()))) == o`.
  - `test_business_days`: `add_business_days(date(2026,7,29), 2) == date(2026,7,31)`; `add_business_days(date(2026,7,31), 1) == date(2026,8,3)`; `subtract_business_days(date(2026,9,1), 3) == date(2026,8,27)`; `next_business_day(date(2026,7,28)) == date(2026,7,29)`; `next_business_day(date(2026,8,1)) == date(2026,8,3)`.
  - `test_parse_date`: `"2026-07-28"` and `"7/28/2026"` → `date(2026,7,28)`; `"tomorrow"`, `""`, `None` → `None`.
- [ ] **Step 3: Run, expect FAIL** (import errors). `.venv/bin/python -m unittest tests.test_foundation -v`
- [ ] **Step 4: Implement** the files above. Also write `data/reference/settings.json` with every default.
- [ ] **Step 5: Run, expect PASS.**
- [ ] **Step 6: Commit** `feat: settings, models and business-day helpers`.

---

### Task 2: Reference data loader + test fixtures

**Files:**
- Create: `freight_desk/reference.py`, `tests/fixtures/reference/{zip_codes,customers,ship_to,products,carriers,rate_table,order_history}.csv`
- Test: `tests/test_reference.py`

**Interfaces:**
- Consumes: models (Task 1).
- Produces:
  - `Reference` with: `zips: dict[str, ZipInfo]`, `customers: dict[str, Customer]`, `ship_to: dict[str, list[ShipTo]]` (by customer), `products: dict[str, Product]`, `carriers: list[Carrier]` (sorted by id), `rates: list[tuple[int, float, float, float]]` (`class, miles_min, miles_max, rate_per_cwt`), `address_counts: dict[str, Counter]` (customer → Counter of `(normalized_street, zip)` from history), `lane_counts: dict[tuple[str, str], int]` (`(carrier_id, state)` → shipments).
  - Methods: `known_addresses(customer_id) -> list[ShipTo]`; `find_ship_to(customer_id, street, zip) -> ShipTo|None` (exact match on `cleanup.normalize_street` + zip; Task 3 supplies `normalize_street`, so define a minimal local uppercase-strip version here and switch to the cleanup import in Task 3); `most_used_address(customer_id) -> ShipTo|None` (highest history count, ties → first known).
  - `load_reference(folder: Path) -> Reference`: reads with **pandas** (`dtype=str` for zip/ids so leading zeros survive). `states_served` is `;`-separated. Booleans are `Y`/`N`.
- Fixture contents (exact, used by later tests):
  - `zip_codes.csv`: `54956 NEENAH WI 44.1858 -88.4626` (warehouse) · `54901 OSHKOSH WI 44.0247 -88.5426` · `54911 APPLETON WI 44.2769 -88.3909` · `54914 APPLETON WI 44.2697 -88.4762` · `53703 MADISON WI 43.0747 -89.3841` · `55401 MINNEAPOLIS MN 44.9833 -93.2683` · `00001 TESTVILLE WI 44.0 -88.0` · `00002 TESTBURG WI 45.0 -88.0`
  - `customers.csv`: `C001 Oak Ridge Elementary, Oshkosh Area SD, 2026-09-01` · `C002 Lincoln Middle School, Appleton Area SD, 2026-09-01` · `C003 Madison East High School, Madison Metro SD, 2026-08-31`
  - `ship_to.csv`: `C001 1200 OAK ST, OSHKOSH WI 54901, dock Y, 7:00-15:00, closed 2026-07-27..2026-07-31` · `C002 880 COMMERCE DR, APPLETON WI 54914, dock N, 8:00-14:00, no closure` · `C003 2222 E WASHINGTON AVE, MADISON WI 53703, dock Y, 7:00-16:00, no closure`
  - `products.csv`: `PAP-100 Construction paper assortment, class 60, 600 lb/pallet` · `ART-220 Art supply kits, 85, 450` · `FUR-310 Student desks, 100, 350` · `SCI-400 Science lab kits, 70, 500`
  - `carriers.csv` (id, name, states, mult, min, fuel, liftgate?, liftgate fee, limited-access fee, max lb, daily cap, on-time, insurance expires, blocked):
    `BADG Badger Freight WI;MN;IL;MI;IA 1.00 150 0.20 Y 95 75 20000 5 0.94 2027-06-30 N` ·
    `FOXV Fox Valley LTL WI;MI 1.05 140 0.18 Y 90 70 15000 3 0.97 2027-01-31 N` ·
    `NWDX Northwoods Express WI;MN 0.95 160 0.22 N 0 80 12000 4 0.88 2027-03-31 N` ·
    `LAKE Lakeshore Carriers WI;IL 0.90 150 0.20 Y 85 75 20000 2 0.91 2026-07-15 N` (insurance expired) ·
    `DRFT Driftless Logistics WI;IA;MN 0.85 130 0.20 Y 100 75 20000 5 0.90 2027-12-31 Y` (blocked)
  - `rate_table.csv` (bands `0–150, 150–300, 300–600, 600–9999` miles): class 60 `12, 15, 19, 24` · 70 `14, 17, 22, 27` · 85 `17, 21, 26, 32` · 100 `20, 25, 31, 38`
  - `order_history.csv`: C001 ×14 to `1200 OAK ST 54901` (carriers BADG×8, FOXV×6) · C002 ×6 to `880 COMMERCE DR 54914` (BADG×6) · C003 ×3 to `2222 E WASHINGTON AVE 53703` (NWDX×3). Dates in June–July 2026.

- [ ] **Step 1: Write the fixture CSVs** above.
- [ ] **Step 2: Write failing tests** (`tests/test_reference.py`, `FIX = Path("tests/fixtures/reference")`):
  - `test_loads_all_tables`: 8 zips, 3 customers, 5 carriers, 4 products; `ref.zips["00001"].city == "TESTVILLE"` (leading zeros kept).
  - `test_carrier_parsing`: `BADG.states_served == frozenset({"WI","MN","IL","MI","IA"})`; `DRFT.blocked is True`; `LAKE.insurance_expires == date(2026,7,15)`.
  - `test_history_counts`: `ref.address_counts["C001"].most_common(1)[0][1] == 14`; `ref.lane_counts[("BADG","WI")] == 14`.
  - `test_find_and_most_used`: `find_ship_to("C001", "1200 OAK ST", "54901")` is not None; `most_used_address("C001").zip == "54901"`; `known_addresses("NOPE") == []`.
- [ ] **Step 3: Run, expect FAIL.** `.venv/bin/python -m unittest tests.test_reference -v`
- [ ] **Step 4: Implement** `reference.py`.
- [ ] **Step 5: Run, expect PASS.**
- [ ] **Step 6: Commit** `feat: reference data loader and test fixtures`.

---

### Task 3: Intake + text clean-up

**Files:**
- Create: `freight_desk/intake.py`, `freight_desk/cleanup.py`
- Modify: `freight_desk/reference.py` (use `cleanup.normalize_street`)
- Test: `tests/test_intake_cleanup.py`, fixture CSVs under `tests/fixtures/orders/`

**Interfaces:**
- Consumes: `Order`, `parse_date`.
- Produces:
  - `cleanup.normalize_text(s: str|None) -> str`: uppercase, punctuation → space (keep `-` inside tokens like `PAP-100`), collapse whitespace, strip.
  - `cleanup.normalize_street(s) -> str`: `normalize_text`, then whole-word abbreviations: `STREET→ST, AVENUE→AVE, ROAD→RD, DRIVE→DR, BOULEVARD→BLVD, LANE→LN, COURT→CT, PLACE→PL, PARKWAY→PKWY, HIGHWAY→HWY, NORTH→N, SOUTH→S, EAST→E, WEST→W, SUITE→STE`.
  - `cleanup.normalize_zip(s) -> str`: digits before any `-`. A 4-digit result gets a leading zero added. Anything else is returned stripped as-is (later rules flag it).
  - `cleanup.similarity(a, b) -> float`: `difflib.SequenceMatcher(None, normalize_text(a), normalize_text(b)).ratio()`.
  - `cleanup.clean_order(order) -> list[str]`: normalizes street/city/state/zip/sku/po in place. Returns human-readable notes of what changed (e.g. `"street: '1200 Oak Street.' → '1200 OAK ST'"`), or `[]`.
  - `intake.REQUIRED_COLUMNS = ["po_number","customer_id","school_name","street","city","state","zip","sku","pallets","weight_lb","order_value_usd","ship_date","due_date","arrival_time"]`
  - `intake.IntakeResult(orders: list[Order], errors: list[str])`
  - `intake.read_order_file(path: Path) -> IntakeResult`. **File-level** problems (not `.csv`, empty or headers only, missing required columns, unreadable) → `orders=[]`, one clear error naming the file and problem (e.g. `"orders_bad.csv: missing column(s): weight_lb"`). **Cell-level** problems → that field is `None`, and the raw text stays in `order.entered[field]`. Weight parsing strips commas and a trailing `lb`/`lbs`. Pallets parses to int. PO number and SKU are stripped and uppercased.
- [ ] **Step 1: Write failing tests:**
  - `test_street_vs_st_identical`: `normalize_street("123 Main Street.") == normalize_street("123 MAIN ST") == "123 MAIN ST"`.
  - `test_directional_and_suite`: `normalize_street("2222 East Washington Avenue, Suite 4") == "2222 E WASHINGTON AVE STE 4"`.
  - `test_zip_normalizes_plus4_and_leading_zero` *(Review Focus 1)*: `"54901-1234" → "54901"`, `"4901" → "04901"`.
  - `test_similarity`: `similarity("Oshksoh","Oshkosh") >= 0.85`; `similarity("Appleton","Oshkosh") < 0.6`.
  - `test_reads_good_file`: a 2-row fixture → 2 Orders, `errors == []`, `entered["weight_lb"]` holds the raw text.
  - `test_missing_column_rejected`, `test_empty_file_rejected`, `test_non_csv_rejected`: `orders == []`, and the error mentions the problem.
  - `test_non_numeric_weight_becomes_none`: weight `"12OO"` → `weight_lb is None`, `entered["weight_lb"] == "12OO"`.
  - `test_weight_parses_commas_and_units` *(RF 4)*: `"1,800"` and `"1800 lb"` → `1800.0`.
  - `test_dates_parse_both_formats_and_bad_becomes_none` *(RF 3)*.
  - `test_po_and_sku_trimmed_and_uppercased` *(RF 2)*: `" 10482 "` → `"10482"`, `"pap-100"` → `"PAP-100"`.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement** `cleanup.py`, `intake.py` (pandas `read_csv(dtype=str, keep_default_na=False)`). Switch `reference.py` to `normalize_street`.
- [ ] **Step 4: Run** `tests.test_intake_cleanup` and `tests.test_reference`. Expect PASS.
- [ ] **Step 5: Commit** `feat: order intake and address clean-up`.

---

### Task 4: Rule framework, pass runner, address + customer rules

**Files:**
- Create: `freight_desk/rules/__init__.py`, `freight_desk/rules/runner.py`, `freight_desk/rules/address.py`
- Test: `tests/test_rules_address.py`, plus a helper `tests/helpers.py` with `make_order(**overrides) -> Order` (default: a clean C001 order: `1200 OAK ST, OSHKOSH, WI, 54901, PAP-100, 3 pallets, 1800 lb, $2400, ship 2026-07-29, due 2026-08-20, 08:00`) and `make_ctx(today=date(2026,7,28)) -> Context` (fixture reference, default settings, `existing=lambda po: None`).

**Interfaces:**
- Consumes: Reference, Settings, cleanup, models.
- Produces:
  - `rules.Context(ref: Reference, settings: Settings, today: date, existing: Callable[[str], Order|None])`
  - A rule module exposes `check(order, ctx) -> list[Failure]` and `fix(order, failure, ctx) -> Fix|None`, and may expose `suggest(order, failure, ctx) -> Fix|None` (a proposal lacking the evidence to auto-apply, shown in "Needs you").
  - `rules.ORDER_RULES`: list of modules in precedence order. This task registers `[address]`. Tasks 5 and 6 append `weight`, `dates_rules`, `duplicates` in that order.
  - `rules.apply_fix(order, fix) -> None`: `setattr(order, fix.field, fix.after)`.
  - `runner.CheckOutcome(fixes: list[Fix], unresolved: list[Failure], suggestion: Fix|None)`
  - `runner.run_order_checks(order, ctx) -> CheckOutcome`. Algorithm:
    ```
    for pass in 1..settings.max_passes:
        failures = all rules' check(), skipping codes in order.confirmed
        if none: return outcome (no unresolved)
        applied_any = False
        for f in failures (precedence order):
            fx = None if f.code in order.blocked_fixes else rule.fix(order, f, ctx)
            if fx: apply_fix; record; applied_any = True
            else: unresolved.append(f); suggestion = suggestion or rule.suggest(...)
        if unresolved: return outcome
        if not applied_any: return outcome
    return outcome with unresolved=[Failure("COULD_NOT_SETTLE", None, "Still changing after 3 passes")]
    ```
  - Address codes, behaviour per §7.3. Check order inside `address.check`: `CUSTOMER_UNKNOWN`, `ADDR_MISSING_FIELD`, `ADDR_CITY_MISSPELLED`, `ADDR_ZIP_WRONG`, `ADDR_STREET_MISSPELLED`, `ADDR_NEW_DESTINATION`. Return at most one address failure per pass (the first that applies), since each later check assumes the earlier fields are sound.
    - `ADDR_ZIP_WRONG` candidates = ZIPs one digit-change or one adjacent swap away from the entered ZIP that are in `ref.zips`, whose city has `similarity ≥ city_similarity` to the order city, whose state equals the order state. **Fix only if exactly one candidate is also one of the customer's known ZIPs.** Otherwise `suggest` returns the best candidate.
    - `ADDR_NEW_DESTINATION`: never fixed. `suggest` returns a Fix-shaped proposal to the customer's `most_used_address` (all four fields: use `field="address"` and `after` as a dict `{street, city, state, zip}`; `apply_fix` handles `field == "address"` by setting all four).
    - Evidence strings name both sources, e.g. `["ZIP table: 54901 is OSHKOSH, WI", "customer C001's known address uses 54901 (14 past orders)"]`.
- [ ] **Step 1: Write failing tests** (all start from `make_order()`):
  - `test_clean_order_has_no_failures`: `run_order_checks` → no fixes, no unresolved.
  - `test_street_word_vs_abbreviation_is_not_a_failure`: street `"1200 Oak Street."` → no failures after `clean_order`.
  - `test_city_misspelled_fixed`: city `"OSHKSOH"` → one Fix `ADDR_CITY_MISSPELLED`, `after == "OSHKOSH"`, 2 evidence.
  - `test_zip_swap_fixed`: zip `"54910"` → Fix `ADDR_ZIP_WRONG` → `"54901"`.
  - `test_zip_without_customer_history_not_fixed`: C002 order (Lincoln MS, `880 COMMERCE DR`, APPLETON) with zip `"54931"` → unresolved `ADDR_ZIP_WRONG`, `suggestion.after == "54911"`, no fix *(one signal only)*.
  - `test_street_misspelled_fixed`: `"1200 OKA ST"` → Fix `ADDR_STREET_MISSPELLED` → `"1200 OAK ST"`.
  - `test_missing_zip_filled`: zip `""` → Fix `ADDR_MISSING_FIELD` → zip `"54901"`.
  - `test_new_destination_never_fixed`: `500 MAIN ST, APPLETON, WI, 54911` → unresolved `ADDR_NEW_DESTINATION`, suggestion is the usual address (zip `54901`), and the order's street is unchanged.
  - `test_confirmed_new_destination_passes`: same order with `confirmed={"ADDR_NEW_DESTINATION"}` → no unresolved.
  - `test_customer_unknown_fixed_by_name_and_zip`: `customer_id="C0O1"` (letter O), `school_name="Oak Ridge Elementary School"`, zip 54901. First assert `similarity("Oak Ridge Elementary School", "Oak Ridge Elementary") >= 0.90` holds. → Fix `CUSTOMER_UNKNOWN` to `"C001"`.
  - `test_blocked_fix_not_reapplied`: city `"OSHKSOH"`, `blocked_fixes={"ADDR_CITY_MISSPELLED"}` → unresolved, no fix.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement** `rules/__init__.py`, `runner.py`, `address.py`.
- [ ] **Step 4: Run, expect PASS.**
- [ ] **Step 5: Commit** `feat: rule runner and address rules`.

---

### Task 5: Product, weight and pallet rules

**Files:**
- Create: `freight_desk/rules/weight.py` (register after `address` in `ORDER_RULES`)
- Test: `tests/test_rules_weight.py`

**Interfaces:**
- Consumes: Task 4 framework.
- Produces codes (§7.3): `SKU_UNKNOWN`, `WEIGHT_MISSING`, `WEIGHT_DECIMAL`, `WEIGHT_UNITS`, `WEIGHT_PALLET_MISMATCH`, `PALLETS_MISSING`, `TOO_BIG_FOR_LTL`. Rules:
  - `expected = pallets × product.lb_per_pallet`. `ratio = weight / expected`.
  - Decimal: `|ratio − 10| ≤ 10 × ratio_tolerance` → `weight / 10`. `|ratio − 0.1| ≤ 0.1 × ratio_tolerance` → `weight × 10`.
  - Units: `|ratio − 0.4536| ≤ 0.4536 × ratio_tolerance` → `round(weight × 2.20462, 1)`.
  - In band: `|ratio − 1| ≤ weight_band` → no failure.
  - Mismatch: `n = weight / lb_per_pallet`. If `round(n) ≥ 1` and `|n − round(n)| ≤ pallet_round_tolerance` (within 0.1 of a whole pallet; Ruling 11), fix **pallets** to `round(n)`. Otherwise unresolved.
  - `WEIGHT_MISSING` (None/≤0) → `pallets × lb_per_pallet`, evidence includes `"estimated"`. `PALLETS_MISSING` → `round(weight / lb_per_pallet)` if within tolerance.
  - `TOO_BIG_FOR_LTL` is checked **only when no other weight/pallet/SKU failure exists that pass**: `weight > ltl_max_lb` or `pallets > ltl_max_pallets` or `weight / pallets > max_lb_per_pallet`. Never fixed.
  - `SKU_UNKNOWN` fix: exactly one product with `similarity ≥ sku_similarity` **and** the order weight within `weight_band` of that product's expected weight.
- [ ] **Step 1: Write failing tests:**
  - `test_missing_decimal_fixed`: weight 18000 → Fix `WEIGHT_DECIMAL`, after 1800.0.
  - `test_missing_decimal_low_side`: weight 180 → after 1800.0.
  - `test_kg_entered_as_lb`: 816.5 → `WEIGHT_UNITS`, `abs(after − 1800) < 1`.
  - `test_within_band_untouched`: 1950 → no failure.
  - `test_wrong_pallet_count_fixed`: 3000 lb, 3 pallets → `WEIGHT_PALLET_MISMATCH` fixes `pallets` to 5.
  - `test_unresolvable_mismatch`: 2500 lb, 3 pallets → unresolved `WEIGHT_PALLET_MISMATCH`.
  - `test_weight_missing_estimated`: None → 1800.0, and some evidence string contains `"estimated"`.
  - `test_pallets_missing_derived`: pallets None, 1800 lb → 3.
  - `test_too_big_set_aside`: 25 pallets, 15000 lb → unresolved `TOO_BIG_FOR_LTL`.
  - `test_decimal_fix_then_not_too_big`: 18000 lb, 3 pallets → fixed, and `TOO_BIG_FOR_LTL` never raised (pass logic).
  - `test_sku_typo_fixed`: `"PAP100"` → `"PAP-100"`.
- [ ] **Step 2: Run, expect FAIL.** **Step 3: Implement.** **Step 4: Run** `tests.test_rules_weight` and `tests.test_rules_address`. Expect PASS.
- [ ] **Step 5: Commit** `feat: weight, pallet and product rules`.

---

### Task 6: Date and duplicate rules

**Files:**
- Create: `freight_desk/rules/dates_rules.py`, `freight_desk/rules/duplicates.py` (register in that order)
- Test: `tests/test_rules_dates_dupes.py`

**Interfaces:**
- Produces codes: `SHIP_DATE_MISSING`, `SHIP_DATE_PAST` (both → `next_business_day(ctx.today)`), `DUE_DATE_MISSING` (→ `subtract_business_days(customer.first_day_of_school, due_days_before_school)`; if that's before ship date → unresolved), `DATES_BACKWARDS` (never fixed), `DUPLICATE_PO`:
  - `ctx.existing(po)` returns a stored order. Compare its `entered` dict to this order's `entered`, ignoring whitespace and case. Identical → Fix `field="status", after=DROPPED`. Different → unresolved.
- [ ] **Step 1: Write failing tests** (`today = 2026-07-28`):
  - `test_ship_missing_next_business_day` → 2026-07-29.
  - `test_ship_in_past_moved` (2026-07-20 → 2026-07-29).
  - `test_due_missing_from_school_start` → C001 → 2026-08-27.
  - `test_dates_backwards_set_aside` (ship 07-29, due 07-27).
  - `test_identical_duplicate_dropped`: existing returns an equal order → Fix sets status DROPPED.
  - `test_duplicate_detected_despite_whitespace` *(RF 2)*: entered PO `" 10482"` vs `"10482"`, otherwise equal → dropped.
  - `test_different_duplicate_set_aside`: same PO, different weight → unresolved `DUPLICATE_PO`.
- [ ] **Step 2–4:** fail → implement → run all `tests.test_rules_*`. Expect PASS.
- [ ] **Step 5: Commit** `feat: date and duplicate rules`.

---

### Task 7: Pricing and schedule

**Files:**
- Create: `freight_desk/pricing.py`
- Test: `tests/test_pricing.py`

**Interfaces:**
- Produces:
  - `distance_miles(from_zip, to_zip, ref, road_factor) -> float`: haversine (earth radius 3958.8 mi) × road_factor.
  - `rate_per_cwt(freight_class, miles, ref) -> float`: band where `miles_min ≤ miles < miles_max`.
  - `needs_liftgate(order, ref) -> bool`: `find_ship_to` is None or `has_dock` is False.
  - `quote(order, carrier, ctx, weight_lb: float|None = None) -> Quote`: `weight_lb` overrides the order's weight (used for "price as entered"). `base = max(min_charge, w/100 × rate × rate_multiplier)`, `fuel = base × fuel_pct`, `+ limited_access_fee` always, `+ liftgate_fee` if needed. `price` rounded to cents. `breakdown` keys `base, fuel, limited_access, liftgate`. `transit_days = 1 + ceil(miles / transit_miles_per_day)`. `delivery_date = add_business_days(ship_date, transit_days)`. Then apply the schedule:
    - **closure** (matched ship-to with `closed_from ≤ delivery ≤ closed_to`): `new_delivery = next_business_day(closed_to)`, `new_ship = subtract_business_days(new_delivery, transit_days)`. If `new_delivery ≤ due_date` → Quote with the shifted dates. Else `workable=False, problem="SCHOOL_CLOSED"`.
    - **deadline:** `delivery_date > due_date` → `workable=False, problem="DEADLINE_UNREACHABLE"`.
- [ ] **Step 1: Write failing tests:**
  - `test_distance_one_degree`: `distance_miles("00001","00002", ref, 1.2)` ≈ `69.09 × 1.2` (delta 0.5).
  - `test_rate_band`: `rate_per_cwt(85, 7.0, ref) == 17`, `rate_per_cwt(60, 200, ref) == 15`.
  - `test_quote_with_liftgate_and_limited_access`: C002 order (`880 COMMERCE DR, APPLETON, WI, 54914`, ART-220, 2 pallets, 900 lb, ship 2026-07-29, due 2026-08-20), carrier BADG → `price == 353.60` (base 153.00, fuel 30.60, limited 75, liftgate 95), `transit_days == 2`, `delivery_date == 2026-07-31`.
  - `test_min_charge_applies`: 100 lb → base == 150.
  - `test_school_closed_shifts_ship_date`: C001 default order (ship 07-29, transit 2 → 07-31 closed) → `ship_date == 2026-07-30`, `delivery_date == 2026-08-03`, workable.
  - `test_school_closed_past_due_unworkable`: same with due 2026-07-31 → `problem == "SCHOOL_CLOSED"`.
  - `test_deadline_unreachable`: C003 order to 53703, ship 07-29, due 07-30 → `problem == "DEADLINE_UNREACHABLE"`.
- [ ] **Step 2–4:** fail → implement → pass.
- [ ] **Step 5: Commit** `feat: LTL pricing and delivery schedule`.

---

### Task 8: Carrier matching, capacity, hardest-first rounds, declines

**Files:**
- Create: `freight_desk/carriers.py`
- Test: `tests/test_carriers.py`

**Interfaces:**
- Consumes: `quote`, Context.
- Produces:
  - `class Capacity(Protocol)`: `used(carrier_id, ship_date) -> int`, `take(carrier_id, ship_date) -> None`. `MemoryCapacity` implementation (dict-based) for tests. `Store` implements the same in Task 9.
  - `class Responses(Protocol)`: `responds(po_number, carrier_id) -> str` (`"accept"`/`"decline"`). `AlwaysAccept` implementation.
  - `eligible_quotes(order, ctx, capacity) -> tuple[list[Quote], dict[str, str]]`: applies §7.5 filters (blocked, insurance < ship date, state not served, weight > max, liftgate needed but unavailable, capacity full, quote unworkable) in that order. The dict maps excluded carrier → reason (`"blocked"`, `"insurance expired"`, …, or the quote's `problem`).
  - `score_quotes(quotes, order, ctx) -> list[tuple[float, Quote]]`: min-max scaled price (lower is better), on-time, and lane (`ref.lane_counts[(carrier, order.state)]`), weighted by settings. All-equal values scale to 1.0. Sorted by score desc, then carrier_id.
  - `RoundResult(po_number, outcome: str` (`BOOKED`/`NEEDS_YOU`) `, quote: Quote|None, benchmark: float|None, declined: list[str], reason_code: str|None, options: list[Quote])`
  - `book_round(orders, ctx, capacity, responses) -> list[RoundResult]`:
    ```
    for each order: quotes, excluded = eligible_quotes(...)
    sort orders by (len(quotes), due_date, po_number)      # hardest first
    for each order in that order:
        recompute quotes (capacity may have changed this round)
        if none:  NEEDS_YOU with reason:
                    "SCHOOL_CLOSED"        if some exclusion is SCHOOL_CLOSED and none is DEADLINE_UNREACHABLE
                    "DEADLINE_UNREACHABLE" elif some exclusion is DEADLINE_UNREACHABLE
                    "NO_CARRIER"           otherwise
                  options = quotes (even unworkable ones) from carriers that passed the hard filters, cheapest first
        benchmark = min price; cap = benchmark × (1 + price_cap_pct/100)
        for score, q in score_quotes(quotes): skip if q.price > cap
            resp = responses.responds(po, q.carrier_id)
            if accept: capacity.take(...); BOOKED; break
            else declined.append
        if not booked: NEEDS_YOU "NO_CARRIER_UNDER_CAP", options = all quotes cheapest first
    ```
- [ ] **Step 1: Write failing tests:**
  - `test_filters_exclude_blocked_expired_and_no_liftgate`: C002 order → eligible ids `{"BADG","FOXV"}`. Excluded reasons: `LAKE` `"insurance expired"`, `DRFT` `"blocked"`, `NWDX` `"no liftgate"`.
  - `test_c001_has_three_eligible`: C001 (dock) → `{"BADG","FOXV","NWDX"}`.
  - `test_score_prefers_cheaper_when_rest_equal`: two hand-made Quotes, equal on-time and lane → cheaper first.
  - `test_hardest_first_gets_the_last_slot`: MemoryCapacity with BADG 4/5 used and FOXV 3/3 used. Orders: C001 (eligible BADG, NWDX) and C002 (eligible BADG only) → C002 booked on BADG, C001 on NWDX.
  - `test_decline_rebooks_next_best`: responses decline `(po, top carrier)` → booked on another carrier, `declined == [top]`.
  - `test_all_under_cap_decline_goes_to_queue`: decline every carrier → NEEDS_YOU `NO_CARRIER_UNDER_CAP`, options sorted by price.
  - `test_unreachable_deadline_reason`: the Task 7 deadline order → NEEDS_YOU `DEADLINE_UNREACHABLE`.
- [ ] **Step 2–4:** fail → implement → pass.
- [ ] **Step 5: Commit** `feat: carrier matching with hardest-first booking and declines`.

---

### Task 9: sqlite store

**Files:**
- Create: `freight_desk/store.py`
- Test: `tests/test_store.py`

**Interfaces:**
- Produces `Store(path: Path | str)` (`":memory:"` allowed). Tables per §9:
  `orders(po_number PK, status, due_date, school_name, zip, carrier_id, data JSON)`,
  `events(id PK, po_number, at, kind, message, data JSON)`,
  `fixes(id PK, po_number, at, code, field, before JSON, after JSON, evidence JSON, undone INT DEFAULT 0)`,
  `decisions(id PK, po_number, at, who, action, detail)`,
  `bookings(po_number PK, carrier_id, ship_date, price, benchmark, entered_price, booked_at)`,
  `capacity_used(carrier_id, ship_date, count, PK(carrier_id, ship_date))`,
  `meta(key PK, value)`.
  Methods:
  - `save_order(order)`, `get_order(po) -> Order|None`, `orders(status: str|None = None, search: str|None = None) -> list[Order]`. Search is case-insensitive substring match on po/school/zip/carrier. `NEEDS_YOU` results are sorted by `due_date` then po; others by po.
  - `add_event(po, at: datetime, kind, message, data=None)`, `events(po) -> list[dict]` (oldest first).
  - `add_fix(po, at, fix) -> int`, `fixes(po: str|None = None, include_undone=True) -> list[dict]`, `mark_fix_undone(fix_id)`.
  - `add_decision(po, at, who, action, detail)`, `decisions(po=None) -> list[dict]`.
  - `add_booking(po, quote, benchmark, entered_price, at)`, `remove_booking(po)`, `bookings() -> list[dict]`.
  - Capacity Protocol: `used`, `take`, plus `give_back(carrier_id, ship_date)`.
  - `set_meta(key, value)`, `get_meta(key, default=None)`, `close()`.
- [ ] **Step 1: Failing tests:** order round-trip through the store; needs-you sort by due date; search by school substring; events in order; fix undo flag; capacity take/give_back; data survives closing and reopening a file-backed store (temp dir).
- [ ] **Step 2–4:** fail → implement → pass.
- [ ] **Step 5: Commit** `feat: sqlite store`.

---

### Task 10: Engine: the recovery loop

**Files:**
- Create: `freight_desk/engine.py`
- Test: `tests/test_engine.py`

**Interfaces:**
- Consumes: everything above.
- Produces `Engine(ref, settings, store, responses, clock)` where `clock` has `.now() -> datetime` and `.today -> date` (Task 12 builds `SimClock`; tests use a tiny stub). Methods:
  - `ingest(orders: list[Order]) -> None`: for each order: set `entered` if empty, `clean_order` (log one `CLEANED` event if notes), `ARRIVED` event, save as `NEW`.
  - `tick() -> dict` (`{"processed": n, "booked": n, "needs_you": n}`):
    1. For every `NEW` order: `run_order_checks` with `Context(existing=lambda po: <stored order with that PO other than this one>)`. Log each fix (`store.add_fix` + `FIX` event with before → after and evidence). If the order became `DROPPED`, log `DROPPED` and stop. If unresolved → `_to_needs_you(order, failure, suggestion)`. Else `READY`.
    2. `book_round` on all `READY` orders (using `store` as Capacity). For `BOOKED`: set carrier/price/benchmark/delivery/ship date (may be shifted). Compute `entered_price` = cheapest `quote(..., weight_lb=<entered weight as parsed>)` among eligible carriers, **only if** a weight fix was applied and the entered weight parsed to > 0. Then `add_booking`, plus `PRICED`, `OFFERED`/`DECLINED` (one per decline) and `BOOKED` events. For `NEEDS_YOU` → `_to_needs_you` with options.
  - `_to_needs_you(order, code, text, evidence, suggestion, options)`: plain-English `reason_text` per code (a dict in engine.py; e.g. `ADDR_NEW_DESTINATION: "New destination: this customer has never shipped here"`). Evidence lines. For `ADDR_NEW_DESTINATION` and `ADDR_ZIP_WRONG`, `options` include the cheapest quote **as ordered** and **with the suggestion applied** (labels `"As ordered"`, `"Suggested address"`). Logs a `NEEDS_YOU` event.
- [ ] **Step 1: Failing tests** (fixture reference, `Store(":memory:")`, stub clock at 2026-07-28 08:00, `AlwaysAccept`):
  - `test_clean_order_books_without_touch`: ingest `make_order()` → `tick()` → `BOOKED`, has a carrier, event kinds include `ARRIVED`, `PRICED`, `OFFERED`, `BOOKED`, and `store.decisions() == []`.
  - `test_missing_decimal_fixed_priced_and_booked`: weight 18000 → `BOOKED`, `weight_lb == 1800.0`, one fix row, `entered_price > price`.
  - `test_new_destination_queued_with_both_prices`: → `NEEDS_YOU`, `reason_code == "ADDR_NEW_DESTINATION"`, option labels `{"As ordered", "Suggested address"}`.
  - `test_identical_duplicate_dropped`: ingest the same order twice → tick → one `BOOKED`, one `DROPPED`.
  - `test_declined_then_rebooked_logged`: responses decline the first carrier → `BOOKED`, and one `DECLINED` event.
  - `test_no_alerts_for_handled_orders`: after a tick of 3 fixable orders, `store.orders(NEEDS_YOU) == []`. *(Brain-fry rule: handled means silent.)*
- [ ] **Step 2–4:** fail → implement → pass (whole suite).
- [ ] **Step 5: Commit** `feat: engine recovery loop`.

---

### Task 11: Coordinator actions, undo, options

**Files:**
- Modify: `freight_desk/engine.py`
- Test: `tests/test_engine_actions.py`

**Interfaces:**
- Produces on `Engine` (each logs a `decisions` row with `settings.coordinator_name` + a `DECISION` event, then reprocesses that one order immediately, i.e. checks + `book_round([order])`):
  - `accept_suggestion(po)`: apply `order.suggestion`, clear it, status `NEW`, reprocess.
  - `confirm(po, code)`: add the code to `confirmed`, reprocess (e.g. "Book as ordered" for a new destination).
  - `edit_field(po, field, raw)`: parse like intake (reuse intake's cell parsers, exposed as `intake.parse_field(field, raw)`), set it, reprocess.
  - `choose_carrier(po, carrier_id)`: book on that carrier's quote even if over the cap. Capacity is still enforced: raise `ValueError("carrier full")`.
  - `hold(po)` → `HELD`. `release(po)` → reprocess. `cancel(po)` → `CANCELLED` (and remove the booking/capacity if booked).
  - `undo_fix(po, fix_id)`: restore `before`, add the code to `blocked_fixes`, `mark_fix_undone`. If booked → `remove_booking` + `give_back`. Then `_to_needs_you(order, "FIX_UNDONE", ...)` showing both values. **No reprocess.**
  - `options_for(po) -> list[dict]` each `{"label", "action", "args"}`. Per reason: new destination → `Book as ordered` (confirm), `Use suggested address` (accept_suggestion); any reason with a suggestion → `Use suggested fix`; reasons with priced options → one `Book <carrier name> $<price>` per option (choose_carrier); always `Edit a field…` (edit_field), `Hold`, `Cancel`.
- [ ] **Step 1: Failing tests:**
  - `test_accept_suggestion_books_at_usual_address`, `test_confirm_books_as_ordered`.
  - `test_edit_to_bad_value_returns_to_queue_with_new_reason` *(RF 5)*: queued new-destination order; `edit_field(po, "zip", "54931")` → still `NEEDS_YOU` with `reason_code == "ADDR_ZIP_WRONG"`.
  - `test_choose_carrier_over_cap_books_and_logs_decision`.
  - `test_hold_release_cancel`.
  - `test_undo_fix_unbooks_and_blocks`: 18000-lb order booked → `undo_fix` → status `NEEDS_YOU`, `reason_code == "FIX_UNDONE"`, `weight_lb == 18000`, `bookings() == []`, capacity back to 0, and a later `tick()` does **not** re-fix it.
  - `test_options_for_new_destination`: labels include `"Book as ordered"`, `"Use suggested address"`, `"Hold"`, `"Cancel"`.
- [ ] **Step 2–4:** fail → implement → pass (whole suite).
- [ ] **Step 5: Commit** `feat: coordinator actions and undo`.

---

### Task 12: Clock, days, feed, and the sample-data generator

**Files:**
- Create: `freight_desk/clock.py`, `freight_desk/day.py`, `tools/make_sample_data.py`
- Generate + commit: `data/reference/*.csv` (settings.json from Task 1 kept), `data/sample/clean_day/`, `data/sample/summer_rush_day/`, `data/sample/problem_files/`
- Test: `tests/test_day_and_data.py`

**Interfaces:**
- Produces:
  - `SimClock(operating_date: date, start: time)` with `now() -> datetime`, `today -> date` (property), `advance(minutes: int)`.
  - `Day(name, folder: Path, operating_date: date, start: time, end: time)` with properties `orders_file` (`orders.csv`), `responses_file` (`carrier_responses.csv`), `answer_key_file` (`answer_key.csv`). `load_day(folder) -> Day` reads `day.json`.
  - `DayFeed(orders: list[Order])`: `due(now: datetime) -> list[Order]` returns, once each, orders with `arrival_time ≤ now.time()`. `remaining -> int`.
  - `FileResponses(path)` implements `Responses`. Missing file → everyone accepts.
  - `tools/make_sample_data.py`: `main(out_root: Path = Path("data"), seed: int = 201)`. **Deterministic** (a `random.Random(seed)` instance, no global random, sorted outputs). Writes:
    - **reference:** ~80 real Wisconsin/Minnesota/Illinois/Iowa/Michigan ZIPs with correct city/state and approximate lat/lon (warehouse 54956 Neenah WI); ~60 fictional schools; 1–2 known addresses each (~30% no dock; ~10% with a late-July/early-August closure); 6 products (school supplies, classes 55–100, 300–900 lb/pallet); 8 fictional carriers (names like Badger Freight, Fox Valley LTL, Northwoods Express, Lakeshore Carriers, Driftless Logistics, Prairie Line, Kettle Moraine Freight, Great Lakes Transit), one blocked, one with expired insurance, daily capacities 20–50; a rate table (classes × 4 bands); 90 days of history.
    - **`clean_day`** (operating date 2026-07-28, 07:00–17:00): 40 feasible orders, about half with formatting noise only, no declines. Answer key: all `clean`.
    - **`summer_rush_day`** (2026-07-28): 200 orders. Plant exactly: `WEIGHT_DECIMAL` 8, `WEIGHT_UNITS` 3, `WEIGHT_MISSING` 4, `WEIGHT_PALLET_MISMATCH` (fixable) 3, `PALLETS_MISSING` 3, `ADDR_CITY_MISSPELLED` 6, `ADDR_ZIP_WRONG` (fixable) 4, `ADDR_STREET_MISSPELLED` 5, `ADDR_MISSING_FIELD` 3, `CUSTOMER_UNKNOWN` 2, `SKU_UNKNOWN` 2, `SHIP_DATE_MISSING` 2, `DUE_DATE_MISSING` 2, `SCHOOL_CLOSED` (shiftable) 2, identical duplicate 2 → all auto-handled. Set-aside: `ADDR_NEW_DESTINATION` 2, `ADDR_ZIP_WRONG` (unfixable) 1, `WEIGHT_PALLET_MISMATCH` (unfixable) 1, `TOO_BIG_FOR_LTL` 1, `DATES_BACKWARDS` 1, `SCHOOL_CLOSED` (past due) 1, `DEADLINE_UNREACHABLE` 1, different-content duplicate 1, `NO_CARRIER_UNDER_CAP` 1 (every carrier declines it). Plus 5 clean orders whose responses decline every carrier except one designated under-cap carrier (use `freight_desk.pricing` to pick it) → rebooked. Clean orders vary weight ±10% around expected only.
    - **Answer key** columns: `po_number, planted, expected_outcome` (`booked`/`needs_you`/`dropped`) `, expected_field, expected_value, expected_reason`.
    - **`problem_files`:** `orders_missing_column.csv` (no `weight_lb`), `orders_empty.csv` (header only), `orders_notes.txt`, `orders_bad_cells.csv` (one weight `12OO`, one date `soon`, otherwise valid), `orders_duplicate_conflict.csv` (two rows, same PO, different pallets). Plus `day.json` and an answer key for the cell-level rows.
- [ ] **Step 1: Failing tests:**
  - `test_generator_is_deterministic`: run `main` into two temp dirs → every file's bytes identical.
  - `test_reference_invariants`: every ship-to ZIP is in `zip_codes`; every order SKU is in products unless planted `SKU_UNKNOWN`; carrier names contain none of a small banned list of real carrier brands (`["FedEx","UPS","XPO","Estes","Saia","ODFL","Old Dominion","R+L","ABF","YRC"]`).
  - `test_rush_day_plant_counts`: answer key counts per `planted` match the numbers above; total needs-you planted ≤ 15% of 200.
  - `test_clock_and_feed`: clock at 07:00, an order arriving 07:10 is not due; after `advance(15)` it's due exactly once.
  - `test_load_day`: `load_day("data/sample/clean_day").operating_date == date(2026,7,28)`.
- [ ] **Step 2–4:** fail → implement → run `.venv/bin/python tools/make_sample_data.py` → pass.
- [ ] **Step 5: Commit** generator + generated data: `feat: sample-data generator with answer keys`.

---

### Task 13: Report and chart

**Files:**
- Create: `freight_desk/report.py`
- Test: `tests/test_report.py`

**Interfaces:**
- Produces:
  - `ReportSummary` dataclass: `operating_date, total_orders, booked, needs_you, held, cancelled, dropped, touchless_pct` (booked with no decisions ÷ (total − dropped) × 100) `, fixes_by_code: dict[str,int]` (not undone) `, fixes_undone, price_error_caught` (Σ |entered_price − price| over bookings with `entered_price`) `, cost_of_declines` (Σ price − benchmark over bookings).
  - `build_report(store, out_dir: Path) -> ReportSummary`: uses **pandas** DataFrames from store rows. Writes `summary.txt` (`summary_text`), `bookings.csv`, `needs_you.csv` (po, school, due, size, reason, evidence joined), `fixes.csv`, and `outcomes_by_failure.png`: **seaborn** horizontal bar chart, y = failure code, hue = `Fixed automatically` / `Set aside for coordinator` (palette = `theme.CHART_COLORS(settings.theme)`, Task 15 — run Task 15 before this task), title `"What went wrong today, and who handled it"`, 150 dpi.
  - `summary_text(summary) -> str`: leads with impact, e.g. `"214 orders · 205 shipped with no human touch (96%) · 3 need you · $4,320 of price error caught · $85 cost of declines · 0 automatic fixes undone"`.
- [ ] **Step 1: Failing tests:** run a small engine scenario into a temp store → `build_report` → all 5 files exist, PNG > 10 KB, `touchless_pct` correct for a hand-built case (e.g. 3 booked, 1 via decision, 1 dropped → 2/4 = 50.0), and `summary_text` starts with the order count.
- [ ] **Step 2–4:** fail → implement → pass.
- [ ] **Step 5: Commit** `feat: end-of-day report and seaborn chart`.

---

### Task 14: Headless run, answer check, the three test scenarios, threshold tuning

**Files:**
- Create: `run_day.py`, `freight_desk/answer_check.py`
- Test: `tests/test_scenarios.py` (writes `docs/testing-evidence.md`)

**Interfaces:**
- Produces:
  - `answer_check.AnswerScore(planted_total, planted_ok, clean_total, clean_changed, mismatches: list[str])`. `check_answers(store, key_path) -> AnswerScore`: `booked` + field/value → order BOOKED and a non-undone fix with that code/field/after. `needs_you` → status NEEDS_YOU and that reason. `dropped` → DROPPED. `clean` → BOOKED with zero fixes.
  - `run_day.run(day_folder: Path, out_root: Path = Path("output/runs")) -> tuple[ReportSummary, AnswerScore|None]`: fresh `out_root/<day>/freight_desk.db` (delete if present), `SimClock` at day start, loop: feed `due(now)` → `engine.ingest` → `engine.tick()` → `clock.advance(tick_minutes)` until the feed is empty and the clock passes the day end. Then `build_report(store, out_root/<day>/report)`. For a day containing order files that aren't `orders.csv` (problem_files), read **every** file in the folder through `read_order_file`, log errors to `out_root/<day>/intake_errors.txt`, and feed the good orders.
  - `run_day.main(argv)`: `python run_day.py summer_rush_day` (name under `data/sample/` or a path). Prints `summary_text`, then `"Answer key: X of Y planted failures handled as expected · Z clean orders wrongly changed"`, then any intake errors.
- [ ] **Step 1: Write `tests/test_scenarios.py`** with three tests. Each appends a row `(scenario, what was tested, expected, actual, PASS/FAIL)` to a module-level list. `tearDownModule` writes `docs/testing-evidence.md` (a table, plus the answer-key score and the date of the run):
  - `test_normal_clean_day`: expect `needs_you == 0`, `booked == 40`, no fixes.
  - `test_meaningful_summer_rush_day`: expect `planted_ok == planted_total`, `clean_changed == 0`, the 5 decline orders booked on their designated carriers, the all-decline order `NO_CARRIER_UNDER_CAP`, `needs_you / total ≤ 0.15`.
  - `test_problem_files`: expect 3 file-level errors (missing column, empty, not CSV), each naming its file; the run completes; the bad-cells rows are handled per their key; the conflicting duplicate is `NEEDS_YOU` `DUPLICATE_PO`.
- [ ] **Step 2: Run, expect FAIL** (no run_day).
- [ ] **Step 3: Implement** `answer_check.py`, `run_day.py`.
- [ ] **Step 4: Run the scenarios and tune.** If any planted failure mismatches, first decide whether the **rule** or the **generator** is wrong per §7.3 (the design is the authority), fix that one, and re-run. **Never loosen a test to pass.** Record every threshold change in `settings.json` and note it in the commit message.
- [ ] **Step 5: Run the full suite.** `.venv/bin/python -m unittest discover -s tests -v` → all PASS. Then `.venv/bin/python run_day.py summer_rush_day` prints the summary and a perfect answer-key line.
- [ ] **Step 6: Commit** including `docs/testing-evidence.md`: `feat: headless run, answer check and scenario tests`.

---

### Task 15: Theme presets (100% Python, no HTML anywhere [decided by Gabriel])

**Files:**
- Create: `freight_desk/gui/__init__.py`, `freight_desk/gui/theme.py`
- Modify: `freight_desk/settings.py` + `data/reference/settings.json` (add `theme="dispatch"`)
- Test: `tests/test_theme.py`

**Interfaces:**
- Produces `theme.py`, the only place colors and fonts are declared:
  - `PRESETS: dict[str, dict]` with exactly four keys, values `{BG, SURFACE, TEXT, MUTED, ACCENT, ON_ACCENT, DANGER, OK, BORDER, FONT_FAMILY, FONT_SIZE, PAD, ROW_HEIGHT}`:
    - `dispatch`: `#F6F1E7 #FFFFFF #1F2328 #6B6F76 #1F4E79 #FFFFFF #B42318 #1E7B4A #D9D2C3`, Helvetica, 13, 10, 30
    - `night`: `#0C0E13 #171A21 #ECEAE4 #9A9DA6 #F4A840 #1C1008 #FF8A7A #3DD68C #2B2F38`, Helvetica, 13, 10, 30
    - `bus`: `#FBF6E9 #FFFDF7 #22201C #6E6658 #22201C #FFFFFF #C2410C #3F7D3A #E3D9BF`, Verdana, 12, 10, 30
    - `clean`: `#F4F5F7 #FFFFFF #111827 #6B7280 #15803D #FFFFFF #DC2626 #15803D #E5E7EB`, Helvetica, 13, 14, 36
  - `get(name: str) -> dict`: unknown name → the `dispatch` preset.
  - `apply(root: tk.Tk, name: str) -> ttk.Style`: configures the `clam` theme (window bg, Treeview row height/colors/selection = ACCENT/ON_ACCENT, heading style, `Accent.TButton`, `Danger.TButton`, notebook tabs, labels, entries) and returns the style.
  - `CHART_COLORS(name) -> tuple[str, str]` = `(ACCENT, DANGER)`, used by `report.py` so the saved chart matches the window.
- [ ] **Step 1: Failing tests:** four presets, each with all 13 keys; every color is a valid `#RRGGBB`; `get("nope") == PRESETS["dispatch"]`; `load_settings` default `theme == "dispatch"`.
- [ ] **Step 2–4:** fail → implement → pass. (`apply` is exercised by Task 16's smoke test.)
- [ ] **Step 5: Commit** `feat: four theme presets`.
- Gabriel's pick happens in Task 16: screenshots of the **real window** in each preset. Switching is a one-line `settings.json` change.

---

### Task 16: The window: components, screens, and an impeccable-UX pass

Gabriel's bar [decided]: **100% Python, and it must look amazing with impeccable UI/UX.** A default gray tkinter window fails this task even if every button works. Split into three reviewable parts.

#### 16a. Component kit (`freight_desk/gui/widgets.py`)

Hand-drawn on `tk.Canvas`, styled only from `theme.py`, so the app doesn't look like stock tkinter:
- `Card(parent, padding)`: rounded-corner surface (radius 10) with a 1px border.
- `Pill(parent, text, kind)`: rounded status chip. `kind` ∈ `booked|needs_you|held|cancelled|dropped|fixed`, each with a soft tinted background + strong text color.
- `Button(parent, text, kind="primary"|"secondary"|"danger", command, shortcut=None)`: rounded, **hover** and **pressed** states, disabled state, keyboard-focus ring, optional shortcut hint ("1") on the right.
- `KpiTile(parent, value, label)`: big number + muted label.
- `Toast(root)`: `show(text, kind)`. A small non-blocking banner at the bottom-right that slides/fades in and out over ~200 ms via `after()`. Used for "Booked with Fox Valley LTL ✓" and similar. **Never a modal popup** for routine feedback.
- Type scale from theme: `TITLE 20 bold`, `SECTION 15 bold`, `BODY 13`, `CAPTION 11 muted`. Spacing on an **8px grid**.
- Windows: call `ctypes.windll.shcore.SetProcessDpiAwareness(1)` inside try/except so text isn't blurry. Mac Retina is native.
- Tests (`tests/test_widgets.py`, skip on `tk.TclError`): each widget builds and destroys. Button hover/press switch the fill color. A disabled Button doesn't call `command`. Toast schedules its own removal.

#### 16b. Screens (`app.py`, `main_window.py`, `queue_tab.py`, `orders_tab.py`, `report_tab.py`)

- Consumes: Engine, Store, Day/DayFeed/SimClock, report, `theme.apply(root, settings.theme)`, widgets. No colors or fonts declared outside theme.py.
- **Layout:** a left **sidebar** (Needs you · with a count badge / All orders / Report), a top bar (day + clock, one-line status `214 orders · 205 handled on their own · 3 need you`, then Import file · Demo feed ▶/⏸ · Start new day · Save report), and the content area. Min size 1100×700. It must look intentional at both **1280×800** and **1920×1080** (content max-width so lines don't stretch across a wide screen).
- On start: open `freight_desk.db` (create if missing). If it has no orders, load `settings.default_day` as the active day (clock at its start, feed ready, not running).
- **Needs you:** a list of order cards (not a raw grid) sorted by due date, each showing PO · school · due · **size** (`4 pallets · 2,800 lb · $3,900`) · reason as a Pill. Selecting one shows the **decision panel**: a plain-English headline (never a code like `ADDR_NEW_DESTINATION`), evidence lines, receiving hours, side-by-side priced choices, then option Buttons from `engine.options_for(po)`. The recommended option is primary, the rest secondary, Cancel danger. Number shortcuts are 1–9. "Edit a field…" opens a small styled dialog (field dropdown + value, validation message inline). Choosing a carrier over the cap asks once: "This is $X over the cap. Book anyway?". After any action: Toast, the card animates out, and the next card is selected automatically.
- **Empty state** (nothing needs you): a calm centered message, e.g. "Nothing needs you right now. 205 of 214 orders were handled on their own today."
- **All orders:** search box (⌘F / Ctrl+F), status filter, rows with Pills. Selecting one shows a **timeline** (time · icon-like glyph · message) and its fixes. Each fix shows before → after and evidence, with an **Undo** Button.
- **Report:** a row of KpiTiles (touchless %, need you, price error caught, cost of declines, fixes undone), then the seaborn chart **embedded live** via matplotlib's Tk canvas (`FigureCanvasTkAgg`; matplotlib ships with seaborn), themed with `theme.CHART_COLORS`. Save report writes the files and Toasts the folder path.
- **Inbox watcher** every `inbox_poll_seconds`: new `data/inbox/*.csv` → ingest → tick → move to `data/inbox/processed/`. File errors show as an inline dismissible banner, never a popup storm.
- **Demo feed:** every 1.5 real seconds, advance the clock by `tick_minutes`, ingest `feed.due`, tick. New cards fade into Needs you, and the status line counts up.
- **Keyboard:** ↑/↓ moves through lists, Enter = primary option, 1–9 = options, Esc closes dialogs, ⌘F/Ctrl+F = search.
- **Brain-fry rule (§1.1):** no sounds, and no popups or Toasts for orders the tool handled itself. Only the count changes.
- Smoke test (`tests/test_gui_smoke.py`, skip on `tk.TclError`): build the window on a temp db with `data/sample/clean_day`, call the demo-tick handler 3×, assert the status line shows a non-zero count, switch every view, destroy.

#### 16c. UX review loop (impeccable skill + screenshots)

- [ ] Launch the app, run `summer_rush_day` to the end of the day, and screenshot every view and state (Needs you with a selection, the edit dialog, a Toast, the empty state, All orders + timeline, Report) at 1280×800 and 1920×1080 into `docs/screenshots/`.
- [ ] Critique the screenshots against the **impeccable** skill's checklist: hierarchy, spacing rhythm, alignment, contrast (WCAG AA for text), copy, empty/error states, and consistency. Score each screen /10. Fix and re-shoot until **every screen is ≥ 9/10**. Record the scores and what changed per round in `docs/screenshots/README.md`.
- [ ] Functional QA: work one item of each reason type, undo one fix, search, save the report. Confirm each order's status and timeline afterwards match §8.
- [ ] Screenshot the Needs-you view once in **each of the four presets** (`docs/screenshots/look-<preset>.png`) and send them to Gabriel to pick. Set his pick in `settings.json` (default `dispatch` until he answers).
- [ ] Commit per part: `feat: component kit`, `feat: Freight Desk window`, `polish: UX review fixes`.

---

### Task 17: README, sample output, fresh-clone check, PR

**Files:**
- Create: `README.md`, `docs/sample-output/` (copy of one `summer_rush_day` report)

- [ ] **Step 1: README** sections: *What it does* (3–4 sentences: user, problem, what it handles, what it leaves to you) · *Requirements* (Python 3.10+ with tkinter: python.org installer on Windows/Mac) · *Setup* (Mac and Windows blocks: create venv, `pip install -r requirements.txt`) · *Run the app* (`python app.py`, then press Demo feed) · *How to use it* (Needs you → decide; All orders → look up and undo; Report → save) · *Run without the window* (`python run_day.py summer_rush_day`) · *Run the tests* (`python -m unittest discover -s tests -v`) · *Sample data* (the three days, what's planted, regenerate with `python tools/make_sample_data.py`) · *Project layout* · *Testing evidence* (link `docs/testing-evidence.md`, `docs/screenshots/`) · *Authors* (Gabriel Torres and Sophie, IS201, built with a coding agent).
- [ ] **Step 2: Sample output.** `run_day.py summer_rush_day` → copy its report folder to `docs/sample-output/`.
- [ ] **Step 3: Full verification.** Full test suite PASS; `run_day.py` for all three days; app launches.
- [ ] **Step 4: Whole-branch review** (superpowers:requesting-code-review) on `build/freight-desk` vs `main`. Fix what's real.
- [ ] **Step 5: Push + draft PR** `build/freight-desk → main` with a plain-English summary, test results, and screenshots.
- [ ] **Step 6: Fresh-clone check** (after merge to main): in an empty temp folder, `git clone https://github.com/ChickenPeep/IS201-Capstone`, follow the README word for word (new venv, install, tests, `run_day.py`, `app.py` launches). Report the exact output.
