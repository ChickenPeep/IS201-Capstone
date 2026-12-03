"""Make the sample data (design §6): reference tables, three sample days and their answer keys.

Run from the repo root:   .venv/bin/python tools/make_sample_data.py

Everything comes from one random.Random(seed), and every file is written in a fixed order, so the
same seed gives the same bytes on every machine. After writing, each sample day is run through the
real Engine and compared with its answer key; any difference stops the script with a list of them.
"""
from __future__ import annotations

import csv
import json
import math
import random
import shutil
import sys
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:  # so "python tools/make_sample_data.py" can import freight_desk
    sys.path.insert(0, str(REPO_ROOT))

from freight_desk.carriers import MemoryCapacity, eligible_quotes, score_quotes  # noqa: E402
from freight_desk.cleanup import clean_order, normalize_street, normalize_text, similarity, street_base  # noqa: E402
from freight_desk.clock import SimClock  # noqa: E402
from freight_desk.dates import next_business_day, subtract_business_days  # noqa: E402  (cross-checks only)
from freight_desk.day import DayFeed, FileResponses, load_day  # noqa: E402
from freight_desk.engine import Engine  # noqa: E402
from freight_desk.intake import REQUIRED_COLUMNS, parse_field, read_order_file  # noqa: E402
from freight_desk.models import BOOKED, DROPPED, NEEDS_YOU, Order, Quote  # noqa: E402
from freight_desk.pricing import quote  # noqa: E402
from freight_desk.reference import EXPECTED_COLUMNS, Reference, load_reference  # noqa: E402
from freight_desk.rules import Context  # noqa: E402
from freight_desk.rules.weight import KG_PER_LB, LB_PER_KG  # noqa: E402
from freight_desk.settings import Settings, load_settings  # noqa: E402
from freight_desk.store import MEMORY, Store  # noqa: E402

# ---------------------------------------------------------------- fixed facts of the simulation

OPERATING_DATE = date(2026, 7, 28)  # a Tuesday in the summer rush
DAY_START = "07:00"
DAY_END = "17:00"
SETTINGS_SOURCE = REPO_ROOT / "data" / "reference" / "settings.json"

# Real ZIP codes (city, state, approximate latitude and longitude). The warehouse is 54956 Neenah, WI.
ZIP_CODES = [
    ("54956", "NEENAH", "WI", 44.1858, -88.4626), ("54901", "OSHKOSH", "WI", 44.0247, -88.5426),
    ("54902", "OSHKOSH", "WI", 43.9950, -88.5600), ("54904", "OSHKOSH", "WI", 44.0300, -88.6100),
    ("54911", "APPLETON", "WI", 44.2769, -88.3909), ("54913", "APPLETON", "WI", 44.3200, -88.4500),
    ("54914", "APPLETON", "WI", 44.2697, -88.4762), ("54915", "APPLETON", "WI", 44.2400, -88.3600),
    ("54952", "MENASHA", "WI", 44.2022, -88.4465), ("54130", "KAUKAUNA", "WI", 44.2780, -88.2720),
    ("54301", "GREEN BAY", "WI", 44.4900, -88.0100), ("54302", "GREEN BAY", "WI", 44.5000, -87.9800),
    ("54303", "GREEN BAY", "WI", 44.5300, -88.0500), ("54304", "GREEN BAY", "WI", 44.4900, -88.0700),
    ("54311", "GREEN BAY", "WI", 44.4900, -87.9200), ("54313", "GREEN BAY", "WI", 44.5800, -88.1000),
    ("54935", "FOND DU LAC", "WI", 43.7750, -88.4380), ("54937", "FOND DU LAC", "WI", 43.8000, -88.5000),
    ("53081", "SHEBOYGAN", "WI", 43.7300, -87.7300), ("53083", "SHEBOYGAN", "WI", 43.7900, -87.7700),
    ("54220", "MANITOWOC", "WI", 44.0900, -87.6800), ("54241", "TWO RIVERS", "WI", 44.1500, -87.5700),
    ("53703", "MADISON", "WI", 43.0750, -89.3800), ("53704", "MADISON", "WI", 43.1200, -89.3500),
    ("53705", "MADISON", "WI", 43.0700, -89.4500), ("53711", "MADISON", "WI", 43.0300, -89.4500),
    ("53713", "MADISON", "WI", 43.0400, -89.3900), ("53714", "MADISON", "WI", 43.1000, -89.3100),
    ("53717", "MADISON", "WI", 43.0700, -89.5200), ("53719", "MADISON", "WI", 43.0300, -89.5000),
    ("53202", "MILWAUKEE", "WI", 43.0450, -87.9000), ("53204", "MILWAUKEE", "WI", 43.0200, -87.9300),
    ("53207", "MILWAUKEE", "WI", 42.9800, -87.8900), ("53215", "MILWAUKEE", "WI", 42.9900, -87.9500),
    ("53186", "WAUKESHA", "WI", 43.0100, -88.2300), ("53188", "WAUKESHA", "WI", 43.0200, -88.2700),
    ("53140", "KENOSHA", "WI", 42.6200, -87.8300), ("53144", "KENOSHA", "WI", 42.6000, -87.8800),
    ("53403", "RACINE", "WI", 42.7000, -87.8000), ("53405", "RACINE", "WI", 42.7300, -87.8200),
    ("53511", "BELOIT", "WI", 42.5400, -89.0500), ("53545", "JANESVILLE", "WI", 42.7300, -89.0300),
    ("53548", "JANESVILLE", "WI", 42.6900, -89.0500), ("54401", "WAUSAU", "WI", 44.9600, -89.6600),
    ("54403", "WAUSAU", "WI", 44.9600, -89.5900), ("54481", "STEVENS POINT", "WI", 44.5200, -89.5700),
    ("54494", "WISCONSIN RAPIDS", "WI", 44.3900, -89.8200), ("54449", "MARSHFIELD", "WI", 44.6700, -90.1700),
    ("54701", "EAU CLAIRE", "WI", 44.7700, -91.4900), ("54703", "EAU CLAIRE", "WI", 44.8300, -91.5100),
    ("54601", "LA CROSSE", "WI", 43.8000, -91.2300), ("54603", "LA CROSSE", "WI", 43.8600, -91.2400),
    ("54501", "RHINELANDER", "WI", 45.6400, -89.4100), ("53095", "WEST BEND", "WI", 43.4200, -88.1800),
    ("53901", "PORTAGE", "WI", 43.5400, -89.4600), ("53916", "BEAVER DAM", "WI", 43.4600, -88.8400),
    ("54143", "MARINETTE", "WI", 45.1000, -87.6300),
    ("55401", "MINNEAPOLIS", "MN", 44.9840, -93.2690), ("55407", "MINNEAPOLIS", "MN", 44.9370, -93.2540),
    ("55101", "SAINT PAUL", "MN", 44.9510, -93.0900), ("55104", "SAINT PAUL", "MN", 44.9530, -93.1580),
    ("55901", "ROCHESTER", "MN", 44.0560, -92.4910), ("55904", "ROCHESTER", "MN", 43.9900, -92.4300),
    ("55987", "WINONA", "MN", 44.0500, -91.6700), ("56001", "MANKATO", "MN", 44.1600, -93.9900),
    ("55802", "DULUTH", "MN", 46.7800, -92.1000), ("55811", "DULUTH", "MN", 46.8200, -92.1800),
    ("61101", "ROCKFORD", "IL", 42.2900, -89.1200), ("61107", "ROCKFORD", "IL", 42.2800, -88.9800),
    ("60601", "CHICAGO", "IL", 41.8860, -87.6230), ("60614", "CHICAGO", "IL", 41.9220, -87.6530),
    ("60085", "WAUKEGAN", "IL", 42.3600, -87.8700), ("60098", "WOODSTOCK", "IL", 42.3200, -88.4500),
    ("61032", "FREEPORT", "IL", 42.3000, -89.6200), ("60115", "DEKALB", "IL", 41.9300, -88.7500),
    ("52001", "DUBUQUE", "IA", 42.5100, -90.6800), ("52002", "DUBUQUE", "IA", 42.5000, -90.7700),
    ("52101", "DECORAH", "IA", 43.3000, -91.7900), ("52402", "CEDAR RAPIDS", "IA", 42.0200, -91.6600),
    ("50701", "WATERLOO", "IA", 42.4900, -92.3400), ("52801", "DAVENPORT", "IA", 41.5200, -90.5800),
    ("49801", "IRON MOUNTAIN", "MI", 45.8200, -88.0700), ("49855", "MARQUETTE", "MI", 46.5400, -87.4000),
    ("49829", "ESCANABA", "MI", 45.7500, -87.0600), ("49938", "IRONWOOD", "MI", 46.4500, -90.1700),
    ("49858", "MENOMINEE", "MI", 45.1100, -87.6200), ("49503", "GRAND RAPIDS", "MI", 42.9600, -85.6600),
]

