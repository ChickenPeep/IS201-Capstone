# Freight Desk

A desktop tool for the transportation coordinator at a school-supply wholesaler during the summer
back-to-school rush, when hundreds of orders a day have to get on a truck before schools open.

![The Needs you screen: one order the tool set aside, with both choices already priced](docs/screenshots/1280-queue-new-destination.png)

## What it does

Most orders are fine. What stops them is a small mistake on the purchase order: a missing decimal
point in the weight (18,000 lb instead of 1,800), a misspelled city, or an address that doesn't match
the records exactly ("Street" vs "St"). Each one used to wait for the coordinator to fix it by hand.

Freight Desk checks every order as it arrives. When the data proves the fix (at least two pieces of
evidence, such as the school's past orders and the ZIP code table), it fixes the order on its own,
prices it, books the best carrier and writes down why. If a carrier turns the load down, it rebooks
on the next one. Anything it can't prove, like a school shipping to a brand-new address or a closed
school, goes to **Needs you** with the reason in plain English and every choice already priced, so
the coordinator only makes the decision. Every automatic fix is logged, and can be undone while the
order is still open (not dropped or cancelled).

On the busy sample day it handles 188 of 198 orders on its own and sets 10 aside.

## Requirements

- **Python 3.10 or newer, with tkinter** (the window). 3.10 is the oldest version it runs on; it was
  tested on Python 3.10 and 3.14. The installer from
  [python.org](https://www.python.org/downloads/) includes tkinter on both Windows and Mac and is the
  recommended way to get Python.
- Homebrew's Python on a Mac may come without tkinter (`brew install python-tk@3.12` adds it; use your
  Python's version number). Without it the window won't open, but `run_day.py` (below) still runs
  the whole program with no window. A missing tkinter, a missing package or a Python that is too old
  is reported in one plain sentence when you start the app.
- Two packages, installed in Setup: `pandas` 2.0 or newer and `seaborn` 0.13 or newer (seaborn brings
  matplotlib).

## Setup

Download or clone this repository, open a terminal in its folder, then:

**Mac**

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

**Windows** (Command Prompt or PowerShell)

```bat
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

If PowerShell refuses to run `activate`, use Command Prompt, or skip activating and type
`.venv\Scripts\python` wherever this page says `python`.

Every command below assumes the virtual environment is active (your prompt starts with `(.venv)`)
and that you are in the repository folder. On a Mac, `python` works once the environment is active.

## Run the app

```bash
python app.py
```

Then press **▶ Demo feed** (top right). It plays the busy sample day through a simulated clock from
7:00 AM to 5:00 PM: orders arrive, most are fixed and booked on their own, and the few that need a
person appear under **Needs you**. Press it again to pause.

The window sizes itself to the screen: it follows Windows display scaling (125%, 150%, ...) and grows on
big monitors, so it looks the same size as other apps on any computer. To pick a size by hand, start it
with `FREIGHT_DESK_SCALE` set, for example `set FREIGHT_DESK_SCALE=1.25` (Windows) or
`FREIGHT_DESK_SCALE=1.25 python app.py` (Mac), then `python app.py`.

The window remembers where it was when you close it. To replay a day from the start, press
**Start new day** and pick one; the old day is archived in `output/archive/`.

## How to use it

- **Needs you** (the first screen): the orders the tool couldn't settle, soonest due date first. Pick
  one to see the reason, the evidence and the priced choices. Click a choice, or press its number
  (**1–9**); **Enter** takes the recommended one. Choices fit the problem: book a carrier, use the
  suggested address, edit a field, hold or cancel. Booking above the price cap asks once.
- **All orders**: search by PO, school, ZIP or carrier (**Ctrl+F**, or **⌘F** on a Mac). Pick an
  order to see its facts, any automatic fix with its evidence, and a timeline of everything that
  happened to it. **Undo** reverses a fix: the original value comes back and the order goes to Needs you.
  A dropped duplicate or a cancelled order is closed, so its fixes show no Undo. A held order shows
  **Release** (back into the flow), **Edit a field** and **Cancel** here.
- **Change log**: every change to every order in one list, newest first, so nothing needs clicking
  into. Each row shows the time, **who** made it, the order, and what changed (before → after, with
  the evidence for an automatic fix). Filter to **Automatic** or **By people**; click a row (or
  **Open order ›**) to jump to that PO on All orders.
- **Who did it, everywhere**: the tool's own work carries the square **FD** mark; anything a person
  did carries a round mark with their initials (the name comes from `coordinator_name` in
  `settings.json`). On All orders, an order a person touched shows their initials beside its status,
  its header says "Booked automatically" or "Booked by Jordan Reyes", and a booked order a person changed
  by hand shows **Fixed** instead of **Booked**. The **By people** filter on All orders lists only the
  orders a person worked on, latest change first, so a slip is easy to find again.
- **Report**: today's numbers and a chart of what was fixed on its own vs set aside. **Save report**
  writes it to `output/reports/2026-07-28/`.
- **Bringing in your own orders**: press **Import file** and pick a CSV, or drop CSV files into
  `data/inbox/` while the window is open (it checks every few seconds). A file that can't be read is
  explained in a banner and the app keeps running. `data/sample/clean_day/orders.csv` shows the columns.

## Run without the window

```bash
python run_day.py summer_rush_day
```

This runs a whole sample day through the same program with no window, prints a summary, scores the
result against the day's answer key, and writes a report. The other days are `clean_day` and
`problem_files`. Expected output for the busy day:

```text
198 orders · 188 shipped with no human touch (94%) · 10 need you · $40,598 of price error caught · $17 cost of declines · 0 automatic fixes undone · 2 duplicate copies dropped
Answer key: 66 of 66 planted failures handled as expected · 0 clean orders wrongly changed
Report written to output/runs/summer_rush_day/report
```

- **shipped with no human touch**: fixed if needed, priced and booked without the coordinator.
- **need you**: set aside for a decision. **price error caught**: how far off the prices would have
  been if the wrong weights had been left in. **cost of declines**: extra paid when a carrier turned a load down.
- **Answer key**: every planted mistake ended as expected, and no clean order was changed.

Exit code: 0 done, 1 no such day, 2 the answer key found a mismatch, 3 it couldn't start (Python
older than 3.10, `pandas` or `seaborn` missing, or a broken `settings.json`); each prints one plain
line saying why.

The report folder holds `summary.txt`, `bookings.csv`, `needs_you.csv`, `fixes.csv` (every fix with
before, after and evidence) and `outcomes_by_failure.png`. A copy is in
[`docs/sample-output/`](docs/sample-output/) if you'd rather not run anything. `problem_files` also lists
the files it rejected. The run keeps its own database, so it never touches the window's.

## Run the tests

```bash
python -m unittest discover -s tests
```

About 520 tests, finishing in under a minute with `OK`. Add `-v` to see each test's name. On a
Python without tkinter the three window-test files are skipped and everything else still runs.

## Sample data

All data is made up: fictional schools in Wisconsin and nearby states, fictional carriers, one
warehouse in Neenah, WI. It is in `data/`, ready to use.

| Day (`data/sample/`) | What's in it |
|---|---|
| `clean_day` | 40 orders with formatting noise only (capitals, "Street" vs "St"). Every one should book with no fixes. |
| `summer_rush_day` | 200 orders (198 once two exact duplicate copies are dropped), 66 with a planted mistake: weights with a missing decimal or in kg, misspelled cities and streets, wrong ZIPs, missing fields, duplicate POs, closed schools, new addresses, impossible deadlines, and carriers that decline, including one order every carrier under the cap declines. |
| `problem_files` | Broken files: a missing column, an empty file, a text file, a weight typed as `12OO`, an unreadable date, and the same PO twice with different contents. |

Each day has an `answer_key.csv` listing every order, the mistake planted in it and the outcome the
program should reach; the tests and `run_day.py` score against it. The day's simulated date is
July 28, 2026, so the program never depends on the date on your computer.

To rebuild every data file from scratch:

```bash
python tools/make_sample_data.py
```

It uses a fixed random seed, so it writes the same files every time, then checks each day against its key.

## Change the look

The window has four looks. Set `"theme"` in `data/reference/settings.json` to `dispatch` (default,
light), `night` (dark), `bus` (wide, easy-to-read font) or `clean` (minimal), then reopen the app.
Every other business number (price cap, weight limits, matching thresholds) lives in the same file.

![The Night look](docs/screenshots/look-night.png)

## Project layout

```text
app.py                   opens the window
run_day.py               runs a sample day with no window
requirements.txt         pandas>=2.0, seaborn>=0.13
freight_desk/            the program: intake, clean-up, rules/, pricing, carriers, engine, store, report
freight_desk/gui/        the window (tkinter)
data/reference/          ZIP codes, schools, addresses, products, carriers, rates, settings.json
data/sample/             the three sample days and their answer keys
data/inbox/              drop order files here while the window is open
tools/make_sample_data.py  rebuilds the sample data
tests/                   unit tests and the three scenario tests
docs/                    design, testing evidence, screenshots, sample output
```

Runs and saved reports go to `output/`, and the window's database is `freight_desk.db`. Neither is
part of the repository.

## Testing evidence

- [`docs/testing-evidence.md`](docs/testing-evidence.md): written by the test suite on every run. A
  table of what was tested, expected vs actual, and pass or fail for the three scenarios.
- [`docs/screenshots/`](docs/screenshots/): every screen at two window sizes and in all four looks,
  with the design review notes.
- [`docs/sample-output/`](docs/sample-output/): one real report from `summer_rush_day`.

![The All orders screen: an order's automatic fix, its evidence, Undo, and its timeline](docs/screenshots/1280-orders-timeline.png)

## Design

[`docs/design.md`](docs/design.md) explains the problem, the rules for when the tool may fix
something on its own, and why it was built to take work off the coordinator rather than give them
more to watch.

## Authors

Gabriel Torres and Sophie, for IS201. Built with the help of a coding agent.