# One made-up word per fictional school (60 schools).
# One invented name per fictional school (60 schools). Distinctive made-up words, never a common place
# name that a real Wisconsin or Minnesota school is likely to carry.
SCHOOL_WORDS = [
    "Amberlowe", "Brindlewood", "Briarmoss", "Cindermoor", "Coppermill", "Dovecrest Hollow", "Driftmere",
    "Elderquill", "Embervale", "Fennwick Glen", "Fernhollow", "Foxmire", "Glimmerbrook", "Goldenwisp",
    "Hallowmere", "Hazelquist", "Heronmoor", "Hollyvane", "Ironbloom", "Kestrelwick", "Larkspur Ridge",
    "Lanternfield", "Lindenmoss", "Maplethorne", "Marrowdale", "Mossbury Crossing", "Nettlecombe",
    "Oakenshaw Point", "Orchardine", "Pebblecombe", "Pinewhistle", "Quarrymoor", "Quillfeather",
    "Ravenbrook Glen", "Reedmarsh", "Rookwood Hollow", "Saffronwold", "Sedgewhistle", "Silverquill",
    "Skylarke", "Sorrelwood", "Starlingvale", "Stonequist", "Tallowbrook", "Thimbleton", "Thistledown Run",
    "Tinkerdale", "Torchwood Bend", "Umberfield", "Vespergate", "Wexmoor", "Whistlecombe", "Willowquist",
    "Windlecombe", "Wrenhaven Glen", "Yarrowmere", "Zephyr Hollow", "Bramblequist", "Clovermere",
    "Dunmorrow",
]
SCHOOL_LEVELS = ["Elementary School", "Middle School", "High School"]
# Invented district names, by region, so a school's district fits where it is (see district_region).
DISTRICTS = {
    "WI-NE": ["Fenmarch Unified", "Kettlebrook Joint", "Gravenmoor Consolidated"],  # Fox Valley, Green Bay, lakeshore
    "WI-SE": ["Ashcombe Area Schools", "Larkmere Unified"],  # Milwaukee, Madison's east, the Illinois border
    "WI-W": ["Quillstone Joint", "Marrowbend Unified", "Tallowfield Consolidated"],  # central, western, northern
    "MN": ["Northmere Unified", "Cindervale Joint"],
    "IL": ["Prairiemoor Consolidated", "Oakcombe Unified"],
    "IA": ["Corndell Joint", "Elkmere Unified"],
    "MI": ["Copperwyn Consolidated", "Pinemere Joint"],
}
# Street names never use a word the clean-up abbreviates (STREET, NORTH, ...), so they stay as written.
STREET_NAMES = [
    "MEADOWLARK", "CHESTNUT", "SYCAMORE", "HAWTHORNE", "LAKESHORE", "RIVERVIEW", "PRAIRIE", "ORCHARD",
    "CENTENNIAL", "HERITAGE", "PIONEER", "SUMMIT", "HILLCREST", "COLLEGE", "ACADEMY", "FAIRGROUND",
    "BLUEBIRD", "CARDINAL", "COTTONWOOD", "EVERGREEN", "MAPLEWOOD", "WOODLAND", "GREENFIELD", "BROOKSIDE",
    "WILDFLOWER", "LINCOLNSHIRE", "SPRINGDALE", "KNOLLWOOD", "BIRCHWOOD", "TIMBERLINE",
]
STREET_TYPES = ["ST", "AVE", "RD", "DR", "BLVD", "LN", "CT"]
DIRECTIONS = ["N", "S", "E", "W"]
# How a person might spell out a postal abbreviation (formatting noise only).
SPELLED_OUT = {
    "ST": "Street", "AVE": "Avenue", "RD": "Road", "DR": "Drive", "BLVD": "Boulevard", "LN": "Lane",
    "CT": "Court", "N": "North", "S": "South", "E": "East", "W": "West",
}
RECEIVING_HOURS = ["6:30-15:30", "7:00-15:00", "7:30-14:30", "8:00-14:00"]
FIRST_DAYS = [date(2026, 8, 26), date(2026, 8, 31), date(2026, 9, 1)]
FIRST_DAY_MN = date(2026, 9, 8)  # Minnesota schools start after Labor Day
CLOSED_FROM = [date(2026, 7, 27), date(2026, 7, 28), date(2026, 7, 29), date(2026, 7, 30)]
CLOSED_TO = [date(2026, 7, 31), date(2026, 8, 4), date(2026, 8, 6), date(2026, 8, 7)]

# (sku, description, freight class, lb per pallet)
PRODUCTS = [
    ("PAP-100", "Copy and construction paper", 55, 900),
    ("NTB-150", "Spiral notebooks and binders", 60, 750),
    ("LIB-260", "Library and reading books", 65, 800),
    ("SCI-400", "Science lab kits", 70, 550),
    ("ART-220", "Art supply kits", 85, 450),
    ("FUR-310", "Student desks and chairs", 100, 300),
]
# Rate per 100 lb in the first distance band, by class; farther bands cost more.
RATE_BASE = {55: 9.5, 60: 10.5, 65: 11.5, 70: 12.5, 85: 15.0, 100: 18.0}
DISTANCE_BANDS = [(0, 150, 1.0), (150, 300, 1.3), (300, 600, 1.7), (600, 9999, 2.2)]

# Fictional carriers. KETL is blocked; DRFT's insurance ran out before the operating date.
CARRIERS = [
    # id, name, states, multiplier, min charge, fuel, liftgate?, liftgate fee, limited-access fee,
    # max lb, daily capacity, on-time share, insurance expires, blocked
    ("BADG", "Badger Freight", "WI;MN;IL;IA;MI", 1.00, 145, 0.20, "Y", 95, 75, 20000, 45, 0.94, "2027-06-30", "N"),
    ("DRFT", "Driftless Logistics", "WI;MN;IA;IL", 1.02, 150, 0.21, "Y", 92, 72, 18000, 30, 0.93, "2026-07-15", "N"),
    ("FOXV", "Fox Valley LTL", "WI;MI", 1.04, 140, 0.18, "Y", 90, 70, 15000, 30, 0.97, "2027-01-31", "N"),
    ("GLTR", "Great Lakes Transit", "WI;MN;IL;IA;MI", 1.08, 165, 0.23, "Y", 100, 85, 20000, 50, 0.96, "2027-08-31", "N"),
    ("KETL", "Kettle Moraine Freight", "WI;IL", 0.92, 135, 0.17, "Y", 80, 70, 12000, 20, 0.86, "2027-04-30", "Y"),
    ("LAKE", "Lakeshore Carriers", "WI;IL;MI", 0.98, 150, 0.19, "Y", 85, 75, 20000, 35, 0.91, "2027-05-31", "N"),
    ("NWDX", "Northwoods Express", "WI;MN;MI", 0.96, 155, 0.22, "N", 0, 80, 12000, 25, 0.88, "2027-03-31", "N"),
    ("PRAI", "Prairie Line", "WI;MN;IA;IL", 0.97, 160, 0.20, "Y", 88, 78, 15000, 40, 0.90, "2027-02-28", "N"),
]

HISTORY_START = date(2026, 4, 29)  # 90 days of history up to the day before the operating date
HISTORY_END = date(2026, 7, 27)
SHIP_DAYS = [d for d in (date(2026, 7, 29) + timedelta(days=n) for n in range(10)) if d.weekday() < 5]

KEY_COLUMNS = [
    "po_number", "planted", "expected_outcome", "expected_field", "expected_value", "expected_reason", "order_id",
]
RESPONSE_COLUMNS = ["po_number", "carrier_id", "response"]
CLEAN = "clean"
DECLINED = "CARRIER_DECLINED"  # a clean order the top carriers decline and a designated carrier accepts
# Plants with no automatic fix: the expected value is read from the booked order itself.
CHECKED_ON_THE_ORDER = {CLEAN, "SCHOOL_CLOSED", DECLINED}

# problem_files: the files that must be rejected whole, and the order files that must be read.
PROBLEM_FILES_REJECTED = ["orders_empty.csv", "orders_missing_column.csv", "orders_notes.txt"]
NOT_ORDER_FILES = {"day.json", "answer_key.csv", "carrier_responses.csv"}


# ---------------------------------------------------------------- small helpers


def canon(value: object) -> str:
    """Write a value the way the answer key does: dates as ISO, whole floats without '.0', other floats to 0.1."""
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else f"{value:.1f}"
    return "" if value is None else str(value)


def write_csv(path: Path, columns: list[str], rows: list[dict]) -> None:
    """Write rows to a CSV file with Unix line endings, so the bytes are the same on every machine."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def write_day_json(folder: Path, name: str) -> None:
    """Write a day's day.json: its name, the operating date and the start and end of the simulated day."""
    folder.mkdir(parents=True, exist_ok=True)
    data = {"name": name, "operating_date": OPERATING_DATE.isoformat(), "start": DAY_START, "end": DAY_END}
    (folder / "day.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def business_days(start: date, end: date) -> list[date]:
    """Return every Monday-to-Friday date from start to end, inclusive."""
    days, current = [], start
    while current <= end:
        if current.weekday() < 5:
            days.append(current)
        current += timedelta(days=1)
    return days


def weekdays_after(day: date, count: int) -> date:
    """Return the date `count` Monday-to-Friday days after `day` (worked out here, not with the engine's code)."""
    while count > 0:
        day += timedelta(days=1)
        if day.weekday() < 5:
            count -= 1
    return day


def weekdays_before(day: date, count: int) -> date:
    """Return the date `count` Monday-to-Friday days before `day` (worked out here, not with the engine's code)."""
    while count > 0:
        day -= timedelta(days=1)
        if day.weekday() < 5:
            count -= 1
    return day


def transit_between(start: tuple[float, float], end: tuple[float, float], settings: Settings) -> int:
    """Return transit business days between two (lat, lon) points: 1 + road miles / miles per day, rounded up."""
    lat1, lat2 = math.radians(start[0]), math.radians(end[0])
    a = (math.sin((lat2 - lat1) / 2) ** 2
         + math.cos(lat1) * math.cos(lat2) * math.sin(math.radians(end[1] - start[1]) / 2) ** 2)
    road_miles = 2 * 3958.8 * math.asin(math.sqrt(a)) * settings.road_factor  # Earth's radius in miles
    return 1 + math.ceil(road_miles / settings.transit_miles_per_day)


def transit_days(from_zip: str, to_zip: str, reference_folder: Path) -> int:
    """Return transit business days between two ZIPs, read straight from the reference files."""
    with open(Path(reference_folder) / "zip_codes.csv", newline="", encoding="utf-8") as handle:
        points = {row["zip"]: (float(row["lat"]), float(row["lon"])) for row in csv.DictReader(handle)}
    settings = load_settings(Path(reference_folder) / "settings.json")
    return transit_between(points[from_zip], points[to_zip], settings)


def tries(what: str, limit: int = 2000):
    """Yield up to `limit` attempts; if the caller never breaks out, stop with a message naming what failed."""
    yield from range(limit)
    raise RuntimeError(f"Could not make {what} in {limit} tries: the reference data may not allow it")


def district_region(state: str, lat: float, lon: float) -> str:
    """Return the region a school's district comes from: its state, with Wisconsin split in three."""
    if state != "WI":
        return state
    if lon >= -89.0:
        return "WI-NE" if lat >= 43.6 else "WI-SE"
    return "WI-W"


def zip_neighbours(zip_code: str) -> list[str]:
    """Return every ZIP one digit change or one adjacent swap away (the typos ADDR_ZIP_WRONG can undo)."""
    found = set()
    for i in range(5):
        for digit in "0123456789":
            if digit != zip_code[i]:
                found.add(zip_code[:i] + digit + zip_code[i + 1:])
    for i in range(4):
        if zip_code[i] != zip_code[i + 1]:
            found.add(zip_code[:i] + zip_code[i + 1] + zip_code[i] + zip_code[i + 2:])
    return sorted(found)


def drop_one_letter(rng: random.Random, word: str) -> str:
    """Return the word with one inner letter missing (never the first or last letter)."""
    i = rng.randint(1, len(word) - 2)
    return word[:i] + word[i + 1:]


def arrival_times(rng: random.Random, count: int, first: str, last: str) -> list[str]:
    """Return `count` sorted 'HH:MM' arrival times between first and last."""
    start = int(first[:2]) * 60 + int(first[3:])
    end = int(last[:2]) * 60 + int(last[3:])
    minutes = sorted(rng.randint(start, end) for _ in range(count))
    return [f"{m // 60:02d}:{m % 60:02d}" for m in minutes]


# ---------------------------------------------------------------- reference tables


def build_zip_rows() -> list[dict]:
    """Return the ZIP table rows, sorted by ZIP."""
    for zip_code, city, _state, _lat, _lon in ZIP_CODES:
        assert normalize_text(city) == city, f"ZIP table cities must already be clean text: {city}"
    rows = [
        {"zip": z, "city": c, "state": s, "lat": f"{lat:.4f}", "lon": f"{lon:.4f}"}
        for z, c, s, lat, lon in ZIP_CODES
    ]
    return sorted(rows, key=lambda row: row["zip"])


def build_customers(rng: random.Random) -> list[dict]:
    """Return one fictional school per word in SCHOOL_WORDS, each in a city from the ZIP table."""
    customers = []
    city_district: dict[tuple[str, str], str] = {}  # every school in one city shares that city's district
    for number, word in enumerate(SCHOOL_WORDS, start=1):
        zip_code, city, state, lat, lon = rng.choice(ZIP_CODES)
        if (city, state) not in city_district:
            city_district[(city, state)] = rng.choice(DISTRICTS[district_region(state, lat, lon)])
        first_day = FIRST_DAY_MN if state == "MN" else rng.choice(FIRST_DAYS)
        customers.append({
            "customer_id": f"C{number:03d}",
            "school_name": f"{word} {rng.choice(SCHOOL_LEVELS)}",
            "district": city_district[(city, state)],
            "first_day_of_school": first_day.isoformat(),
            "_city": city,  # kept only while building addresses
            "_state": state,
        })
    return customers


def build_ship_to(rng: random.Random, customers: list[dict]) -> list[dict]:
    """Return 1-2 known addresses per school (about 30% with no dock, about 10% with a summer closure)."""
    rows = []
    for customer in customers:
        city_zips = [z for z, c, s, _lat, _lon in ZIP_CODES if c == customer["_city"] and s == customer["_state"]]
        count = 2 if rng.random() < 0.3 else 1
        names = rng.sample(STREET_NAMES, count)
        houses = rng.sample(range(100, 9900, 10), count)
        for name, house in zip(names, houses):
            direction = f"{rng.choice(DIRECTIONS)} " if rng.random() < 0.25 else ""
            street = f"{house} {direction}{name} {rng.choice(STREET_TYPES)}"
            assert normalize_street(street) == street
            rows.append({
                "customer_id": customer["customer_id"], "street": street, "city": customer["_city"],
                "state": customer["_state"], "zip": rng.choice(city_zips), "has_dock": "Y",
                "receiving_hours": rng.choice(RECEIVING_HOURS), "closed_from": "", "closed_to": "",
            })
    for row in rng.sample(rows, round(0.3 * len(rows))):
        row["has_dock"] = "N"
    for row in rng.sample(rows, round(0.1 * len(rows))):
        row["closed_from"] = rng.choice(CLOSED_FROM).isoformat()
        row["closed_to"] = rng.choice(CLOSED_TO).isoformat()
    return rows


def build_products() -> list[dict]:
    """Return the six school-supply products."""
    return [
        {"sku": sku, "description": text, "freight_class": str(cls), "lb_per_pallet": str(lb)}
        for sku, text, cls, lb in PRODUCTS
    ]


def build_carriers() -> list[dict]:
    """Return the eight fictional carriers."""
    columns = EXPECTED_COLUMNS["carriers.csv"]
    rows = []
    for values in CARRIERS:
        row = dict(zip(columns, values))
        for name in ("rate_multiplier", "fuel_pct", "on_time_pct"):
            row[name] = f"{row[name]:.2f}"
        rows.append({k: str(v) for k, v in row.items()})
    return rows


def build_rates() -> list[dict]:
    """Return the rate table: every freight class times four distance bands."""
    rows = []
    for cls, base in sorted(RATE_BASE.items()):
        for low, high, factor in DISTANCE_BANDS:
            rows.append({"freight_class": str(cls), "miles_min": str(low), "miles_max": str(high),
                         "rate_per_cwt": f"{base * factor:.2f}"})
    return rows


def build_history(rng: random.Random, ship_to: list[dict]) -> list[dict]:
    """Return 90 days of shipped orders: every known address has some, the first address of a school the most."""
    days = business_days(HISTORY_START, HISTORY_END)
    seen_customer: set[str] = set()
    shipments = []
    for address in ship_to:
        primary = address["customer_id"] not in seen_customer
        seen_customer.add(address["customer_id"])
        count = rng.randint(6, 14) if primary else rng.randint(1, 4)
        carriers = [
            c for c in CARRIERS
            if address["state"] in c[2].split(";") and (address["has_dock"] == "Y" or c[6] == "Y")
        ]
        for _ in range(count):
            sku, _text, _cls, lb = rng.choice(PRODUCTS)
            pallets = rng.randint(1, 8)
            shipments.append({
                "customer_id": address["customer_id"], "ship_date": rng.choice(days).isoformat(),
                "street": address["street"], "city": address["city"], "state": address["state"],
                "zip": address["zip"], "sku": sku, "pallets": str(pallets),
                "weight_lb": str(round(pallets * lb * rng.uniform(0.92, 1.08))),
                "carrier_id": rng.choice(carriers)[0],
            })
    shipments.sort(key=lambda row: (row["ship_date"], row["customer_id"], row["street"], row["weight_lb"]))
    for number, row in enumerate(shipments, start=1):
        row["po_number"] = f"H{number:05d}"
    return shipments


HISTORY_COLUMNS = ["po_number", "customer_id", "ship_date", "street", "city", "state", "zip",
                   "sku", "pallets", "weight_lb", "carrier_id"]


def write_reference(rng: random.Random, folder: Path) -> None:
    """Write every reference CSV (and copy settings.json there if it is missing)."""
    folder.mkdir(parents=True, exist_ok=True)
    customers = build_customers(rng)
    ship_to = build_ship_to(rng, customers)
    write_csv(folder / "zip_codes.csv", EXPECTED_COLUMNS["zip_codes.csv"], build_zip_rows())
    write_csv(folder / "customers.csv", EXPECTED_COLUMNS["customers.csv"],
              [{k: v for k, v in c.items() if not k.startswith("_")} for c in customers])
    write_csv(folder / "ship_to.csv", EXPECTED_COLUMNS["ship_to.csv"], ship_to)
    write_csv(folder / "products.csv", EXPECTED_COLUMNS["products.csv"], build_products())
    write_csv(folder / "carriers.csv", EXPECTED_COLUMNS["carriers.csv"], build_carriers())
    write_csv(folder / "rate_table.csv", EXPECTED_COLUMNS["rate_table.csv"], build_rates())
    write_csv(folder / "order_history.csv", HISTORY_COLUMNS, build_history(rng, ship_to))
    if not (folder / "settings.json").exists():
        shutil.copyfile(SETTINGS_SOURCE, folder / "settings.json")


# ---------------------------------------------------------------- orders


@dataclass
class Draft:
    """One order being built: its true values, any text a plant typed instead, and its answer-key line."""

    customer_id: str
    school_name: str
    street: str
    city: str
    state: str
    zip: str
    sku: str
    pallets: int
    weight: int
    value: int
    ship: date
    due: date
    po: str = ""
    arrival: str = ""
    typed: dict[str, str] = field(default_factory=dict)  # column -> text that replaces the true value
    noise: list[str] = field(default_factory=list)  # formatting-noise kinds for a clean order
    planted: str = CLEAN
    outcome: str = "booked"
    expected_field: str = ""
    expected_value: str = ""
    expected_reason: str = ""
    declines: list[str] = field(default_factory=list)  # carriers that decline this PO

    def true_text(self) -> dict[str, str]:
        """Return the order as a person would type it with nothing wrong and no noise."""
        return {
            "po_number": self.po, "customer_id": self.customer_id, "school_name": self.school_name,
            "street": self.street, "city": self.city, "state": self.state, "zip": self.zip,
            "sku": self.sku, "pallets": str(self.pallets), "weight_lb": str(self.weight),
            "order_value_usd": str(self.value), "ship_date": self.ship.isoformat(),
            "due_date": self.due.isoformat(), "arrival_time": self.arrival,
        }

    def row(self) -> dict[str, str]:
        """Return the CSV row: true text, then formatting noise, then whatever the plant typed."""
        text = self.true_text()
        for kind in self.noise:
            NOISE[kind](text)
        text.update(self.typed)
        return text

    def key(self, order_id: str) -> dict[str, str]:
        """Return this order's answer-key row."""
        return {
            "po_number": self.po, "planted": self.planted, "expected_outcome": self.outcome,
            "expected_field": self.expected_field, "expected_value": self.expected_value,
            "expected_reason": self.expected_reason, "order_id": order_id,
        }


def as_order(text: dict[str, str]) -> Order:
    """Read a row of order text exactly as intake and the engine's clean-up do."""
    values = {name: parse_field(name, text.get(name, "")) for name in REQUIRED_COLUMNS}
    order = Order(**values, entered=dict(text))
    clean_order(order)
    return order


# Formatting noise: changes how the order is typed, never what it means.
def _noise_street_words(t):  # "1450 MEADOWLARK DR" -> "1450 Meadowlark Drive"
    t["street"] = " ".join(SPELLED_OUT.get(w, w.title()) for w in t["street"].split())


def _noise_street_dot(t):
    t["street"] = t["street"].title() + "."


def _noise_spaces(t):
    t["street"] = "  " + t["street"].replace(" ", "  ") + " "
    t["city"] = t["city"] + "  "


def _noise_city_case(t):
    t["city"] = t["city"].title()


def _noise_state_case(t):
    t["state"] = t["state"].lower()


def _noise_zip_plus4(t):
    t["zip"] = t["zip"] + "-" + str(1000 + int(t["zip"]) % 9000)


def _noise_sku_case(t):
    t["sku"] = t["sku"].lower()


def _noise_weight_format(t):
    t["weight_lb"] = f"{int(t['weight_lb']):,} lb"


def _noise_date_format(t):
    for name in ("ship_date", "due_date"):
        d = date.fromisoformat(t[name])
        t[name] = f"{d.month}/{d.day}/{d.year}"


def _noise_money_format(t):
    t["order_value_usd"] = f"${int(t['order_value_usd']):,}.00"


def _noise_po_spaces(t):
    t["po_number"] = f" {t['po_number']} "


NOISE = {
    "street_words": _noise_street_words, "street_dot": _noise_street_dot, "spaces": _noise_spaces,
    "city_case": _noise_city_case, "state_case": _noise_state_case, "zip_plus4": _noise_zip_plus4,
    "sku_case": _noise_sku_case, "weight_format": _noise_weight_format, "date_format": _noise_date_format,
    "money_format": _noise_money_format, "po_spaces": _noise_po_spaces,
}
# Street noise kinds rewrite the same field, so an order gets at most one of them.
STREET_NOISE = {"street_words", "street_dot", "spaces"}


class SampleMaker:
    """Builds orders against the reference data it just wrote, checking each plant with the real pricing code."""

    def __init__(self, rng: random.Random, reference_folder: Path) -> None:
        """Load the reference tables and settings the orders will be checked against."""
        self.rng = rng
        self.ref: Reference = load_reference(reference_folder)
        self.settings: Settings = load_settings(reference_folder / "settings.json")
        self.ctx = Context(ref=self.ref, settings=self.settings, today=OPERATING_DATE, existing=lambda po: None)
        self.schedule_carrier = next(c for c in self.ref.carriers if not c.blocked)
        self.addresses = [
            (self.ref.customers[cid], address)
            for cid in sorted(self.ref.ship_to)
            for address in self.ref.ship_to[cid]
        ]

    # ---------------------------------------------------------------- building blocks

    def schedule(self, draft: Draft) -> Quote:
        """Price the draft as typed with one carrier, to read its delivery schedule (transit is the same for all)."""
        return quote(as_order(draft.row()), self.schedule_carrier, self.ctx)

    def lb_per_pallet(self, sku: str) -> float:
        """Return the product list's pounds per pallet for this SKU."""
        return self.ref.products[sku].lb_per_pallet

    def pick_address(self, wanted=lambda customer, address: True):
        """Pick a random (customer, known address) pair that passes the test."""
        choices = [(c, a) for c, a in self.addresses if wanted(c, a)]
        return self.rng.choice(choices)

    def new_draft(self, wanted=lambda customer, address: True, pallets: tuple[int, int] = (1, 10),
                  spread: float = 0.09) -> Draft:
        """Return a clean order whose weight is within `spread` of expected and whose schedule works as typed."""
        customer, address = self.pick_address(wanted)
        sku = self.rng.choice(sorted(self.ref.products))
        count = self.rng.randint(*pallets)
        weight = round(count * self.lb_per_pallet(sku) * self.rng.uniform(1 - spread, 1 + spread))
        draft = Draft(
            customer_id=customer.customer_id, school_name=customer.school_name,
            street=address.street, city=address.city, state=address.state, zip=address.zip,
            sku=sku, pallets=count, weight=weight, value=self.rng.randint(5, 90) * 100,
            ship=OPERATING_DATE, due=OPERATING_DATE,
        )
        for _ in tries("a workable schedule for a clean order"):  # outside any closure, before the due date
            draft.ship = self.rng.choice(SHIP_DAYS)
            draft.due = draft.ship + timedelta(days=self.rng.randint(9, 20))
            q = self.schedule(draft)
            if q.workable and q.ship_date == draft.ship:
                return draft

    def add_noise(self, draft: Draft) -> None:
        """Give a clean order one to three kinds of formatting noise (at most one that rewrites the street)."""
        kinds = self.rng.sample(sorted(NOISE), self.rng.randint(1, 3))
        street = [k for k in kinds if k in STREET_NOISE]
        draft.noise = [k for k in kinds if k not in STREET_NOISE] + street[:1]

    def expect(self, draft: Draft, planted: str, outcome: str, field_name: str = "", value: object = "",
               reason: str = "") -> Draft:
        """Write the plant and its expected outcome onto the draft."""
        draft.planted, draft.outcome = planted, outcome
        draft.expected_field, draft.expected_value, draft.expected_reason = field_name, canon(value), reason
        return draft

    def implies_whole_pallets(self, weight: float, sku: str) -> bool:
        """Say whether a weight is (within tolerance) a whole count of 1 to ltl_max_pallets pallets."""
        count = weight / self.lb_per_pallet(sku)
        whole = round(count)
        return (1 <= whole <= self.settings.ltl_max_pallets
                and abs(count - whole) <= self.settings.pallet_round_tolerance)

    def near(self, ratio: float, target: float, share: float) -> bool:
        """Say whether a ratio is within `share` of the settings' ratio tolerance around the target."""
        return abs(ratio - target) <= target * self.settings.ratio_tolerance * share

    def is_slip_ratio(self, ratio: float) -> bool:
        """Say whether a weight ratio is anywhere near a decimal (10, 0.1) or kg (0.4536) slip, with margin."""
        return any(self.near(ratio, target, 1.5) for target in (10.0, 0.1, KG_PER_LB))

    # ---------------------------------------------------------------- weight and product plants

    def plant_weight_decimal(self, times_ten: bool) -> Draft:
        """A weight typed with the decimal point moved one place (×10 or ÷10) on a 2-9 pallet order (Ruling 12)."""
        for _ in tries("a weight_decimal plant"):
            draft = self.new_draft(pallets=(2, 9), spread=0.03)
            wrong = draft.weight * 10 if times_ten else round(draft.weight / 10)
            expected = draft.pallets * self.lb_per_pallet(draft.sku)
            target = 10.0 if times_ten else 0.1
            if self.near(wrong / expected, target, 0.5) and not self.implies_whole_pallets(wrong, draft.sku):
                break
        draft.typed["weight_lb"] = str(wrong)
        fixed = round(float(wrong) * (0.1 if times_ten else 10.0), 1)
        return self.expect(draft, "WEIGHT_DECIMAL", "booked", "weight_lb", fixed)

    def plant_weight_units(self) -> Draft:
        """A weight typed in kg on a 2-9 pallet order, never one that is also a whole pallet count (Ruling 12)."""
        for _ in tries("a weight_units plant"):
            draft = self.new_draft(pallets=(2, 9), spread=0.03)
            wrong = round(draft.weight * KG_PER_LB)
            expected = draft.pallets * self.lb_per_pallet(draft.sku)
            if self.near(wrong / expected, KG_PER_LB, 0.5) and not self.implies_whole_pallets(wrong, draft.sku):
                break
        draft.typed["weight_lb"] = str(wrong)
        return self.expect(draft, "WEIGHT_UNITS", "booked", "weight_lb", round(float(wrong) * LB_PER_KG, 1))

    def plant_weight_missing(self) -> Draft:
        """No weight typed: the engine estimates it from pallets times the product list."""
        draft = self.new_draft()
        draft.typed["weight_lb"] = ""
        return self.expect(draft, "WEIGHT_MISSING", "booked", "weight_lb",
                           float(draft.pallets * self.lb_per_pallet(draft.sku)))

    def whole_pallet_weight(self, draft: Draft, count: int) -> int:
        """Return a weight within 1.5% of `count` whole pallets of the draft's product."""
        return round(count * self.lb_per_pallet(draft.sku) * self.rng.uniform(0.985, 1.015))

    def plant_pallet_mismatch(self) -> Draft:
        """The wrong pallet count typed: the weight is a whole count of a different 2-8 pallets (Ruling 11)."""
        for _ in tries("a pallet_mismatch plant"):
            draft = self.new_draft(pallets=(2, 8))
            draft.weight = self.whole_pallet_weight(draft, draft.pallets)
            typed = self.rng.randint(1, 10)
            ratio = draft.weight / (typed * self.lb_per_pallet(draft.sku))
            if (typed != draft.pallets and abs(ratio - 1) > self.settings.weight_band + 0.05
                    and not self.is_slip_ratio(ratio) and self.implies_whole_pallets(draft.weight, draft.sku)):
                break
        draft.typed["pallets"] = str(typed)
        return self.expect(draft, "WEIGHT_PALLET_MISMATCH", "booked", "pallets", draft.pallets)

    def plant_pallets_missing(self) -> Draft:
        """No pallet count typed: the weight is a whole count of 2-9 pallets."""
        for _ in tries("a pallets_missing plant"):
            draft = self.new_draft(pallets=(2, 9))
            draft.weight = self.whole_pallet_weight(draft, draft.pallets)
            if self.implies_whole_pallets(draft.weight, draft.sku):
                break
        draft.typed["pallets"] = ""
        return self.expect(draft, "PALLETS_MISSING", "booked", "pallets", draft.pallets)

    def plant_sku_unknown(self) -> Draft:
        """The SKU typed without its dash; exactly one product looks like it and the weight fits it."""
        draft = self.new_draft()
        typed = draft.sku.replace("-", "")
        alike = [s for s in self.ref.products if similarity(typed, s) >= self.settings.sku_similarity]
        assert alike == [draft.sku], (typed, alike)
        draft.typed["sku"] = typed
        return self.expect(draft, "SKU_UNKNOWN", "booked", "sku", draft.sku)

    def plant_mismatch_unprovable(self) -> Draft:
        """Weight and pallets disagree and the weight is about half-way between pallet counts: set aside."""
        for _ in tries("a mismatch_unprovable plant"):
            draft = self.new_draft(pallets=(2, 4))
            draft.weight = round((draft.pallets + 0.5) * self.lb_per_pallet(draft.sku))
            typed = self.rng.randint(6, 10)
            ratio = draft.weight / (typed * self.lb_per_pallet(draft.sku))
            if (abs(ratio - 1) > self.settings.weight_band + 0.05 and not self.is_slip_ratio(ratio)
                    and not self.implies_whole_pallets(draft.weight, draft.sku)):
                break
        draft.typed["pallets"] = str(typed)
        return self.expect(draft, "WEIGHT_PALLET_MISMATCH", "needs_you", reason="WEIGHT_PALLET_MISMATCH")

    def plant_too_big(self) -> Draft:
        """More pallets than a shared truck takes (weight agrees with the count): set aside."""
        draft = self.new_draft(pallets=(1, 1))
        draft.sku = "FUR-310"
        draft.pallets = self.settings.ltl_max_pallets + self.rng.randint(2, 4)
        draft.weight = round(draft.pallets * self.lb_per_pallet(draft.sku) * self.rng.uniform(0.95, 1.05))
        return self.expect(draft, "TOO_BIG_FOR_LTL", "needs_you", reason="TOO_BIG_FOR_LTL")

    # ---------------------------------------------------------------- address and customer plants

    def is_real_city(self, city: str, state: str) -> bool:
        """Say whether this city and state are together anywhere in the ZIP table."""
        return any(info.city == city and info.state == state for info in self.ref.zips.values())

    def plant_city_misspelled(self) -> Draft:
        """The city typed with one letter missing; still close to the ZIP's city and not a real city."""
        for _ in tries("a city_misspelled plant"):
            draft = self.new_draft(wanted=lambda c, a: len(a.city.replace(" ", "")) >= 7)
            typo = drop_one_letter(self.rng, draft.city)
            if (similarity(typo, draft.city) >= self.settings.city_similarity + 0.03
                    and not self.is_real_city(normalize_text(typo), draft.state)):
                break
        draft.typed["city"] = typo.title()
        return self.expect(draft, "ADDR_CITY_MISSPELLED", "booked", "city", draft.city)

    def known_zips(self, customer_id: str) -> set[str]:
        """Return the ZIPs of the customer's known addresses."""
        return {a.zip for a in self.ref.ship_to[customer_id]}

    def plant_zip_wrong_fixable(self) -> Draft:
        """One ZIP digit mistyped: the typo is not a real ZIP and only the customer's own ZIP is one step from it."""
        for _ in tries("a zip_wrong_fixable plant"):
            draft = self.new_draft()
            known = self.known_zips(draft.customer_id)
            typos = [
                z for z in zip_neighbours(draft.zip)
                if z not in self.ref.zips and [k for k in sorted(known) if k in zip_neighbours(z)] == [draft.zip]
            ]
            if typos:
                break
        draft.typed["zip"] = self.rng.choice(typos)
        return self.expect(draft, "ADDR_ZIP_WRONG", "booked", "zip", draft.zip)

    def plant_zip_wrong_unfixable(self) -> Draft:
        """A ZIP typo whose only near-miss in the ZIP table is in the right city but not one of the customer's ZIPs."""
        for _ in tries("a zip_wrong_unfixable plant"):
            draft = self.new_draft()
            known = self.known_zips(draft.customer_id)
            same_city = sorted(z for z, info in self.ref.zips.items()
                               if info.city == draft.city and info.state == draft.state and z not in known)
            # A typo of another ZIP in the same city: not a real ZIP, and never one step from the customer's own.
            typos = [
                z for other in same_city for z in zip_neighbours(other)
                if z not in self.ref.zips and not set(zip_neighbours(z)) & known
            ]
            if typos:
                break
        draft.typed["zip"] = self.rng.choice(typos)
        return self.expect(draft, "ADDR_ZIP_WRONG", "needs_you", reason="ADDR_ZIP_WRONG")

    def plant_street_misspelled(self) -> Draft:
        """The street name typed with one letter missing, house number unchanged (Ruling 10)."""
        for _ in tries("a street_misspelled plant"):
            draft = self.new_draft()
            words = draft.street.split()
            longest = max(range(len(words)), key=lambda i: (len(words[i]), -i))
            typo_words = list(words)
            typo_words[longest] = drop_one_letter(self.rng, words[longest])
            typo = " ".join(typo_words)
            same_house = [a for a in self.ref.ship_to[draft.customer_id]
                          if a.zip == draft.zip and a.street.split()[0] == words[0]]
            if (len(same_house) == 1 and similarity(street_base(typo), street_base(draft.street))
                    >= self.settings.street_similarity + 0.02):
                break
        draft.typed["street"] = typo
        return self.expect(draft, "ADDR_STREET_MISSPELLED", "booked", "street", draft.street)

    def plant_missing_field(self, blank: str) -> Draft:
        """One address field left blank; the rest matches exactly one known address with past orders."""
        def unique(customer, address) -> bool:
            others = [a for a in self.ref.ship_to[customer.customer_id] if a is not address]
            return all(o.zip != address.zip for o in others)
        draft = self.new_draft(wanted=unique)
        draft.typed[blank] = ""
        return self.expect(draft, "ADDR_MISSING_FIELD", "booked", blank, getattr(draft, blank))

    def plant_customer_unknown(self) -> Draft:
        """The customer number mistyped (a letter O for a zero); the school name and ZIP point to one customer."""
        def only_match(customer, address) -> bool:
            alike = [c for c in self.ref.customers.values()
                     if similarity(customer.school_name, c.school_name) >= self.settings.name_similarity
                     and address.zip in self.known_zips(c.customer_id)]
            return [c.customer_id for c in alike] == [customer.customer_id]
        draft = self.new_draft(wanted=only_match)
        cid = draft.customer_id
        typed = cid[:2] + "O" + cid[3:] if cid[2] == "0" else cid + "X"
        assert typed not in self.ref.customers
        draft.typed["customer_id"] = typed
        return self.expect(draft, "CUSTOMER_UNKNOWN", "booked", "customer_id", draft.customer_id)

    def plant_new_destination(self) -> Draft:
        """A real address in the customer's state that is nothing like any of its known addresses: set aside."""
        draft = self.new_draft()
        houses = {a.street.split()[0] for a in self.ref.ship_to[draft.customer_id]}
        known = self.known_zips(draft.customer_id)
        zips = sorted(z for z, info in self.ref.zips.items() if info.state == draft.state and z not in known)
        draft.zip = self.rng.choice(zips)
        draft.city = self.ref.zips[draft.zip].city
        for _ in tries("an unused house number"):
            house = str(self.rng.randrange(100, 9900, 10))
            if house not in houses:
                break
        draft.street = f"{house} {self.rng.choice(STREET_NAMES)} {self.rng.choice(STREET_TYPES)}"
        draft.ship = self.rng.choice(SHIP_DAYS)
        draft.due = draft.ship + timedelta(days=14)
        return self.expect(draft, "ADDR_NEW_DESTINATION", "needs_you", reason="ADDR_NEW_DESTINATION")

    # ---------------------------------------------------------------- date and schedule plants

    def no_closure(self, customer, address) -> bool:
        """Say whether this known address has no closure."""
        return address.closed_from is None

    def plant_ship_missing(self) -> Draft:
        """No ship date typed: the company rule ships the next business day after the operating date."""
        draft = self.new_draft(wanted=self.no_closure)
        draft.typed["ship_date"] = ""
        return self.expect(draft, "SHIP_DATE_MISSING", "booked", "ship_date", self.next_ship_day())

    def next_ship_day(self) -> date:
        """Return the company rule's ship date for a missing one, worked out here and cross-checked with the engine."""
        expected = weekdays_after(OPERATING_DATE, 1)
        assert expected == next_business_day(OPERATING_DATE), "the generator and the engine disagree on dates"
        return expected

    def plant_due_missing(self) -> Draft:
        """No due date typed: the company rule counts back from the school's first day."""
        draft = self.new_draft(wanted=self.no_closure)
        first_day = self.ref.customers[draft.customer_id].first_day_of_school
        draft.typed["due_date"] = ""
        days = self.settings.due_days_before_school
        due = weekdays_before(first_day, days)  # worked out here, independently of the rule
        assert due == subtract_business_days(first_day, days), "the generator and the engine disagree on dates"
        return self.expect(draft, "DUE_DATE_MISSING", "booked", "due_date", due)

    def transit(self, draft: Draft) -> int:
        """Return the draft's transit business days from the warehouse, measured here (not with pricing.py)."""
        warehouse = self.ref.zips[self.settings.warehouse_zip]
        school = self.ref.zips[draft.zip]
        return transit_between((warehouse.lat, warehouse.lon), (school.lat, school.lon), self.settings)

    def closed_draft(self) -> tuple[Draft, date]:
        """Return an order shipped so it would arrive while its school is closed, and the first day it could arrive."""
        for _ in tries("an order that would arrive during a closure"):
            draft = self.new_draft(wanted=lambda c, a: a.closed_from is not None)
            address = self.ref.find_ship_to(draft.customer_id, draft.street, draft.zip)
            transit = self.transit(draft)
            ships = [d for d in SHIP_DAYS
                     if address.closed_from <= weekdays_after(d, transit) <= address.closed_to]
            if ships:
                break
        draft.ship = ships[0]
        draft.due = address.closed_to + timedelta(days=self.rng.randint(10, 16))
        return draft, weekdays_after(address.closed_to, 1)

    def plant_school_closed_shiftable(self) -> Draft:
        """Delivery would land in a closure, but shipping later still beats the due date: booked, shipped later."""
        draft, reopens = self.closed_draft()
        expected_ship = weekdays_before(reopens, self.transit(draft))  # arrive the day the school reopens
        q = self.schedule(draft)
        assert q.workable and q.ship_date == expected_ship, (
            f"pricing moves the ship date to {q.ship_date}, the generator expects {expected_ship}")
        return self.expect(draft, "SCHOOL_CLOSED", "booked", "ship_date", expected_ship)

    def plant_school_closed_past_due(self) -> Draft:
        """Delivery would land in a closure and the first open day is after the due date: set aside."""
        for _ in tries("a school_closed (past due) plant"):
            draft, reopens = self.closed_draft()
            draft.due = weekdays_before(reopens, 1)  # the last closed weekday: one day too early
            if draft.due >= draft.ship:
                break
        assert self.schedule(draft).problem == "SCHOOL_CLOSED"
        return self.expect(draft, "SCHOOL_CLOSED", "needs_you", reason="SCHOOL_CLOSED")

    def plant_deadline_unreachable(self) -> Draft:
        """Due the day after it ships, but transit takes longer: set aside."""
        draft = self.new_draft(wanted=self.no_closure)
        draft.ship = SHIP_DAYS[0]
        draft.due = weekdays_after(draft.ship, 1)
        assert self.transit(draft) > 1 and self.schedule(draft).problem == "DEADLINE_UNREACHABLE"
        return self.expect(draft, "DEADLINE_UNREACHABLE", "needs_you", reason="DEADLINE_UNREACHABLE")

    def plant_dates_backwards(self) -> Draft:
        """Due date typed before the ship date: set aside."""
        draft = self.new_draft()
        draft.due = draft.ship - timedelta(days=self.rng.randint(1, 3))
        return self.expect(draft, "DATES_BACKWARDS", "needs_you", reason="DATES_BACKWARDS")

    # ---------------------------------------------------------------- carrier plants

    def under_cap_carriers(self, draft: Draft) -> list[str]:
        """Return the carriers that would be offered this order, best score first, under the price cap."""
        order = as_order(draft.row())
        quotes, _excluded = eligible_quotes(order, self.ctx, MemoryCapacity())
        if not quotes:
            return []
        cap = min(q.price for q in quotes) * (1 + self.settings.price_cap_pct / 100)
        return [q.carrier_id for _score, q in score_quotes(quotes, order, self.ctx) if q.price <= cap]

    def plant_declined_then_rebooked(self) -> Draft:
        """A clean order every carrier declines except one designated carrier under the cap (not the first choice)."""
        for _ in tries("a declined_then_rebooked plant"):
            draft = self.new_draft()
            offered = self.under_cap_carriers(draft)
            if len(offered) >= 2:
                break
        designated = self.rng.choice(offered[1:])
        draft.declines = [c.carrier_id for c in self.ref.carriers if c.carrier_id != designated]
        return self.expect(draft, DECLINED, "booked", "carrier_id", designated)

    def plant_no_carrier_under_cap(self) -> Draft:
        """A clean order every carrier declines: set aside."""
        draft = self.new_draft()
        draft.declines = [c.carrier_id for c in self.ref.carriers]
        return self.expect(draft, "NO_CARRIER_UNDER_CAP", "needs_you", reason="NO_CARRIER_UNDER_CAP")


# ---------------------------------------------------------------- writing a day


def order_ids(drafts: list[Draft]) -> list[str]:
    """Return each order's store key in file order: the PO, then "<PO>#2", "<PO>#3" for later copies."""
    seen: dict[str, int] = {}
    ids = []
    for draft in drafts:
        seen[draft.po] = seen.get(draft.po, 0) + 1
        ids.append(draft.po if seen[draft.po] == 1 else f"{draft.po}#{seen[draft.po]}")
    return ids


def write_day(folder: Path, name: str, drafts: list[Draft], orders_name: str = "orders.csv",
              responses: bool = True) -> None:
    """Write a day's orders (in file order), answer key (sorted by order id), responses and day.json."""
    write_day_json(folder, name)
    write_csv(folder / orders_name, REQUIRED_COLUMNS, [d.row() for d in drafts])
    keys = [d.key(order_id) for d, order_id in zip(drafts, order_ids(drafts))]
    write_csv(folder / "answer_key.csv", KEY_COLUMNS, sorted(keys, key=lambda k: k["order_id"]))
    if responses:
        declines = sorted({(d.po, c) for d in drafts for c in d.declines})
        write_csv(folder / "carrier_responses.csv", RESPONSE_COLUMNS,
                  [{"po_number": po, "carrier_id": c, "response": "decline"} for po, c in declines])


def number_in_arrival_order(rng: random.Random, drafts: list[Draft], first_po: int, last_time: str) -> list[Draft]:
    """Shuffle the drafts, give them sorted arrival times, and number their POs in arrival order."""
    rng.shuffle(drafts)
    for draft, arrival in zip(drafts, arrival_times(rng, len(drafts), DAY_START, last_time)):
        draft.arrival = arrival
    for number, draft in enumerate(drafts, start=first_po):
        draft.po = str(number)
    return drafts


def identical_copy(draft: Draft) -> Draft:
    """Return a second, identical copy of an order (same PO, same text, same arrival): it should be dropped."""
    return replace(draft, typed=dict(draft.typed), noise=list(draft.noise), declines=[], planted="DUPLICATE_PO",
                   outcome="dropped", expected_field="", expected_value="", expected_reason="")


def conflicting_copy(rng: random.Random, maker: SampleMaker, draft: Draft) -> Draft:
    """Return a later copy of an order with the same PO but a pallet more or less (weight to match): set aside."""
    pallets = draft.pallets - 1 if draft.pallets >= maker.settings.ltl_max_pallets else draft.pallets + 1
    copy = replace(draft, typed={}, noise=[], declines=[], pallets=pallets)  # still a shared-truck order
    copy.weight = round(copy.pallets * maker.lb_per_pallet(copy.sku))
    hour, minute = int(draft.arrival[:2]), int(draft.arrival[3:]) + rng.randint(30, 90)
    copy.arrival = f"{hour + minute // 60:02d}:{minute % 60:02d}"
    return maker.expect(copy, "DUPLICATE_PO", "needs_you", reason="DUPLICATE_PO")


def insert_after(drafts: list[Draft], original: Draft, copy: Draft) -> None:
    """Put a copy into the day's list right after the last order that arrives no later than it."""
    position = max(i for i, d in enumerate(drafts) if d.arrival <= copy.arrival) + 1
    drafts.insert(max(position, drafts.index(original) + 1), copy)


def make_clean_day(rng: random.Random, maker: SampleMaker, folder: Path) -> None:
    """Write clean_day: 40 workable orders, half of them with formatting noise, no declines."""
    drafts = [maker.new_draft() for _ in range(40)]
    for i in rng.sample(range(40), 20):
        maker.add_noise(drafts[i])
    write_day(folder, "clean_day", number_in_arrival_order(rng, drafts, 4500001, "15:30"))


def make_rush_day(rng: random.Random, maker: SampleMaker, folder: Path) -> None:
    """Write summer_rush_day: 200 orders with the planted problems the task brief lists, the rest clean."""
    m = maker
    plants = (
        [m.plant_weight_decimal(times_ten=True) for _ in range(5)]
        + [m.plant_weight_decimal(times_ten=False) for _ in range(3)]
        + [m.plant_weight_units() for _ in range(3)]
        + [m.plant_weight_missing() for _ in range(4)]
        + [m.plant_pallet_mismatch() for _ in range(3)]
        + [m.plant_pallets_missing() for _ in range(3)]
        + [m.plant_city_misspelled() for _ in range(6)]
        + [m.plant_zip_wrong_fixable() for _ in range(4)]
        + [m.plant_street_misspelled() for _ in range(5)]
        + [m.plant_missing_field(blank) for blank in ("city", "state", "street")]
        + [m.plant_customer_unknown() for _ in range(2)]
        + [m.plant_sku_unknown() for _ in range(2)]
        + [m.plant_ship_missing() for _ in range(2)]
        + [m.plant_due_missing() for _ in range(2)]
        + [m.plant_school_closed_shiftable() for _ in range(2)]
        + [m.plant_new_destination() for _ in range(2)]
        + [m.plant_zip_wrong_unfixable()]
        + [m.plant_mismatch_unprovable()]
        + [m.plant_too_big()]
        + [m.plant_dates_backwards()]
        + [m.plant_school_closed_past_due()]
        + [m.plant_deadline_unreachable()]
        + [m.plant_no_carrier_under_cap()]
        + [m.plant_declined_then_rebooked() for _ in range(5)]
    )
    copies_needed = 3  # two identical copies and one with different contents
    clean = [m.new_draft() for _ in range(200 - len(plants) - copies_needed)]
    for draft in rng.sample(clean, len(clean) // 2):
        m.add_noise(draft)
    drafts = number_in_arrival_order(rng, plants + clean, 4600001, "15:45")

    originals = rng.sample([d for d in drafts if d.planted == CLEAN], 3)
    for original in originals[:2]:
        insert_after(drafts, original, identical_copy(original))
    insert_after(drafts, originals[2], conflicting_copy(rng, m, originals[2]))
    write_day(folder, "summer_rush_day", drafts)


def make_problem_files(rng: random.Random, maker: SampleMaker, folder: Path) -> None:
    """Write problem_files: three files to reject whole, one with bad cells, one with a conflicting duplicate."""
    write_day_json(folder, "problem_files")
    bad_cells = number_in_arrival_order(rng, [maker.new_draft() for _ in range(5)], 4700001, "09:00")
    weight_draft, date_draft = bad_cells[1], bad_cells[3]
    weight_draft.sku, weight_draft.pallets, weight_draft.weight = "FUR-310", 4, 1200
    weight_draft.typed["weight_lb"] = "12OO"  # letter O for zero: unreadable, so treated as missing
    maker.expect(weight_draft, "WEIGHT_MISSING", "booked", "weight_lb", float(4 * maker.lb_per_pallet("FUR-310")))
    if maker.ref.find_ship_to(date_draft.customer_id, date_draft.street, date_draft.zip).closed_from is not None:
        replacement = maker.new_draft(wanted=maker.no_closure)  # the ship date it gets must not hit a closure
        replacement.po, replacement.arrival = date_draft.po, date_draft.arrival
        bad_cells[3] = date_draft = replacement
    date_draft.typed["ship_date"] = "soon"
    maker.expect(date_draft, "SHIP_DATE_MISSING", "booked", "ship_date", maker.next_ship_day())
    write_csv(folder / "orders_bad_cells.csv", REQUIRED_COLUMNS, [d.row() for d in bad_cells])

    original = maker.new_draft()
    original.po, original.arrival = "4700011", "10:00"
    copy = conflicting_copy(rng, maker, original)
    write_csv(folder / "orders_duplicate_conflict.csv", REQUIRED_COLUMNS, [original.row(), copy.row()])

    missing = number_in_arrival_order(rng, [maker.new_draft() for _ in range(3)], 4700021, "12:00")
    no_weight = [c for c in REQUIRED_COLUMNS if c != "weight_lb"]
    write_csv(folder / "orders_missing_column.csv", no_weight,
              [{c: d.row()[c] for c in no_weight} for d in missing])
    write_csv(folder / "orders_empty.csv", REQUIRED_COLUMNS, [])
    school = rng.choice(sorted(c.school_name for c in maker.ref.customers.values()))
    (folder / "orders_notes.txt").write_text(
        f"Call {school} back about the extra desks.\nThis is a note, not an order file.\n",
        encoding="utf-8",
    )
    drafts = bad_cells + [original, copy]
    keys = [d.key(order_id) for d, order_id in zip(drafts, order_ids(drafts))]
    write_csv(folder / "answer_key.csv", KEY_COLUMNS, sorted(keys, key=lambda k: k["order_id"]))


# ---------------------------------------------------------------- the self-check: run each day through the engine


def read_day_orders(day) -> tuple[list[Order], list[str], list[str]]:
    """Read a day's orders.csv, or else every order file in its folder; return the orders, errors and rejected files."""
    if day.orders_file.exists():
        files = [day.orders_file]
    else:
        files = sorted(p for p in day.folder.iterdir() if p.is_file() and p.name not in NOT_ORDER_FILES)
    orders, errors, rejected = [], [], []
    for path in files:
        result = read_order_file(path)
        orders.extend(result.orders)
        errors.extend(result.errors)
        if result.errors:
            rejected.append(path.name)
    return orders, errors, rejected


def run_through_engine(day, reference_folder: Path, orders: list[Order]) -> Store:
    """Feed the orders to a fresh engine tick by tick, the way the headless run does, and return its store."""
    ref = load_reference(reference_folder)
    settings = load_settings(reference_folder / "settings.json")
    store = Store(MEMORY)
    clock = SimClock(day.operating_date, day.start)
    engine = Engine(ref, settings, store, FileResponses(day.responses_file), clock)
    feed = DayFeed(orders)
    for _ in tries("the end of the simulated day", 24 * 60 // settings.tick_minutes + 1):
        arrived = feed.due(clock.now())
        if arrived:
            engine.ingest(arrived)
        engine.tick()
        if feed.remaining == 0 and clock.now().time() >= day.end:
            return store
        clock.advance(settings.tick_minutes)


def describe(order: Order | None, fixes: list[dict]) -> str:
    """Describe what the engine did with an order, for a mismatch line."""
    if order is None:
        return "no such order in the store"
    made = ", ".join(f"{f['code']} {f['field']}→{canon(f['after'])}" for f in fixes) or "none"
    return f"status {order.status}, reason {order.reason_code}, carrier {order.carrier_id}, fixes: {made}"


def compare_one(store: Store, key: dict[str, str]) -> str | None:
    """Compare one answer-key row with what the engine did; return a mismatch line, or None when it matches."""
    order = store.get_order(key["order_id"])
    fixes = store.fixes(key["order_id"], include_undone=False) if order is not None else []
    planted, outcome = key["planted"], key["expected_outcome"]
    ok = order is not None
    if ok and outcome == "booked" and planted in CHECKED_ON_THE_ORDER:
        ok = order.status == BOOKED and not fixes
        if ok and key["expected_field"]:
            ok = canon(getattr(order, key["expected_field"])) == key["expected_value"]
    elif ok and outcome == "booked":
        ok = (order.status == BOOKED and [f["code"] for f in fixes] == [planted]
              and fixes[0]["field"] == key["expected_field"] and canon(fixes[0]["after"]) == key["expected_value"])
    elif ok and outcome == "needs_you":
        ok = order.status == NEEDS_YOU and order.reason_code == key["expected_reason"]
    elif ok and outcome == "dropped":
        ok = order.status == DROPPED
    elif ok:
        ok = False  # an outcome this check doesn't know
    if ok:
        return None
    wanted = f"{outcome} {key['expected_field']}={key['expected_value']} {key['expected_reason']}".strip()
    return f"{key['order_id']}: planted {planted}, expected {wanted}; got {describe(order, fixes)}"


def self_check(day_folder: Path, reference_folder: Path) -> list[str]:
    """Run a sample day through the real engine and return every way it differs from the answer key ([] = perfect)."""
    day = load_day(day_folder)
    orders, _errors, rejected = read_day_orders(day)
    with open(day.answer_key_file, newline="", encoding="utf-8") as handle:
        keys = list(csv.DictReader(handle))
    with run_through_engine(day, reference_folder, orders) as store:
        mismatches = [line for line in (compare_one(store, key) for key in keys) if line]
        keyed = {key["order_id"] for key in keys}
        for order in store.orders():
            if order.order_id not in keyed:
                mismatches.append(f"{order.order_id}: in the store but not in the answer key")
    expected_rejected = PROBLEM_FILES_REJECTED if not day.orders_file.exists() else []
    if sorted(rejected) != expected_rejected:
        mismatches.append(f"rejected files {sorted(rejected)}, expected {expected_rejected}")
    return mismatches


# ---------------------------------------------------------------- main


def main(out_root: Path = Path("data"), seed: int = 201, check: bool = True) -> None:
    """Write the reference data and the three sample days under out_root, then check each day against its key."""
    out_root = Path(out_root)
    rng = random.Random(seed)
    reference = out_root / "reference"
    write_reference(rng, reference)
    maker = SampleMaker(rng, reference)
    sample = out_root / "sample"
    make_clean_day(rng, maker, sample / "clean_day")
    make_rush_day(rng, maker, sample / "summer_rush_day")
    make_problem_files(rng, maker, sample / "problem_files")
    if not check:
        return
    problems = []
    for name in ("clean_day", "summer_rush_day", "problem_files"):
        problems += [f"{name}: {line}" for line in self_check(sample / name, reference)]
    if problems:
        raise SystemExit("Sample data does NOT match its answer keys:\n" + "\n".join(problems))
    print(f"Sample data written to {out_root} and checked: every order matches its answer key.")


if __name__ == "__main__":
    main()
