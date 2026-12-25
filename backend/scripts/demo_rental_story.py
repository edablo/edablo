#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/demo_rental_story.py -- T2396 S1: the story of Northfield Rentals.

WHAT IT IS. A pure-Python generator of twelve months (plus eight weeks ahead) of a
believable equipment-rental business, and the consistency checks that prove the
tables agree with each other. No Baserow, no network, no panel import: the seed
(S2, seed_demo_northfield.py) writes what this returns, and the test
(test_demo_rental_story.py) runs it in CI without a tenant.

WHY A STORY AND NOT RANDOM ROWS. Every number on the showcase demo has to be
explainable by another one: an invoice exists because a hire came back, a
machine is "Rented" because its hand-over has no return, the hour meter grows
hire by hire, the service is due because the meter crossed the interval. The
generator therefore SIMULATES the business machine by machine in time order and
writes rows as a side effect, instead of drawing each table on its own. The map
of what each table holds is `_t2396/APP_MAP.md` (section 2) and the story rules
are its section 6.

DETERMINISM. `build_story(today, seed)` returns the same rows for the same pair.
"today" is `DEMO_TODAY` when the films pin it, else the run day (nightly reset).
The season is read from the CALENDAR MONTH of each computed date, so the curve
sits in the right months whatever day the story is built on.

ONLY STORED FIELDS. Rows carry what the seed writes; calculated fields (Value,
Days, Net, Hour meter, Hours to next service, Open balance ...) are formulas,
lookups and rollups in Baserow. The `calc_*` helpers below are the SAME rules in
Python: the checks use them, and the seed compares them with what Baserow
computes after writing, so a formula typo cannot pass silently.

  python3 backend/scripts/demo_rental_story.py [--today 2026-10-14] [--seed 2396]
"""

import argparse
import datetime as dt
import random
import sys
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal

DAY = dt.timedelta(days=1)
VAT = 0.19
LABOUR_RATE = 68.0
HISTORY_DAYS = 365
FUTURE_DAYS = 56
DEFAULT_SEED = 2396

# ------------------------------------------------------------------ calendar --

# Target fleet utilisation per calendar month (APP_MAP 6.2).
SEASON = {1: 38, 2: 42, 3: 58, 4: 72, 5: 82, 6: 86, 7: 84, 8: 78, 9: 83, 10: 74, 11: 55, 12: 36}


def easter(year):
    """Gregorian Easter Sunday (anonymous algorithm)."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    m = (32 + 2 * e + 2 * i - h - k) % 7
    n = (a + 11 * h + 22 * m) // 451
    month, day = divmod(h + m - 7 * n + 114, 31)
    return dt.date(year, month, day + 1)


def berlin_holidays(year):
    """Public holidays in Berlin (the state's own list, incl. Women's Day)."""
    e = easter(year)
    return {
        dt.date(year, 1, 1): "New Year's Day",
        dt.date(year, 3, 8): "International Women's Day",
        e - 2 * DAY: "Good Friday",
        e + DAY: "Easter Monday",
        dt.date(year, 5, 1): "Labour Day",
        e + 39 * DAY: "Ascension Day",
        e + 50 * DAY: "Whit Monday",
        dt.date(year, 10, 3): "German Unity Day",
        dt.date(year, 12, 25): "Christmas Day",
        dt.date(year, 12, 26): "Boxing Day",
    }


_HOL = {}


def is_holiday(d):
    if d.year not in _HOL:
        _HOL[d.year] = berlin_holidays(d.year)
    return d in _HOL[d.year]


def is_yard_day(d):
    """A day the yard hands machines over or takes them back: no Sundays, no holidays."""
    return d.weekday() != 6 and not is_holiday(d)


def work_weight(d):
    """Share of a full working day a hired machine is used on day d."""
    if is_holiday(d) or d.weekday() == 6:
        return 0.0
    return 0.5 if d.weekday() == 5 else 1.0


def frost_weeks(today):
    """Two frost weeks in the January/February inside the history window."""
    start = today - HISTORY_DAYS * DAY
    for y in (start.year, start.year + 1):
        jan = dt.date(y, 1, 19)
        if start <= jan <= today:
            w1 = jan - jan.weekday() * DAY
            feb = dt.date(y, 2, 6)
            w2 = feb - feb.weekday() * DAY
            return [(w1, w1 + 6 * DAY), (w2, w2 + 6 * DAY)]
    return []


def month_key(d):
    return f"{d.year:04d}-{d.month:02d}"


# --------------------------------------------------------------- fixed data --

COMPANY = "Northfield Rentals"
DEPOT = {"name": "North yard", "address": "Gartenfelder Strasse 29, 13599 Berlin", "lat": 52.5466, "lng": 13.2389}
SOUTH_YARD = {"name": "South yard", "address": "Motzener Strasse 6, 12277 Berlin", "lat": 52.3950, "lng": 13.3800}

CATEGORIES = ["Earthmoving", "Access", "Compaction", "Concrete & tools", "Power & climate", "Attachments"]

# Usage hours per full working day of hire (APP_MAP 6.4).
USAGE = {"Earthmoving": 6.5, "Access": 4.0, "Compaction": 3.0, "Concrete & tools": 2.5, "Power & climate": 9.0}
# Hire length in days by category: (min, max).
LENGTH = {"Earthmoving": (3, 21), "Access": (3, 14), "Compaction": (2, 7), "Concrete & tools": (1, 4),
          "Power & climate": (5, 28), "Attachments": (2, 10)}

# kind: (prefix, category, daily rate, count, maker, model, interval h or 0, statutory inspection,
#        low-loader transport, photo key, heavy (crane truck))
FLEET = [
    ("Mini excavator 1.8 t", "EX", "Earthmoving", 110, 4, "Terrano", "TX18", 250, False, False, "mini-excavator", False),
    ("Crawler excavator 8 t", "EX", "Earthmoving", 290, 2, "Terrano", "TX80", 500, False, True, "crawler-excavator", False),
    ("Backhoe loader", "BL", "Earthmoving", 260, 1, "Hillmark", "BH90", 500, False, True, "backhoe-loader", False),
    ("Wheel loader", "WL", "Earthmoving", 240, 2, "Hillmark", "WL65", 500, False, True, "wheel-loader", False),
    ("Skid steer loader", "SS", "Earthmoving", 170, 2, "Hillmark", "SK30", 250, False, False, "skid-steer", False),
    ("Site dumper 3 t", "DU", "Earthmoving", 120, 2, "Terrano", "D30", 250, False, False, "site-dumper", False),
    ("Telehandler 14 m", "TH", "Access", 230, 2, "Upreach", "TH14", 500, True, True, "telehandler", False),
    ("Scissor lift 10 m", "SL", "Access", 130, 4, "Liftwell", "S10E", 250, True, False, "scissor-lift", True),
    ("Articulated boom 16 m", "AB", "Access", 280, 2, "Upreach", "AB16", 500, True, True, "boom-lift", False),
    ("Spider lift 17 m", "SP", "Access", 320, 1, "Liftwell", "SP17", 250, True, False, "spider-lift", True),
    ("Truck-mounted lift 22 m", "TL", "Access", 420, 1, "Upreach", "T22", 500, True, False, "truck-lift", False),
    ("Mast lift", "ML", "Access", 95, 2, "Liftwell", "M8", 250, True, False, "mast-lift", True),
    ("Mobile tower", "MT", "Access", 45, 2, "Liftwell", "Alu 8", 0, False, False, "mobile-tower", False),
    ("Facade scaffold set", "SC", "Access", 60, 1, "Liftwell", "F100", 0, False, False, "scaffolding", True),
    ("Plate compactor", "PC", "Compaction", 45, 3, "Groundline", "P50", 0, False, False, "plate-compactor", False),
    ("Rammer", "RM", "Compaction", 40, 2, "Groundline", "R70", 0, False, False, "rammer", False),
    ("Roller 1.5 t", "RO", "Compaction", 160, 1, "Groundline", "V15", 250, False, False, "roller", True),
    ("Concrete saw", "CS", "Concrete & tools", 75, 1, "Stonebit", "CS350", 0, False, False, "concrete-saw", False),
    ("Core drill", "CD", "Concrete & tools", 60, 1, "Stonebit", "CD250", 0, False, False, "core-drill", False),
    ("Concrete grinder", "CG", "Concrete & tools", 85, 1, "Stonebit", "G500", 0, False, False, "concrete-grinder", False),
    ("Demolition hammer", "DH", "Concrete & tools", 35, 2, "Stonebit", "H30", 0, False, False, "demolition-hammer", False),
    ("Laser level", "LL", "Concrete & tools", 30, 1, "Stonebit", "L2", 0, False, False, "laser-level", False),
    ("Generator 20 kVA", "GE", "Power & climate", 70, 2, "Voltara", "G20", 250, False, False, "generator", True),
    ("Light tower", "LT", "Power & climate", 55, 2, "Voltara", "LT9", 250, False, False, "light-tower", True),
    ("Compressor", "CO", "Power & climate", 80, 1, "Voltara", "C50", 250, False, False, "compressor", True),
    ("Dehumidifier", "DE", "Power & climate", 30, 2, "Voltara", "D90", 0, False, False, "dehumidifier", False),
    ("Oil heater", "HE", "Power & climate", 40, 1, "Voltara", "H40", 0, False, False, "oil-heater", False),
]

# Attachments: (name, rate, parent kind prefix + index (inventory number of the machine it belongs to))
ATTACHMENTS = [
    ("Bucket 30 cm", 25, "EX-001"), ("Bucket 60 cm", 30, "EX-002"), ("Ditch bucket 120 cm", 35, "EX-005"),
    ("Hydraulic breaker", 45, "EX-006"), ("Earth auger", 40, "EX-003"), ("Pallet forks (telehandler)", 30, "TH-001"),
    ("Pallet forks (skid steer)", 25, "SS-001"), ("Sweeper", 40, "SS-002"), ("Rock bucket", 35, "WL-001"),
    ("Work platform", 45, "TH-002"),
]

# (name, type, city, payment habit). Order = Pareto rank (the first books the most).
CUSTOMERS = [
    ("Riverside Construction and Assembly Company, Investments and Property Development Division, Limited Partnership",
     "Construction company", "Berlin", "On time"),
    ("Southern Roads and Bridges", "Construction company", "Potsdam", "Late"),
    ("Havelbau Construction", "Construction company", "Berlin", "On time"),
    ("Brandenburg Highways Agency", "Public sector", "Potsdam", "Very late"),
    ("Spree Civil Works", "Construction company", "Berlin", "On time"),
    ("Green Terrace Homes", "Construction company", "Berlin", "On time"),
    ("Lakeside Council", "Public sector", "Erkner", "Late"),
    ("Oakfield Groundworks", "Construction company", "Bernau", "On time"),
    ("Stonebridge Builders", "Construction company", "Berlin", "Late"),
    ("Northgate Facades", "Installer", "Berlin", "On time"),
    ("Kiefer Landscaping", "Landscaping", "Falkensee", "On time"),
    ("Eastbank Demolition", "Construction company", "Berlin", "Very late"),
    ("Westend Scaffolding", "Construction company", "Berlin", "On time"),
    ("Smith Electrical", "Installer", "Ludwigsfelde", "On time"),
    ("Müggelsee Water Board", "Public sector", "Berlin", "Late"),
    ("Topline Roofing", "Installer", "Hennigsdorf", "Late"),
    ("Cherry Paving", "Construction company", "Königs Wusterhausen", "On time"),
    ("Pinewood Timber Frames", "Construction company", "Oranienburg", "On time"),
    ("Parkside Gardens", "Landscaping", "Berlin", "Late"),
    ("Clearview Glazing", "Installer", "Berlin", "On time"),
    ("City of Werder Building Yard", "Public sector", "Werder", "Late"),
    ("Redbrick Renovations", "Construction company", "Berlin", "Very late"),
    ("Brightline Electrical Services", "Installer", "Teltow", "On time"),
    ("Aqua Plumbing and Heating", "Installer", "Berlin", "On time"),
    ("Greenway Landscapes", "Landscaping", "Kleinmachnow", "On time"),
    ("Metro Fit-Out", "Installer", "Berlin", "Late"),
    ("Hillcrest Homes", "Construction company", "Nauen", "On time"),
    ("Warmhome Heating", "Installer", "Strausberg", "Very late"),
    ("Canalside Developments", "Construction company", "Berlin", "On time"),
    ("Lindenhof School Trust", "Public sector", "Berlin", "On time"),
    ("Bluewater Pools", "Installer", "Zossen", "Late"),
    ("Sunfield Solar Installations", "Installer", "Beelitz", "On time"),
    ("Fernwood Tree Care", "Landscaping", "Berlin", "On time"),
    ("Summit Roofing", "Installer", "Berlin", "On time"),
    ("Birchwood Fencing", "Landscaping", "Strausberg", "Late"),
    ("Harbour Logistics Park", "Construction company", "Ludwigsfelde", "On time"),
    ("Orchard Road Homes", "Construction company", "Teltow", "On time"),
    ("Agnes Owen", "Private person", "Berlin", "On time"),
    ("Tom Field", "Private person", "Berlin", "On time"),
    ("Martin Gray", "Private person", "Falkensee", "On time"),
]
FRAMEWORK_CUSTOMERS = 5   # the top five have a framework contract: +5 % discount

CITY = {   # zip, lat, lng, streets
    "Berlin": ("10115", 52.5200, 13.4050, ["Friedrichstrasse", "Torstrasse", "Hauptstrasse", "Bergstrasse",
                                           "Schoenhauser Allee", "Landsberger Allee", "Seestrasse", "Kantstrasse"]),
    "Potsdam": ("14467", 52.3906, 13.0645, ["Breite Strasse", "Zeppelinstrasse"]),
    "Erkner": ("15537", 52.4204, 13.7543, ["Friedrichstrasse"]),
    "Ludwigsfelde": ("14974", 52.2967, 13.2597, ["Potsdamer Strasse", "Rathausstrasse"]),
    "Hennigsdorf": ("16761", 52.6378, 13.2036, ["Hauptstrasse"]),
    "Königs Wusterhausen": ("15711", 52.2967, 13.6265, ["Bahnhofstrasse"]),
    "Strausberg": ("15344", 52.5786, 13.8856, ["Grosse Strasse", "Landhausstrasse"]),
    "Falkensee": ("14612", 52.5583, 13.0925, ["Spandauer Strasse", "Bahnhofstrasse"]),
    "Bernau": ("16321", 52.6794, 13.5874, ["Breitscheidstrasse"]),
    "Teltow": ("14513", 52.4022, 13.2706, ["Potsdamer Strasse", "Ruhlsdorfer Strasse"]),
    "Oranienburg": ("16515", 52.7545, 13.2370, ["Bernauer Strasse"]),
    "Werder": ("14542", 52.3783, 12.9350, ["Eisenbahnstrasse"]),
    "Kleinmachnow": ("14532", 52.4072, 13.2244, ["Foerster-Funke-Allee"]),
    "Nauen": ("14641", 52.6060, 12.8760, ["Berliner Strasse"]),
    "Zossen": ("15806", 52.2167, 13.4500, ["Berliner Strasse"]),
    "Beelitz": ("14547", 52.2380, 12.9700, ["Poststrasse"]),
}

SITES = [
    ("Alexanderplatz 1, 10178 Berlin", 52.5219, 13.4132), ("Tempelhofer Damm 1, 12101 Berlin", 52.4840, 13.3860),
    ("Potsdamer Platz 1, 10785 Berlin", 52.5096, 13.3759), ("Frankfurter Allee 100, 10247 Berlin", 52.5139, 13.4750),
    ("Müllerstrasse 100, 13349 Berlin", 52.5495, 13.3530), ("Carl-Schurz-Strasse 2, 13597 Berlin", 52.5350, 13.1990),
    ("Schlossstrasse 80, 12165 Berlin", 52.4610, 13.3230), ("Breite Strasse 24, 13187 Berlin", 52.5680, 13.4060),
    ("Bahnhofstrasse 20, 12555 Berlin", 52.4560, 13.5760), ("Karl-Marx-Strasse 80, 12043 Berlin", 52.4790, 13.4390),
    ("Invalidenstrasse 50, 10557 Berlin", 52.5256, 13.3693), ("Landsberger Allee 106, 10249 Berlin", 52.5270, 13.4440),
    ("Hermannstrasse 200, 12049 Berlin", 52.4700, 13.4250), ("Sonnenallee 150, 12059 Berlin", 52.4780, 13.4480),
    ("Prenzlauer Allee 90, 10409 Berlin", 52.5420, 13.4240), ("Hauptstrasse 40, 10827 Berlin", 52.4880, 13.3510),
    ("Kurfürstendamm 200, 10719 Berlin", 52.5010, 13.3170), ("Greifswalder Strasse 150, 10409 Berlin", 52.5390, 13.4380),
    ("Adlergestell 300, 12489 Berlin", 52.4300, 13.5520), ("Heerstrasse 50, 14055 Berlin", 52.5080, 13.2560),
    ("Rhinstrasse 100, 10315 Berlin", 52.5130, 13.5130), ("Am Treptower Park 30, 12435 Berlin", 52.4920, 13.4650),
    ("Wilhelmstrasse 1, 13593 Berlin", 52.5300, 13.1950), ("Seestrasse 60, 13347 Berlin", 52.5500, 13.3480),
]

# (full name, job, yard, reports to, skills, started (years ago), shift today, portrait key)
EMPLOYEES = [
    ("Thomas Reed", "Manager", "North yard", None, [], 14, "Early", "person-01"),
    ("Emma Clarke", "Office", "North yard", "Thomas Reed", [], 6, "Early", "person-06"),
    ("Anna Lewis", "Office", "South yard", "Thomas Reed", [], 4, "Late", "person-08"),
    ("Jonas Weber", "Office", "North yard", "Thomas Reed", [], 2, "Early", "person-11"),
    ("Paul Harris", "Yard", "North yard", "Thomas Reed", ["Forklift", "Crane licence"], 9, "Early", "person-07"),
    ("Mia Novak", "Yard", "South yard", "Thomas Reed", ["Forklift", "Lift operator"], 3, "Late", "person-02"),
    ("Ryan Brooks", "Mechanic", "North yard", "Thomas Reed", ["Hydraulics", "Welding"], 11, "Early", "person-05"),
    ("Lukas Brandt", "Mechanic", "North yard", "Ryan Brooks", ["Hydraulics"], 5, "Early", "person-12"),
    ("Sofia Marin", "Mechanic", "South yard", "Ryan Brooks", ["Welding", "Lift operator"], 2, "Late", "person-04"),
    ("Daniel Kraus", "Driver", "North yard", "Paul Harris", ["Crane licence", "Forklift"], 8, "Early", "person-10"),
    ("Olivia Hart", "Driver", "North yard", "Paul Harris", ["Forklift"], 3, "Early", "person-09"),
    ("Ben Fischer", "Driver", "South yard", "Paul Harris", ["Crane licence"], 1, "Off", "person-03"),
]
OFFICE = ["Emma Clarke", "Anna Lewis", "Jonas Weber"]
YARD = ["Paul Harris", "Mia Novak"]
MECHANICS = ["Ryan Brooks", "Lukas Brandt", "Sofia Marin"]
MY_DAY_MECHANIC = "Ryan Brooks"

# plate, kind, capacity t, driver, MOT in days
VEHICLES = [
    ("B-NF 101", "Low-loader truck", 18, "Daniel Kraus", 40),
    ("B-NF 102", "Van with trailer", 3.5, "Olivia Hart", 150),
    ("B-NF 103", "Crane truck", 8, "Ben Fischer", 230),
]

# (part no., name, photo kind, unit price, fits categories, reorder level, supplier, use)
PARTS = [
    ("Oil filter, small engine", "filter", 14.5, ["Earthmoving", "Compaction", "Power & climate"], 10, "service"),
    ("Oil filter, large engine", "filter", 28.0, ["Earthmoving", "Access"], 6, "service"),
    ("Air filter, small", "filter", 19.0, ["Earthmoving", "Compaction", "Power & climate"], 8, "service"),
    ("Air filter, large", "filter", 46.0, ["Earthmoving", "Access"], 4, "service"),
    ("Fuel filter", "filter", 22.0, ["Earthmoving", "Access", "Power & climate"], 8, "service"),
    ("Hydraulic return filter", "filter", 58.0, ["Earthmoving", "Access"], 4, "service"),
    ("Cabin filter", "filter", 24.0, ["Earthmoving", "Access"], 4, "service"),
    ("Hydraulic hose 1/2 in, 1 m", "hose", 42.0, ["Earthmoving", "Access"], 6, "repair"),
    ("Hydraulic hose 3/8 in, 0.6 m", "hose", 31.0, ["Earthmoving", "Access"], 6, "repair"),
    ("Hydraulic hose 1 in, 1.5 m", "hose", 88.0, ["Earthmoving"], 3, "repair"),
    ("Hydraulic coupling set", "hose", 64.0, ["Earthmoving", "Attachments"], 3, "repair"),
    ("Bucket tooth, mini excavator", "tooth", 18.0, ["Earthmoving", "Attachments"], 12, "repair"),
    ("Bucket tooth, 8 t excavator", "tooth", 34.0, ["Earthmoving", "Attachments"], 8, "repair"),
    ("Tooth pin set", "tooth", 9.5, ["Earthmoving", "Attachments"], 12, "repair"),
    ("Cutting edge 60 cm", "tooth", 145.0, ["Attachments"], 2, "repair"),
    ("Tyre 10x16.5, skid steer", "tyre", 210.0, ["Earthmoving"], 2, "repair"),
    ("Tyre 10.0/75-15, dumper", "tyre", 185.0, ["Earthmoving"], 2, "repair"),
    ("Solid tyre, scissor lift", "tyre", 160.0, ["Access"], 2, "repair"),
    ("Track pad set", "track pads", 390.0, ["Earthmoving", "Access"], 1, "repair"),
    ("Battery 12 V 74 Ah", "battery", 115.0, ["Earthmoving", "Compaction", "Power & climate"], 3, "repair"),
    ("Battery 12 V 110 Ah", "battery", 165.0, ["Earthmoving", "Access"], 2, "repair"),
    ("Lift battery 6 V 225 Ah", "battery", 240.0, ["Access"], 4, "repair"),
    ("V-belt, plate compactor", "belt", 16.0, ["Compaction"], 6, "repair"),
    ("Alternator belt", "belt", 27.0, ["Earthmoving", "Power & climate"], 4, "service"),
    ("Drive belt, concrete saw", "belt", 21.0, ["Concrete & tools"], 3, "repair"),
    ("Cylinder seal kit, boom", "seal kit", 96.0, ["Earthmoving", "Access"], 3, "repair"),
    ("Cylinder seal kit, bucket", "seal kit", 78.0, ["Earthmoving"], 3, "repair"),
    ("Swivel seal kit", "seal kit", 135.0, ["Earthmoving"], 2, "repair"),
    ("O-ring assortment", "seal kit", 29.0, ["Earthmoving", "Access", "Compaction"], 4, "service"),
    ("LED work lamp", "lamp", 54.0, ["Earthmoving", "Access"], 4, "repair"),
    ("LED beacon", "lamp", 38.0, ["Earthmoving", "Access"], 4, "repair"),
    ("Light tower LED panel", "lamp", 320.0, ["Power & climate"], 2, "repair"),
    ("Tail light", "lamp", 22.0, ["Earthmoving", "Access"], 4, "repair"),
    ("Engine oil 10W-40, 5 l", "oil can", 34.0, ["Earthmoving", "Compaction", "Power & climate", "Access"], 12, "service"),
    ("Hydraulic oil HV46, 20 l", "oil can", 89.0, ["Earthmoving", "Access"], 6, "service"),
    ("Grease cartridge", "oil can", 6.5, ["Earthmoving", "Access", "Attachments"], 20, "service"),
    ("Gear oil 80W-90, 5 l", "oil can", 41.0, ["Earthmoving", "Access"], 4, "service"),
    ("Coolant, 5 l", "oil can", 19.0, ["Earthmoving", "Access", "Power & climate"], 6, "service"),
    ("Spark plug, compactor", "spark plug", 7.5, ["Compaction"], 10, "service"),
    ("Spark plug, generator", "spark plug", 8.5, ["Power & climate"], 10, "service"),
    ("Glow plug", "spark plug", 26.0, ["Earthmoving"], 6, "repair"),
    ("Diamond blade 350 mm", "diamond blade", 129.0, ["Concrete & tools"], 3, "repair"),
    ("Core bit 52 mm", "core bit", 95.0, ["Concrete & tools"], 2, "repair"),
    ("Grinding segment set", "grinding segments", 74.0, ["Concrete & tools"], 3, "repair"),
    ("Chisel point SDS-max", "chisel", 19.0, ["Concrete & tools"], 6, "repair"),
]
SUPPLIERS = ["Brandt Hydraulics Supply", "Lindner Parts Service", "Ostbau Spare Parts", "Kessler Filter Trade"]

FIRST = ["Grace", "Richard", "Agatha", "Luke", "Adam", "Henry", "Cameron", "Monica", "Peter", "Julia", "Marco",
         "Hannah", "Felix", "Laura", "Simon", "Clara", "Oliver", "Nina", "David", "Sarah", "Jan", "Lena", "Victor",
         "Rosa", "Erik", "Maja", "Stefan", "Ines", "Tobias", "Helen", "Karl", "Vera", "Philip", "Alice", "Martin",
         "Eva", "Robert", "Lisa", "Frank", "Carla"]
LAST = ["Wellington-Sheppard", "Smith", "Powell", "Squires", "Cherry", "Barrier", "White", "Reeve", "Hoffmann",
        "Becker", "Lange", "Schulz", "Keller", "Richter", "Wolff", "Neumann", "Krüger", "Fuchs", "Vogel", "Berger",
        "Hartmann", "Sommer", "Winter", "Brandt", "Busch", "Morgan", "Turner", "Fleming", "Hale", "Norris"]
PROSPECTS = ["Ironwood Contractors", "Lakeview Builders", "Elbe Bridge Works", "Mosaic Interiors", "Pioneer Paving",
             "Silverline Signs", "Quarry Lane Homes", "Spandau Housing Association", "Bergmann Garden Design",
             "Urban Nest Developments", "Fieldstone Masonry", "Tegel Airport Park Management", "Nordlicht Events",
             "Brook and Sons Joinery", "Kastanie Kindergarten Trust", "Vista Glass Facades", "Linden Painting",
             "Rapid Drain Services", "Heide Golf Club", "Moorland Fencing"]

CONDITION_POOL = {"clean": ["cond-clean-1", "cond-clean-2", "cond-clean-4"],
                  "meter": ["cond-meter-1", "cond-meter-2"], "fuel": ["cond-fuel-gauge"],
                  "damage": ["cond-scratch-boom", "cond-dented-bucket", "cond-cracked-light", "cond-flat-tyre",
                             "cond-mud-undercarriage"]}
# A clean photo by the machine's own fleet photo; every other machine and the
# attachments show that fleet photo itself.
CLEAN_PHOTO = {"crawler-excavator": "cond-clean-1", "scissor-lift": "cond-clean-2", "generator": "cond-clean-4"}
# (condition, inventory prefixes it can happen to, note, photo). A damage only goes to a
# machine that has the damaged part, and its photo shows what the note says.
DAMAGES = [
    ("Minor damage", {"EX", "BL", "TH", "AB", "SP", "TL"}, "Scratch on the boom, paint damaged.", "cond-scratch-boom"),
    ("Minor damage", {"EX", "BL", "WL", "SS"}, "Bucket edge dented.", "cond-dented-bucket"),
    ("Minor damage", {"EX", "BL", "WL", "SS", "DU", "TH", "AB", "LT"}, "Work light cracked.", "cond-cracked-light"),
    ("Minor damage", {"BL", "WL", "SS", "DU", "TH"}, "Front tyre flat, valve torn off.", "cond-flat-tyre"),
    ("Minor damage", {"EX"}, "Undercarriage packed with mud, track guide worn.", "cond-mud-undercarriage"),
    ("Serious damage", {"EX", "BL", "TH", "AB", "SP", "TL"}, "Boom hit an edge, deep gouge down to the steel.",
     "cond-scratch-boom"),
    ("Serious damage", {"EX"}, "Track tensioner damaged, machine pulls to the left.", "cond-mud-undercarriage"),
    ("Serious damage", {"BL", "WL", "SS", "DU", "TH"}, "Front tyre torn, rim damaged.", "cond-flat-tyre"),
    ("Serious damage", {"SL", "ML"}, "Platform control box damaged, no proportional control.", None),
]
DAMAGE_OTHER = {"Minor damage": ("Housing scraped, paint damaged.", None),
                "Serious damage": ("Frame bent after a fall, must be checked before the next hire.", None)}


def clean_photo(e):
    """The hand-over picture of the SAME kind of machine; a kind without one shows its own photo."""
    return CLEAN_PHOTO.get(e["Photo"], e["Photo"])


def damage_for(e, cond, pick):
    """(note, photo key or None) of a damage that this machine can have."""
    prefix = e["Inventory number"].split("-")[0]
    fits = [(note, photo) for c, prefixes, note, photo in DAMAGES if c == cond and prefix in prefixes]
    return fits[pick % len(fits)] if fits else DAMAGE_OTHER[cond]


# --------------------------------------------------------------- calc rules --
# The SAME rules as the Baserow formulas (APP_MAP section 2, (C) fields).


def mail_domain(name):
    """Whole words only, about 24 letters: a domain cut in the middle of a word reads as a typo."""
    out = ""
    for word in name.split(",")[0].lower().split():
        word = "".join(ch for ch in word if ch.isalnum())
        if out and (len(out) + len(word) > 24 or word in ("and", "of")):
            break
        out += word
    return out + ".example"


def calc_days(b):
    return (b["To"] - b["From"]).days + 1


def money(x):
    """Cents, half up, in decimal arithmetic -- the way Baserow's round() does it.
    Python's float round() gave 126.25 for 664.50 x 0.19 where Baserow shows 126.26."""
    return float(Decimal(x if isinstance(x, Decimal) else str(x)).quantize(Decimal("0.01"), ROUND_HALF_UP))


def _d(x):
    return Decimal(str(x))


def calc_value(b):
    return money(calc_days(b) * _d(b["Daily rate"]) * (1 - _d(b["Discount %"]) / 100))


def calc_billable(b):
    return b["Status"] in ("Out", "Returned", "Invoiced")


def calc_invoice_net(inv, bookings_by_no):
    b = bookings_by_no[inv["Booking"]]
    if inv["Kind"] == "Hire":
        return money(_d(calc_value(b)) + _d(b["Transport fee"]) + _d(inv["Other charges"]))
    return money(inv["Other charges"])


def calc_invoice_gross(inv, bookings_by_no):
    net = _d(calc_invoice_net(inv, bookings_by_no))
    return money(net + _d(money(net * _d(VAT))))


def discount_for(days, framework):
    d = 20 if days >= 15 else 10 if days >= 5 else 0
    return d + (5 if framework else 0)


def transport_fee(kind, lowloader):
    trip = 195 if lowloader else 95
    return {"Customer collects": 0, "Delivery": trip, "Delivery and pickup": 2 * trip}[kind]


# ------------------------------------------------------------------ builder --

class Story:
    """The generated tables. Each attribute is a list of row dicts in chronological
    order (the order the seed inserts them, so autonumber No. follows the dates)."""

    def __init__(self, today, seed):
        self.today = today
        self.seed = seed
        self.start = today - HISTORY_DAYS * DAY
        self.end = today + FUTURE_DAYS * DAY
        self.tables = {}

    def __getitem__(self, name):
        return self.tables[name]

    def counts(self):
        return {k: len(v) for k, v in self.tables.items()}


class _Builder:
    def __init__(self, today, seed):
        self.T = today
        self.seed = seed
        self.S = Story(today, seed)
        self.start = self.S.start
        self.end = self.S.end
        self.frost = frost_weeks(today)

    def rng(self, name):
        return random.Random(f"{self.seed}:{name}")

    # ------------------------------------------------------------- people --
    def employees(self):
        r = self.rng("employees")
        rows = []
        for i, (name, job, yard, boss, skills, years, shift, portrait) in enumerate(EMPLOYEES):
            first, last = name.split(" ", 1)
            rows.append({
                "Full name": name, "Photo": portrait, "Job": job, "Yard": yard, "Reports to": boss,
                "Phone": f"+49 30 23125 1{i:02d}", "Email": f"{first.lower()}.{last.lower()}@northfield.example",
                "Started on": dt.date(self.T.year - years, r.randint(1, 12), r.randint(1, 28)),
                "Skills": skills, "Active": True, "Shift today": shift,
            })
        rows.sort(key=lambda x: x["Started on"])
        self.S.tables["Employees"] = rows

    def customers(self):
        r = self.rng("customers")
        rows, contacts = [], []
        n = len(CUSTOMERS)
        used_names = set()
        for rank, (name, ctype, city, habit) in enumerate(CUSTOMERS):
            zip_, lat, lng, streets = CITY[city]
            street = streets[rank % len(streets)]
            num = 3 + (rank * 7) % 140
            private = ctype == "Private person"
            limit = 0 if private else max(5000, int(round(80000 * (1 - rank / n) ** 1.6 / 5000.0)) * 5000)
            rows.append({
                "Name": name, "Type": ctype,
                "Address": {"address": f"{street} {num}, {zip_} {city}",
                            "lat": round(lat + r.uniform(-0.02, 0.02), 5), "lng": round(lng + r.uniform(-0.03, 0.03), 5)},
                "City": city,
                "VAT number": "" if private else f"DE00000{1000 + rank * 37:04d}",
                "Phone": f"+49 30 23125 2{rank:02d}",
                "Email": (f"{name.split()[0].lower()}.{name.split()[-1].lower()}@mail.example" if private
                          else "office@" + mail_domain(name)),
                "Account manager": OFFICE[rank % 3],
                "Credit limit": float(limit), "Payment habit": habit, "Status": "Active",
                "Notes": "", "_rank": rank, "_framework": rank < FRAMEWORK_CUSTOMERS,
            })
            k = 1 if private else (3 if rank < 8 else 2 if rank < 25 else 1)
            roles = ["Site manager", "Buyer", "Accounts"]
            for j in range(k):
                if private:
                    full = name
                else:
                    while True:
                        full = f"{r.choice(FIRST)} {r.choice(LAST)}"
                        if full not in used_names:
                            break
                used_names.add(full)
                contacts.append({
                    "Full name": full, "Customer": name,
                    "Role": "Owner" if private else roles[j % 3],
                    "Phone": f"+49 30 23125 3{len(contacts):02d}" if len(contacts) < 100 else f"+49 30 23125 4{len(contacts) - 100:02d}",
                    "Email": (rows[-1]["Email"] if private else
                              f"{full.split()[0].lower()}.{full.split()[-1].lower().replace('ü', 'ue')}@"
                              + rows[-1]["Email"].split("@")[1]),
                    "Main contact": j == 0,
                })
        rows[0]["Notes"] = "Framework contract since 2023. Site managers order by phone; invoices go to Accounts."
        rows[3]["Notes"] = "Public tender framework. Payment 30 days, often later."
        self.S.tables["Customers"] = rows
        self.S.tables["Contacts"] = contacts

    # --------------------------------------------------------------- fleet --
    def fleet(self):
        r = self.rng("fleet")
        rows, seq = [], defaultdict(int)
        for kind, prefix, cat, rate, count, maker, model, interval, insp, lowl, photo, heavy in FLEET:
            for _ in range(count):
                seq[prefix] += 1
                inv = f"{prefix}-{seq[prefix]:03d}"
                year = self.T.year - r.randint(1, 7)
                metered = interval > 0
                meter0 = round((self.T.year - year) * r.uniform(380, 720) * USAGE[cat] / 5.0, 1) if metered else None
                rows.append({
                    "Inventory number": inv, "Name": kind, "Photo": photo, "Category": cat,
                    "Maker / Model": f"{maker} {model}", "Year built": year,
                    "Yard": "South yard" if (seq[prefix] % 3 == 0) else "North yard",
                    "State": "Available", "Daily rate": float(rate),
                    "Deposit": float(max(100, round(rate * 10 / 50.0) * 50)),
                    "Replacement value": float(round(rate * r.uniform(170, 230) / 500.0) * 500),
                    "Part of set": None, "Code": inv,
                    "Hour meter at purchase": meter0,
                    "Service interval [h]": interval or None,
                    "Needs statutory inspection": insp,
                    "_lowloader": lowl, "_heavy": heavy, "_metered": metered, "_kind": kind,
                })
        for i, (name, rate, parent) in enumerate(ATTACHMENTS):
            inv = f"AT-{i + 1:03d}"
            rows.append({
                "Inventory number": inv, "Name": name, "Photo": "att-" + name.lower().replace("(", "").replace(")", "").replace(" ", "-"),
                "Category": "Attachments", "Maker / Model": f"Northfield workshop A{i + 1}",
                "Year built": self.T.year - r.randint(1, 5), "Yard": "North yard", "State": "Available",
                "Daily rate": float(rate), "Deposit": float(rate * 10), "Replacement value": float(rate * 120),
                "Part of set": parent, "Code": inv, "Hour meter at purchase": None, "Service interval [h]": None,
                "Needs statutory inspection": False,
                "_lowloader": False, "_heavy": False, "_metered": False, "_kind": name,
            })
        self.S.tables["Equipment"] = rows
        self.eq = {e["Inventory number"]: e for e in rows}

    # ----------------------------------------------------------- the hires --
    def _target(self, cat, d):
        t = SEASON[d.month]
        if cat == "Power & climate":
            t += 35 if d.month in (11, 12, 1, 2) else -30 if d.month in (6, 7, 8) else 0
        elif cat == "Access" and 4 <= d.month <= 10:
            t += 4
        elif cat == "Concrete & tools":
            t -= 6
        return max(6, min(94, t)) / 100.0

    def _in_frost(self, d):
        return any(a <= d <= b for a, b in self.frost)

    def _valid_start(self, d, r, cat):
        """Move d to the next day the yard hands over (Saturday half volume)."""
        for _ in range(30):
            if not is_yard_day(d):
                d += DAY
                continue
            if d.weekday() == 5 and r.random() < 0.5:
                d += 2 * DAY
                continue
            if cat == "Earthmoving" and self._in_frost(d):
                d += DAY
                continue
            return d
        return d

    def _valid_end(self, start, end):
        while end > start and not is_yard_day(end):
            end -= DAY
        return end

    def _pick_customer(self, r, cat):
        weights = []
        for c in self.S["Customers"]:
            w = 1.0 / (c["_rank"] + 1) ** 0.85
            if c["Type"] == "Private person":
                w = 0.012 if cat in ("Concrete & tools", "Compaction", "Power & climate") else 0.0
            weights.append(w)
        return r.choices(self.S["Customers"], weights)[0]

    def _length(self, r, cat, cust):
        lo, hi = LENGTH[cat]
        n = r.randint(lo, hi) if r.random() < 0.55 else r.randint(lo, max(lo, (lo + hi) // 2))
        if cust["Type"] == "Public sector":
            n = int(n * 1.5)
        return max(1, min(28, n))

    def hires(self):
        """Simulate every machine through the window. Produces bookings, hand-overs and
        service orders (interval, inspection, damage, wear) in one pass per machine."""
        T = self.T
        self.bookings, self.handovers, self.service = [], [], []
        contacts_by_cust = defaultdict(list)
        for c in self.S["Contacts"]:
            contacts_by_cust[c["Customer"]].append(c["Full name"])
        self.contacts_by_cust = contacts_by_cust
        machines = [e for e in self.S["Equipment"] if e["Category"] != "Attachments"]
        self._plan_fixed(machines)
        for e in machines:
            self._simulate_machine(e)
        self._attachments()

    def _plan_fixed(self, machines):
        """Hand-written cases (APP_MAP 6.6) and statutory inspections, as fixed
        blocks the simulation has to go around."""
        T = self.T
        r = self.rng("fixed")
        self.fixed = defaultdict(list)       # inv -> list of dict(kind, start, end, block_end, ...)
        by_kind = defaultdict(list)
        for e in machines:
            by_kind[e["_kind"]].append(e["Inventory number"])
        lifts = [e for e in machines if e["Needs statutory inspection"]]
        self.expired = [by_kind["Scissor lift 10 m"][3], by_kind["Mast lift"][1]]
        # statutory inspections: one Done in the window (valid 12 months), next one Planned
        for i, e in enumerate(lifts):
            inv = e["Inventory number"]
            if inv in self.expired:
                k = self.expired.index(inv)
                done = T - (372 + 8 * k) * DAY
                nxt = T + (6 + 3 * k) * DAY
            else:
                # two lifts expire within the next 30 days (the "Inspections expiring" tile)
                off = (350, 338)[len([x for x in lifts[:i] if x["Inventory number"] not in self.expired])] \
                    if len([x for x in lifts[:i] if x["Inventory number"] not in self.expired]) < 2 \
                    else 30 + (i * 23) % 300
                done = T - off * DAY
                nxt = done + 358 * DAY
            while not is_yard_day(done):
                done -= DAY
            while not is_yard_day(nxt) or nxt == T:
                nxt += DAY
            self.fixed[inv].append({"kind": "inspection", "start": done, "end": done, "done": done})
            if nxt <= self.end:
                self.fixed[inv].append({"kind": "inspection", "start": nxt, "end": nxt, "done": None})
            if inv in self.expired:
                # no hire may run past the expiry until the new inspection is done
                self.fixed[inv].append({"kind": "block", "start": done + 365 * DAY, "end": nxt})

        def hire(inv, frm, to, **kw):
            self.fixed[inv].append(dict(kind="hire", start=frm, end=to, **kw))

        # 2 overdue returns (to = T-2, T-9), machine still out
        hire(by_kind["Skid steer loader"][1], T - 13 * DAY, T - 2 * DAY, overdue=True, block_end=T + 4 * DAY,
             note="Overdue: customer not answering. Called twice.", transport="Delivery and pickup")
        hire(by_kind["Plate compactor"][0], T - 16 * DAY, T - 9 * DAY, overdue=True, block_end=T + 4 * DAY,
             note="Overdue: customer not answering.", transport="Customer collects")
        # 1 return due today
        hire(by_kind["Mini excavator 1.8 t"][2], T - 5 * DAY, T, due_today=True, transport="Delivery and pickup")
        # 3 hand-overs today
        hire(by_kind["Crawler excavator 8 t"][0], T, T + 11 * DAY, out_today=1, transport="Delivery")
        hire(by_kind["Mini excavator 1.8 t"][3], T, T + 6 * DAY, out_today=2, transport="Delivery and pickup")
        hire(by_kind["Generator 20 kVA"][0], T, T + 9 * DAY, out_today=3, transport="Customer collects")
        # serious damage in progress, waiting for parts
        hire(by_kind["Articulated boom 16 m"][1], T - 12 * DAY, T - 4 * DAY, damage="Serious damage",
             transport="Delivery and pickup", waiting=True, block_end=T + 7 * DAY)
        # wear repair in progress today for the "My day" mechanic
        hire(by_kind["Wheel loader"][1], T - 8 * DAY, T - 1 * DAY, wear_today=True, transport="Delivery and pickup",
             block_end=T + 1 * DAY, to_invoice=True)     # came back yesterday: on the "To invoice" tab
        # expired-inspection machine with a Reserved booking "do not hand over"
        x1 = self.expired[0]
        hire(x1, T + 2 * DAY, T + 5 * DAY, note="Do not hand over: statutory inspection expired. Inspection planned first.",
             transport="Delivery and pickup", reserved_note=True)
        for inv in self.fixed:
            self.fixed[inv].sort(key=lambda f: f["start"])
        # fixed hires must not land on a day the yard is closed (T itself is allowed for them)
        for inv, fl in self.fixed.items():
            for f in fl:
                if f["kind"] == "hire" and f["start"] != T:
                    step = -DAY if f["start"] < T else DAY
                    while not is_yard_day(f["start"]):
                        f["start"] += step
                if f["kind"] == "hire" and f["end"] != T:
                    step = -DAY if f["end"] < T else DAY     # past ends move back, future ends forward
                    while not is_yard_day(f["end"]):
                        f["end"] += step

    def _simulate_machine(self, e):
        inv, cat = e["Inventory number"], e["Category"]
        r = self.rng("machine:" + inv)
        T = self.T
        fixed = list(self.fixed.get(inv, []))
        d = self.start - r.randint(0, 6) * DAY
        meter = e["Hour meter at purchase"]
        self._m = {"meter": meter, "last_service": (meter // e["Service interval [h]"]) * e["Service interval [h]"]
                   if e["_metered"] else None}
        if e["_metered"]:
            # every engine starts the window freshly serviced, so "Hours to next service"
            # always has a service to count from (the rollup over Done interval services)
            d0 = self._workday_after(self.start + r.randint(0, 12) * DAY, 0)
            self._service(e, "Interval service", d0, d0, r, meter=meter)
            self._m["last_service"] = meter
            d = d0 + DAY
        mean_len = sum(LENGTH[cat]) / 2.0
        guard = 0
        while d <= self.end and guard < 400:
            guard += 1
            d = max(d, self.start - 6 * DAY)    # an inspection before the window must not pull hires back
            if cat == "Earthmoving" and self._in_frost(d):
                d = next(b for a, b in self.frost if a <= d <= b) + DAY    # nothing goes out in frost
                continue
            u = self._target(cat, max(d, self.start))
            u = min(0.95, u * 1.14)      # measured: shifts around Sundays, holidays and fixed blocks cost ~12 %
            gap_mean = mean_len * (1 - u) / u
            gap = int(round(r.uniform(0, 2 * gap_mean)))
            start = self._valid_start(d + gap * DAY, r, cat)
            nf = fixed[0] if fixed else None
            if nf and start + 1 * DAY >= nf["start"]:
                d = self._apply_fixed(e, fixed.pop(0), r)
                continue
            if start > self.end:
                break
            cust = self._pick_customer(r, cat)
            length = self._length(r, cat, cust)
            end = start + (length - 1) * DAY
            if cat == "Earthmoving":
                for a, b in self.frost:
                    if start < a <= end:
                        end = a - 2 * DAY
            end = self._valid_end(start, end)
            if nf and end >= nf["start"] - DAY:
                end = self._valid_end(start, nf["start"] - 2 * DAY)
                if end < start or end >= nf["start"]:
                    d = self._apply_fixed(e, fixed.pop(0), r)
                    continue
            if start <= T <= end and start != T and end != T:
                pass
            if start > T:
                # the further ahead, the fewer hires are booked yet
                if r.random() > 1 - 0.7 * (start - T).days / FUTURE_DAYS:
                    d = start + length * DAY
                    continue
            d = self._emit_hire(e, start, end, cust, r) + DAY
        while fixed:
            self._apply_fixed(e, fixed.pop(0), r)

    def _apply_fixed(self, e, f, r):
        if f["kind"] == "inspection":
            self._service(e, "Statutory inspection", f["start"], f["done"], r)
            return f["end"] + DAY
        if f["kind"] == "block":
            return f["end"] + DAY
        cust = self._pick_customer(r, e["Category"])
        if e["Category"] in ("Earthmoving", "Access") and cust["Type"] == "Private person":
            cust = self.S["Customers"][1]
        end = self._emit_hire(e, f["start"], f["end"], cust, r, fixed=f)
        return max(end, f.get("block_end") or end) + DAY

    def _emit_hire(self, e, start, end, cust, r, fixed=None):
        """Write one booking (+ hand-over, + services after the return). Returns the
        last day the machine is busy."""
        T = self.T
        fixed = fixed or {}
        lead = r.randint(1, 21)
        booked = min(start - lead * DAY, T - r.randint(0, 2) * DAY)
        if booked > start:
            booked = start
        days = (end - start).days + 1
        rate = e["Daily rate"]
        if booked < dt.date(T.year, 1, 1) and e["Category"] != "Attachments":
            rate = float(round(rate / 1.04))      # prices went up 4 % on 1 January
        if fixed.get("transport"):
            transport = fixed["transport"]
        elif e["_kind"] == "Truck-mounted lift 22 m":
            transport = "Customer collects"       # it drives itself
        elif e["Category"] == "Concrete & tools":
            transport = r.choices(["Customer collects", "Delivery"], [0.85, 0.15])[0]
        else:
            transport = r.choices(["Customer collects", "Delivery", "Delivery and pickup"], [0.42, 0.2, 0.38])[0]
        if transport != "Customer collects" and cust["Type"] == "Private person":
            transport = "Customer collects"
        if not fixed and T in (start, end):
            # today's trucks are the hand-written ones (3 stops, 2 drivers); other
            # hires going out or coming back today are collected by the customer
            transport = "Customer collects"
        if start > T:
            status = "Reserved"
        elif fixed.get("overdue") or end >= T:
            status = "Out"
        else:
            status = "Returned"   # Invoiced is decided by invoices() from the issue date
        b = {
            "Number": None, "Customer": cust["Name"], "Ordered by": r.choice(self.contacts_by_cust[cust["Name"]]),
            "Equipment": e["Inventory number"], "Booked on": booked, "From": start, "To": end,
            "Daily rate": rate, "Discount %": discount_for(days, cust["_framework"]),
            "Transport": transport, "Transport fee": float(transport_fee(transport, e["_lowloader"])),
            "Status": status, "Adviser": cust["Account manager"],
            "Site address": None if transport == "Customer collects" else self._site(cust, r),
            "Notes": fixed.get("note", ""),
            "_fixed": fixed, "_cat": e["Category"],
        }
        self.bookings.append(b)
        busy_until = end
        if status == "Reserved":
            return busy_until
        h = self._handover(e, b, r)
        if h.get("Returned on"):
            busy_until = self._after_return(e, b, h, r)
        return busy_until

    def _site(self, cust, r):
        i = (cust["_rank"] * 5 + r.randint(0, 3)) % len(SITES)
        a, lat, lng = SITES[i]
        return {"address": a, "lat": lat, "lng": lng}

    def _usage(self, e, start, end, r):
        if not e["_metered"]:
            return None
        days, d = 0.0, start
        while d <= end:
            days += work_weight(d)
            d += DAY
        return round(days * USAGE[e["Category"]] * r.uniform(0.7, 1.15), 1)

    def _handover(self, e, b, r):
        T = self.T
        fx = b["_fixed"]
        out_h = r.randint(7, 9) if b["From"].weekday() < 5 else r.randint(8, 10)
        if fx.get("out_today"):
            out_h = 6 + fx["out_today"]
        handed = dt.datetime.combine(b["From"], dt.time(out_h, r.choice([0, 10, 20, 30, 40, 50])))
        by = r.choice(YARD)
        r.randrange(4)      # unused draw: dropping it would reshuffle the whole history behind it
        h = {
            "Document": None, "Booking": None, "_booking": b,
            "Handed over on": handed,
            "Handed over by": by,
            "Hours out": None, "Fuel out": "Full" if e["_metered"] else None,
            "Photos out": [clean_photo(e)] + ([r.choice(CONDITION_POOL["meter"])] if e["_metered"] else []),
            "Returned on": None, "Taken back by": None, "Hours in": None, "Fuel in": None, "Photos in": [],
            "Condition on return": None, "Damage notes": "", "Customer signature": f"sig-{len(self.handovers) % 6 + 1}",
        }
        if e["_metered"]:
            h["Hours out"] = round(self._m["meter"] + r.choice([0.0, 0.1, 0.2, 0.3, 0.5]), 1)
            self._m["meter"] = h["Hours out"]
        self.handovers.append(h)
        b["_handover"] = h
        if b["Status"] == "Out":
            return h
        # returned
        h["Returned on"] = dt.datetime.combine(b["To"], dt.time(r.randint(15, 17), r.choice([0, 15, 30, 45])))
        h["Taken back by"] = r.choice(YARD)
        if e["_metered"]:
            used = self._usage(e, b["From"], b["To"], r)
            h["Hours in"] = round(h["Hours out"] + used, 1)
            self._m["meter"] = h["Hours in"]
            h["Fuel in"] = r.choices(["Full", "3/4", "1/2"], [0.6, 0.28, 0.12])[0]
        roll = r.random()
        if fx.get("damage"):
            cond = fx["damage"]
        elif fx.get("wear_today"):
            cond = "No remarks"
        elif roll < 0.01:
            cond = "Serious damage"
        elif roll < 0.05:
            cond = "Minor damage"
        else:
            cond = "No remarks"
        h["Condition on return"] = cond
        if cond != "No remarks":
            h["Damage notes"], photo = damage_for(e, cond, r.randrange(5))
            h["Photos in"] = [photo] if photo else []
            r.randrange(4 if cond == "Minor damage" else 3)     # unused draws, as above
        else:
            r.randrange(4)
            if e["_metered"]:
                r.randrange(1)
            # the gauge photo shows a full tank, so only a full return carries it
            h["Photos in"] = [clean_photo(e)] + (CONDITION_POOL["fuel"] if h["Fuel in"] == "Full" else [])
        return h

    def _after_return(self, e, b, h, r):
        """Damage / wear repairs and interval service after a return. Returns the last
        day the machine is busy."""
        T = self.T
        busy = b["To"]
        fx = b["_fixed"]
        day1 = b["To"] + DAY
        cond = h["Condition on return"]
        if cond != "No remarks":
            n = r.randint(1, 2) if cond == "Minor damage" else r.randint(3, 8)
            done = self._workday_after(day1, n - 1)
            status = None
            if fx.get("waiting"):
                done, status = T + 6 * DAY, "Waiting for parts"
            so = self._service(e, "Damage repair", day1, done, r, origin=h,
                               charge=(r.random() < (0.5 if cond == "Minor damage" else 0.8)) or bool(fx.get("waiting")),
                               status=status, description=h["Damage notes"])
            busy = max(busy, so["_done"])
        elif fx.get("wear_today"):
            so = self._service(e, "Wear repair", T, T + DAY, r, status="In progress", mechanic=MY_DAY_MECHANIC,
                               description="Bucket linkage worn, bushings to replace.")
            busy = max(busy, so["_done"])
        elif r.random() < 0.015:
            done = self._workday_after(day1, r.randint(0, 1))
            so = self._service(e, "Wear repair", day1, done, r, description="Worn parts replaced after hire.")
            busy = max(busy, so["_done"])
        if e["_metered"] and h["Hours in"] is not None:
            due = self._m["last_service"] + e["Service interval [h]"]
            if h["Hours in"] >= due - 5:
                planned = max(day1, busy + DAY) if busy > b["To"] else day1
                done = self._workday_after(planned, r.randint(0, 2))
                so = self._service(e, "Interval service", planned, done, r, meter=h["Hours in"])
                self._m["last_service"] = h["Hours in"]
                busy = max(busy, so["_done"])
        return busy

    def _workday_after(self, d, n):
        while not is_yard_day(d):
            d += DAY
        for _ in range(n):
            d += DAY
            while not is_yard_day(d):
                d += DAY
        return d

    def _service(self, e, kind, planned, done, r, origin=None, charge=False, status=None, meter=None,
                 mechanic=None, description=""):
        T = self.T
        if status is None:
            if done is not None and done < T:
                status = "Done"
            elif planned <= T:
                status = "In progress"
            else:
                status = "Planned"
        so = {
            "Order": None, "Equipment": e["Inventory number"], "Kind": kind,
            "Origin handover": origin, "Planned date": planned,
            "Done on": done if status == "Done" else None,
            "Hour meter": meter if (meter is not None and status == "Done") else (
                self._m["meter"] if (e["_metered"] and status == "Done" and kind != "Interval service") else None),
            "Mechanic": mechanic or r.choice(MECHANICS),
            "Status": status, "Charge the customer": bool(charge) if kind == "Damage repair" else False,
            "Description": description or {
                "Interval service": f"{e['Service interval [h]']} h service: oil, filters, greasing, check list.",
                "Statutory inspection": "Annual statutory inspection of the lifting equipment.",
            }.get(kind, ""),
            "Photos": [origin["Photos in"][0]] if origin and origin.get("Photos in") else [],
            "_done": done or planned, "_e": e,
        }
        if kind == "Interval service" and status == "Done":
            so["Hour meter"] = meter
        self.service.append(so)
        return so

    def _attachments(self):
        """Attachments go out with their machine about a third of the time."""
        T = self.T
        r = self.rng("attachments")
        busy = defaultdict(list)
        for e in self.S["Equipment"]:
            if e["Category"] != "Attachments":
                continue
            parent = e["Part of set"]
            for b in [x for x in self.bookings if x["Equipment"] == parent]:
                if b["_fixed"] or r.random() > 0.33:
                    continue
                if any(not (b["To"] < s or b["From"] > t) for s, t in busy[e["Inventory number"]]):
                    continue
                busy[e["Inventory number"]].append((b["From"], b["To"]))
                cust = next(c for c in self.S["Customers"] if c["Name"] == b["Customer"])
                a = dict(b)
                a.update({"Equipment": e["Inventory number"], "Daily rate": e["Daily rate"] if b["Booked on"] >= dt.date(T.year, 1, 1)
                          else float(round(e["Daily rate"] / 1.04)),
                          "Transport fee": 0.0, "Notes": f"With {parent}.", "_cat": "Attachments", "_fixed": {},
                          "Discount %": discount_for(calc_days(b), cust["_framework"])})
                self.bookings.append(a)
                if a["Status"] != "Reserved":
                    h = dict(b["_handover"])
                    h.update({"_booking": a, "Hours out": None, "Hours in": None, "Fuel out": None, "Fuel in": None,
                              "Condition on return": "No remarks" if h.get("Returned on") else None,
                              "Damage notes": "", "Photos in": [clean_photo(e)] if h.get("Returned on") else [],
                              "Photos out": [clean_photo(e)]})
                    a["_handover"] = h
                    self.handovers.append(h)

    # ------------------------------------------------------ post-processing --
    def conflicts_and_cancellations(self):
        T = self.T
        r = self.rng("conflicts")
        self.conflicts = []
        for off in (3, 10):
            day = self._workday_after(T + off * DAY, 0)     # never a Sunday or holiday
            cands = [b for b in self.bookings if b["Status"] == "Reserved" and b["From"] <= day <= b["To"]
                     and b["_cat"] in ("Earthmoving", "Access") and not b["_fixed"]]
            if not cands:
                cands = [b for b in self.bookings if b["Status"] == "Reserved" and b["From"] <= day <= b["To"]
                         and b["_cat"] != "Attachments" and not b["_fixed"]]
            if not cands:
                cands = [self._reserve_free(day, r)]
            cands.sort(key=lambda b: (b["Equipment"], b["From"]))
            orig = cands[(len(cands) * 3) // 7]
            cust = [c for c in self.S["Customers"] if c["Name"] != orig["Customer"] and c["Type"] != "Private person"][off]
            # the double booking overlaps ITS original only, never the next hire of the machine
            end = min(day + r.randint(2, 4) * DAY, orig["To"])
            while not is_yard_day(end) and end > day:
                end -= DAY
            dup = dict(orig)
            dup.update({"Customer": cust["Name"], "Ordered by": self.contacts_by_cust[cust["Name"]][0],
                        "From": day, "To": end, "Booked on": T - DAY, "Adviser": cust["Account manager"],
                        "Discount %": discount_for((end - day).days + 1, cust["_framework"]),
                        "Notes": "CONFLICT: machine already reserved for another customer. Swap to a free machine.",
                        "_fixed": {"conflict": True}})
            orig["Notes"] = "CONFLICT: a second booking overlaps this one."
            self.bookings.append(dup)
            self.conflicts.append((orig, dup))
        # about 6 % cancelled, spread over time
        live = [b for b in self.bookings if b["_cat"] != "Attachments"]
        n = int(len(live) * 0.064)
        for i in range(n):
            src = live[(i * 7919) % len(live)]
            cust = self._pick_customer(r, src["_cat"])
            shift = r.randint(3, 20)
            frm = src["From"] + shift * DAY
            to = src["To"] + shift * DAY
            if frm > self.end:
                continue
            booked = min(frm - r.randint(2, 14) * DAY, T)
            self.bookings.append(dict(src, **{
                "Customer": cust["Name"], "Ordered by": r.choice(self.contacts_by_cust[cust["Name"]]),
                "From": frm, "To": to, "Booked on": booked, "Status": "Cancelled",
                "Discount %": discount_for((to - frm).days + 1, cust["_framework"]),
                "Notes": r.choice(["Customer postponed the job.", "Cancelled by phone: site not ready.",
                                   "Took a smaller machine instead.", "Weather: job moved to next season."]),
                "Adviser": cust["Account manager"], "_fixed": {"cancelled": True}}))

    def _reserve_free(self, day, r):
        """A plain Reserved booking on a machine that is free around `day` (the base of a
        deliberate double booking when the calendar happens to have none to collide with)."""
        for e in self.S["Equipment"]:
            if e["Category"] not in ("Earthmoving", "Access") or e["Needs statutory inspection"]:
                continue
            inv = e["Inventory number"]
            span = (day - 2 * DAY, day + 6 * DAY)
            if any(b["Equipment"] == inv and b["Status"] != "Cancelled" and not (b["To"] < span[0] or b["From"] > span[1])
                   for b in self.bookings):
                continue
            if any(sv["Equipment"] == inv and sv["Planned date"] <= span[1] and sv["_done"] >= span[0]
                   for sv in self.service):
                continue
            cust = self._pick_customer(r, e["Category"])
            if cust["Type"] == "Private person":
                cust = self.S["Customers"][2]
            end = self._workday_after(day + 3 * DAY, 0)
            self._emit_hire(e, day, end, cust, r)
            return self.bookings[-1]
        raise RuntimeError(f"no free machine around {day} for the double booking")

    def invoices(self):
        """Hire invoices for returned hires issued before today, damage charges, payments."""
        T = self.T
        r = self.rng("invoices")
        cust_by = {c["Name"]: c for c in self.S["Customers"]}
        inv = []
        for b in self.bookings:
            h = b.get("_handover")
            if b["Status"] != "Returned" or not h or b["_fixed"].get("to_invoice"):
                continue
            issued = self._workday_after(b["To"], r.randint(0, 2))
            if issued >= T:
                continue
            b["Status"] = "Invoiced"
            other = 0.0
            if h.get("Fuel in") == "3/4":
                other = 25.0
            elif h.get("Fuel in") == "1/2":
                other = 45.0
            inv.append({"Booking": b, "Kind": "Hire", "Issued on": issued, "Other charges": other})
        for so in self.service:
            if so["Kind"] == "Damage repair" and so["Charge the customer"] and so["Status"] == "Done":
                issued = self._workday_after(so["Done on"] + DAY, 0)
                if issued >= T:
                    continue
                so["_charge_invoice"] = True
                inv.append({"Booking": so["Origin handover"]["_booking"], "Kind": "Damage charge",
                            "Issued on": issued, "Other charges": None, "_so": so})
        for i in inv:
            c = cust_by[i["Booking"]["Customer"]]
            i["Payment due"] = i["Issued on"] + (30 if c["Type"] == "Public sector" else 14) * DAY
            if c["Type"] == "Private person":
                paid = i["Issued on"]
            else:
                off = {"On time": r.randint(-10, 2), "Late": r.randint(5, 25), "Very late": r.randint(20, 60)}[c["Payment habit"]]
                paid = max(i["Issued on"] + DAY, i["Payment due"] + off * DAY)
                while paid.weekday() >= 5 or is_holiday(paid):
                    paid += DAY
            i["Paid on"] = paid if paid <= T else None
        inv.sort(key=lambda i: (i["Issued on"], i["Booking"]["From"], i["Booking"]["Equipment"], i["Kind"]))
        self.invoice_list = inv

    def numbering(self):
        """Human numbers per year, chronological, and the final row order of every table."""
        T = self.T

        def number(rows, prefix, datekey, field):
            seq = defaultdict(int)
            for x in rows:
                y = datekey(x).year
                seq[y] += 1
                x[field] = f"{prefix}-{y}-{seq[y]:04d}"

        bk = sorted(self.bookings, key=lambda b: (b["Booked on"], b["From"], b["Equipment"], b["Status"]))
        number(bk, "BK", lambda b: b["Booked on"], "Number")
        for b in bk:
            b["Days"] = calc_days(b)
        ho = sorted(self.handovers, key=lambda h: (h["Handed over on"], h["_booking"]["Equipment"]))
        number(ho, "HO", lambda h: h["Handed over on"], "Document")
        for h in ho:
            h["Booking"] = h["_booking"]["Number"]
        so = sorted(self.service, key=lambda s: (s["Planned date"], s["Equipment"], s["Kind"]))
        number(so, "SO", lambda s: s["Planned date"], "Order")
        number(self.invoice_list, "INV", lambda i: i["Issued on"], "Number")
        self.S.tables["Bookings"] = bk
        self.S.tables["Handovers"] = ho
        self.S.tables["Service orders"] = so

    def service_work_and_parts(self):
        T = self.T
        r = self.rng("workshop")
        work, used = [], []
        parts_by_use = defaultdict(list)
        for i, p in enumerate(PARTS):
            parts_by_use[p[5]].append((f"P-{i + 1:03d}", p))
        for so in self.S["Service orders"]:
            e = so["_e"]
            if so["Status"] == "Planned":
                continue
            kind = so["Kind"]
            hours = {"Interval service": (2, 4) if e["Service interval [h]"] == 250 else (4, 7),
                     "Statutory inspection": (1.5, 3), "Wear repair": (2, 4)}.get(kind)
            if kind == "Damage repair":
                hours = (2, 5) if (so["Origin handover"] or {}).get("Condition on return") == "Minor damage" else (8, 18)
            total = r.uniform(*hours)
            n = r.randint(2, 4) if total > 3 else 2
            day = so["Planned date"]
            last_day = so["Done on"] or min(so["_done"], T)
            if so is self._my_day_order():
                continue
            spans = []
            for k in range(n):
                spans.append(total / n * r.uniform(0.8, 1.2))
            clock = dt.datetime.combine(day, dt.time(7, 30))
            for k, hrs in enumerate(spans):
                if clock.hour >= 15 and day < last_day:
                    day = self._workday_after(day + DAY, 0)
                    if day > last_day:
                        day = last_day
                    clock = dt.datetime.combine(day, dt.time(7, 30))
                if day >= T and so["Status"] != "Done":
                    break
                start = clock
                end = start + dt.timedelta(minutes=int(round(hrs * 60 / 5.0)) * 5)
                work.append({"Service order": so, "Mechanic": so["Mechanic"], "Start": start, "End": end,
                             "Kind": ["Diagnosis", "Repair", "Repair", "Test"][min(k, 3)] if k < n - 1 or n == 1
                             else "Test", "Note": ""})
                clock = end + dt.timedelta(minutes=r.choice([15, 20, 30, 45]))
            # parts
            pool = []
            if kind == "Interval service":
                pool = [p for p in parts_by_use["service"] if e["Category"] in p[1][3]]
                k = r.randint(2, 5)
            elif kind in ("Damage repair", "Wear repair"):
                pool = [p for p in parts_by_use["repair"] if e["Category"] in p[1][3]] or parts_by_use["repair"]
                k = r.randint(1, 3)
            else:
                k = 0
            for pn, p in r.sample(pool, min(k, len(pool))):
                qty = r.randint(1, 4) if p[1] == "oil can" else r.randint(1, 2)
                used.append({"Line": f"{so['Order']} / {pn}", "Service order": so["Order"], "Part": pn, "Qty": qty,
                             "_price": p[2], "_date": so["Done on"] or so["Planned date"]})
        # today: 2 finished entries and 1 running for the My-day mechanic
        mo = self._my_day_order()
        if mo is not None:
            base = dt.datetime.combine(T, dt.time(7, 30))
            for s, e_, kind in ((base, base + dt.timedelta(minutes=100), "Diagnosis"),
                                (base + dt.timedelta(minutes=115), base + dt.timedelta(minutes=250), "Repair"),
                                (base + dt.timedelta(minutes=300), None, "Repair")):
                work.append({"Service order": mo, "Mechanic": MY_DAY_MECHANIC, "Start": s, "End": e_, "Kind": kind,
                             "Note": "Pressure test after the repair." if e_ is None else ""})
        work.sort(key=lambda w: w["Start"])
        seq = defaultdict(int)
        for w in work:
            y = w["Start"].year
            seq[y] += 1
            w["Job no."] = f"SW-{y}-{seq[y]:04d}"
            w["Duration"] = None if w["End"] is None else int((w["End"] - w["Start"]).total_seconds())
            w["Service order"] = w["Service order"]["Order"]
        used.sort(key=lambda u: (u["_date"], u["Line"]))
        totals = defaultdict(int)
        for u in used:
            totals[u["Part"]] += u["Qty"]
        parts = []
        for i, (name, photo, price, fits, reorder, use) in enumerate(PARTS):
            pn = f"P-{i + 1:03d}"
            low = i in (7, 20, 31)    # three parts below the reorder level
            stock = max(0, reorder - r.randint(0, 2)) if low else reorder + r.randint(2, 18)
            parts.append({"Part no.": pn, "Name": name, "Photo": "part-" + photo.replace(" ", "-"),
                          "Fits category": fits, "Unit price": price, "In stock": stock,
                          "Reorder level": reorder, "Supplier": SUPPLIERS[i % len(SUPPLIERS)],
                          "_start_stock": stock + totals[pn]})
        self.S.tables["Service work"] = work
        self.S.tables["Parts"] = parts
        self.S.tables["Parts used"] = used

    def _my_day_order(self):
        for so in self.service:
            if so["Kind"] == "Wear repair" and so["Status"] == "In progress" and so["Mechanic"] == MY_DAY_MECHANIC \
                    and so["Planned date"] == self.T:
                return so
        return None

    def finish_invoices(self):
        """Damage charges need the repair cost; then the hand-written overdue pair and numbers."""
        T = self.T
        parts_price = {p["Part no."]: p["Unit price"] for p in self.S["Parts"]}
        cost = defaultdict(float)
        for u in self.S["Parts used"]:
            cost[u["Service order"]] += u["Qty"] * parts_price[u["Part"]]
        for w in self.S["Service work"]:
            if w["Duration"]:
                cost[w["Service order"]] += w["Duration"] / 3600.0 * LABOUR_RATE
        for i in self.invoice_list:
            if i["Kind"] == "Damage charge":
                i["Other charges"] = float(round(max(80.0, cost[i["_so"]["Order"]] * 1.25)))
        # the largest customer has two invoices more than 30 days overdue
        top = self.S["Customers"][0]["Name"]
        mine = [i for i in self.invoice_list if i["Booking"]["Customer"] == top and i["Kind"] == "Hire"
                and T - 75 * DAY <= i["Payment due"] <= T - 31 * DAY]
        mine.sort(key=lambda i: i["Payment due"])
        for i in mine[-2:]:
            i["Paid on"] = None
            i["_forced_overdue"] = True
        rows = []
        for i in self.invoice_list:
            status = "Paid" if i["Paid on"] else ("Overdue" if i["Payment due"] < T else "Issued")
            rows.append({"Number": i["Number"], "Booking": i["Booking"]["Number"], "Kind": i["Kind"],
                         "Issued on": i["Issued on"], "Payment due": i["Payment due"],
                         "Other charges": i["Other charges"], "Paid on": i["Paid on"], "Status": status,
                         "_customer": i["Booking"]["Customer"]})
        self.S.tables["Invoices"] = rows

    def customer_status(self):
        T = self.T
        bk = {b["Number"]: b for b in self.S["Bookings"]}
        openb = defaultdict(float)
        for i in self.S["Invoices"]:
            if not i["Paid on"]:
                openb[i["_customer"]] += calc_invoice_gross(i, bk)
        custs = self.S["Customers"]
        # one customer is Blocked on purpose: the very-late payer with the largest open balance
        vl = sorted([c for c in custs if c["Payment habit"] == "Very late"], key=lambda c: -openb[c["Name"]])
        if vl and openb[vl[0]["Name"]] > 0:
            c = vl[0]
            if openb[c["Name"]] <= 1.25 * c["Credit limit"]:
                c["Credit limit"] = float(max(1000, int(openb[c["Name"]] / 1.4 / 1000) * 1000))
        for c in custs:
            o = openb[c["Name"]]
            lim = c["Credit limit"]
            c["Status"] = credit_status(lim, o)
            c["_open"] = round(o, 2)
        blocked = [c for c in custs if c["Status"] == "Blocked"]
        if blocked:
            c = blocked[0]
            r = self.rng("blocked")
            e = next(x for x in self.S["Equipment"] if x["_kind"] == "Mini excavator 1.8 t")
            frm = self._workday_after(T + 3 * DAY, 0)
            b = {"Number": None, "Customer": c["Name"], "Ordered by": self.contacts_by_cust[c["Name"]][0],
                 "Equipment": e["Inventory number"], "Booked on": T - 2 * DAY, "From": frm, "To": frm + 4 * DAY,
                 "Daily rate": e["Daily rate"], "Discount %": discount_for(5, c["_framework"]), "Transport": "Delivery",
                 "Transport fee": float(transport_fee("Delivery", False)), "Status": "Cancelled",
                 "Adviser": c["Account manager"], "Site address": self._site(c, r),
                 "Notes": "Cancelled: credit limit exceeded. Customer has to pay the open invoices first.",
                 "_fixed": {"cancelled": True, "credit": True}, "_cat": e["Category"]}
            seq = max(int(x["Number"].split("-")[2]) for x in self.S["Bookings"]
                      if x["Number"].startswith(f"BK-{b['Booked on'].year}-"))
            b["Number"] = f"BK-{b['Booked on'].year}-{seq + 1:04d}"
            b["Days"] = calc_days(b)
            # keep creation order: insert after the last booking booked on or before that day
            rows = self.S["Bookings"]
            pos = max(i for i, x in enumerate(rows) if x["Booked on"] <= b["Booked on"]) + 1
            rows.insert(pos, b)
            # renumber within the year so numbers stay chronological
            self._renumber_bookings()

    def _renumber_bookings(self):
        rows = self.S["Bookings"]
        old = {id(b): b["Number"] for b in rows}
        seq = defaultdict(int)
        for b in rows:
            y = b["Booked on"].year
            seq[y] += 1
            b["Number"] = f"BK-{y}-{seq[y]:04d}"
        remap = {old[id(b)]: b["Number"] for b in rows if old[id(b)]}
        for h in self.S["Handovers"]:
            h["Booking"] = h["_booking"]["Number"]
        for i in self.S["Invoices"]:
            i["Booking"] = remap.get(i["Booking"], i["Booking"])

    def equipment_state(self):
        T = self.T
        out = {b["Equipment"] for b in self.S["Bookings"] if b["Status"] == "Out"}
        svc = {s["Equipment"] for s in self.S["Service orders"]
               if s["Status"] in ("In progress", "Waiting for parts") and s["Planned date"] <= T}
        for e in self.S["Equipment"]:
            e["State"] = "Rented" if e["Inventory number"] in out else "In service" if e["Inventory number"] in svc \
                else "Available"

    def due_services(self):
        """What automation A4 would have planned this morning: an Interval service for every
        machine within 25 h of its interval that has no open one."""
        T = self.T
        st = machine_stats(self.S)
        have_open = {s["Equipment"] for s in self.S["Service orders"]
                     if s["Kind"] == "Interval service" and s["Status"] != "Done"}
        busy = defaultdict(list)
        for b in self.S["Bookings"]:
            if b["Status"] in ("Reserved", "Out"):
                busy[b["Equipment"]].append((b["From"], b["To"]))
        added = []
        for e in self.S["Equipment"]:
            inv = e["Inventory number"]
            s = st[inv]
            if not e["_metered"] or inv in have_open or s["hours_to_next"] is None or s["hours_to_next"] >= 25:
                continue
            d = T + DAY
            while (not is_yard_day(d)) or any(a <= d <= b for a, b in busy[inv]):
                d += DAY
            added.append({"Order": None, "Equipment": inv, "Kind": "Interval service", "Origin handover": None,
                          "Planned date": d, "Done on": None, "Hour meter": None, "Mechanic": MECHANICS[len(added) % 3],
                          "Status": "Planned", "Charge the customer": False,
                          "Description": f"Planned by the daily check: {s['hours_to_next']:.1f} h to the next service.",
                          "Photos": [], "_done": d, "_e": e})
        if added:
            rows = self.S["Service orders"] + added
            rows.sort(key=lambda s: (s["Planned date"], s["Equipment"], s["Kind"]))
            old = {id(s): s["Order"] for s in rows}
            seq = defaultdict(int)
            for s in rows:
                y = s["Planned date"].year
                seq[y] += 1
                s["Order"] = f"SO-{y}-{seq[y]:04d}"
            remap = {old[id(s)]: s["Order"] for s in rows if old[id(s)]}
            for w in self.S["Service work"]:
                w["Service order"] = remap[w["Service order"]]
            for u in self.S["Parts used"]:
                u["Service order"] = remap[u["Service order"]]
                u["Line"] = f"{u['Service order']} / {u['Part']}"
            self.S.tables["Service orders"] = rows

    def force_six_hours(self):
        """One machine sits at exactly 6 h before its next service (APP_MAP 6.6).

        Rescales the usage of the hires since the machine's last interval service, so
        the chain stays monotonic and every hire keeps a believable 0.5..11 h per
        working day. The machine closest to 6 h is chosen (smallest rescale)."""
        st = machine_stats(self.S)
        best = None
        for e in self.S["Equipment"]:
            inv = e["Inventory number"]
            if not e["_metered"] or e["State"] not in ("Available", "Rented"):
                continue
            last_svc = st[inv]["last_service"]
            seg = sorted([h for h in self.S["Handovers"] if h["_booking"]["Equipment"] == inv
                          and h["Hours out"] is not None and h["Hours out"] > last_svc - 1e-6],
                         key=lambda h: h["Handed over on"])
            open_h = [h for h in seg if h["Hours in"] is None]
            seg = [h for h in seg if h["Hours in"] is not None]
            if not seg or len(open_h) > 1 or (open_h and open_h[0]["Handed over on"] < seg[-1]["Handed over on"]):
                continue
            used = [h["Hours in"] - h["Hours out"] for h in seg]
            work = [sum(work_weight(h["_booking"]["From"] + k * DAY) for k in range(h["_booking"]["Days"]))
                    for h in seg]
            total = sum(used)
            want = total + (st[inv]["hours_to_next"] - 6.0)
            if total <= 0 or want <= 0:
                continue
            f = want / total
            if all(w and 0.4 <= u * f / w <= 12 for u, w in zip(used, work)):
                # an Available machine reads better on the dashboard than one out on hire
                score = abs(f - 1) + (0.5 if open_h else 0.0)
                if best is None or score < best[0]:
                    best = (score, inv, seg, used, f, last_svc + e["Service interval [h]"] - 6.0, open_h)
        self.six_hours_machine = None
        if not best:
            return
        _, inv, seg, used, f, target, open_h = best
        open_gap = round(open_h[0]["Hours out"] - seg[-1]["Hours in"], 1) if open_h else None
        for h in seg:
            h["_old_in"] = h["Hours in"]
        # rebuild the chain: same yard-test gaps, scaled usage, exact target at the end
        gaps = [0.0] + [round(seg[k]["Hours out"] - seg[k - 1]["_old_in"], 1) for k in range(1, len(seg))]
        cur = seg[0]["Hours out"]
        for k, (h, u) in enumerate(zip(seg, used)):
            if k:
                cur = round(cur + gaps[k], 1)
                h["Hours out"] = cur
            cur = round(cur + u * f, 1)
            h["Hours in"] = cur
        drift = round(target - seg[-1]["Hours in"], 1)
        seg[-1]["Hours in"] = round(seg[-1]["Hours in"] + drift, 1)
        for h in seg:
            h.pop("_old_in", None)
        if open_h:
            open_h[0]["Hours out"] = round(seg[-1]["Hours in"] + open_gap, 1)
        self._recompute_repair_meters(inv)
        self.six_hours_machine = inv

    def _recompute_repair_meters(self, inv):
        """A repair or inspection records the meter of the return before it."""
        rets = sorted([h for h in self.S["Handovers"] if h["_booking"]["Equipment"] == inv and h["Hours in"] is not None],
                      key=lambda h: h["Returned on"])
        for s_ in self.S["Service orders"]:
            if s_["Equipment"] != inv or s_["Kind"] == "Interval service" or s_["Hour meter"] is None:
                continue
            before = [h["Hours in"] for h in rets if h["Returned on"].date() < s_["Planned date"]]
            if before:
                s_["Hour meter"] = before[-1]

    def deliveries(self):
        T = self.T
        r = self.rng("deliveries")
        veh = {"low": VEHICLES[0], "van": VEHICLES[1], "crane": VEHICLES[2]}
        rows = []
        for b in self.S["Bookings"]:
            if b["Transport"] == "Customer collects" or b["Status"] == "Cancelled" or b["_cat"] == "Attachments":
                continue
            e = self.eq[b["Equipment"]]
            v = veh["low"] if e["_lowloader"] else veh["crane"] if e["_heavy"] else veh["van"]
            if b["Status"] == "Reserved" and b["From"] > T + 14 * DAY:
                continue
            trips = [("Delivery", b["From"])]
            if b["Transport"] == "Delivery and pickup":
                h = b.get("_handover")
                if h and h.get("Returned on"):
                    trips.append(("Pickup", b["To"]))
                elif b["Status"] == "Out" and not b["_fixed"].get("overdue") and b["To"] <= T + 14 * DAY:
                    trips.append(("Pickup", b["To"]))
            for kind, d in trips:
                rows.append({"Booking": b, "Kind": kind, "Date": d,
                             "Time window": ("07–09" if r.random() < 0.6 else "09–12") if kind == "Delivery"
                             else ("12–15" if r.random() < 0.7 else "09–12"),
                             "Driver": v[3], "Vehicle": v[0], "_b": b})
        # the stop order of each driver's day, and the status at T
        rows.sort(key=lambda x: (x["Date"], x["Driver"], x["Time window"], x["_b"]["Equipment"]))
        stop = defaultdict(int)
        for x in rows:
            stop[(x["Date"], x["Driver"])] += 1
            x["Stop order"] = stop[(x["Date"], x["Driver"])]
            wh = int(x["Time window"][:2])
            if x["Date"] < T:
                x["Status"] = "Delivered"
                x["Delivered at"] = dt.datetime.combine(x["Date"], dt.time(wh, 0)) + dt.timedelta(minutes=25 + 35 * (x["Stop order"] - 1))
            elif x["Date"] == T:
                fx = x["_b"]["_fixed"]
                if fx.get("out_today") == 1:
                    x["Status"] = "Delivered"
                    x["Delivered at"] = dt.datetime.combine(T, dt.time(8, 40))
                elif fx.get("out_today") == 2:
                    x["Status"], x["Delivered at"] = "On the way", None
                else:
                    x["Status"], x["Delivered at"] = "Planned", None
            else:
                x["Status"], x["Delivered at"] = "Planned", None
            x["Proof photo"] = [clean_photo(self.eq[x["_b"]["Equipment"]])] if x["Status"] == "Delivered" else []
        seq = defaultdict(int)
        for x in rows:
            seq[x["Date"].year] += 1
            x["Delivery no."] = f"DL-{x['Date'].year}-{seq[x['Date'].year]:04d}"
            x["Booking"] = x["_b"]["Number"]
        self.S.tables["Deliveries"] = rows

    def vehicles(self):
        self.S.tables["Vehicles"] = [{"Plate": p, "Kind": k, "Photo": "vehicle-" + k.split()[0].lower(),
                                      "Capacity [t]": cap, "Next MOT": self.T + mot * DAY, "_driver": drv}
                                     for p, k, cap, drv, mot in VEHICLES]

    def enquiries(self):
        T = self.T
        r = self.rng("enquiries")
        rows = []
        cands = [b for b in self.S["Bookings"] if b["_cat"] != "Attachments" and b["Status"] != "Cancelled"
                 and not b["_fixed"] and b["Booked on"] >= self.start + 4 * DAY]
        won = r.sample(cands, 95)
        for b in won:
            got = b["Booked on"] - r.randint(0, 3) * DAY
            quoted = got + r.randint(0, min(2, (b["Booked on"] - got).days)) * DAY if b["Booked on"] > got else got
            rows.append({"Received on": got, "Company": b["Customer"], "Contact name": b["Ordered by"],
                         "Category wanted": b["_cat"], "Machine wanted": self.eq[b["Equipment"]]["Name"],
                         "From": b["From"], "To": b["To"], "Site address": b["Site address"],
                         "Message": f"We need a {self.eq[b['Equipment']]['Name'].lower()} from {b['From']:%d %b}. Please send an offer.",
                         "Source": r.choices(["Web form", "Phone", "Email"], [0.45, 0.35, 0.2])[0],
                         "Status": "Won", "Quoted on": quoted, "Lost reason": None,
                         "Customer": b["Customer"], "Booking": b["Number"]})
        # season weights for the rest
        days = [self.start + k * DAY for k in range(HISTORY_DAYS - 3)]
        weights = [SEASON[d.month] for d in days]
        cats = [c for c in CATEGORIES if c != "Attachments"]
        kinds = defaultdict(list)
        for e in self.S["Equipment"]:
            kinds[e["Category"]].append(e["Name"])
        customers = [c["Name"] for c in self.S["Customers"] if c["Type"] != "Private person"]

        def other(status, got, quoted, reason):
            cat = r.choice(cats)
            company = r.choice(PROSPECTS) if r.random() < 0.6 else r.choice(customers)
            frm = got + r.randint(3, 25) * DAY
            site = SITES[r.randrange(len(SITES))]
            return {"Received on": got, "Company": company, "Contact name": f"{r.choice(FIRST)} {r.choice(LAST)}",
                    "Category wanted": cat, "Machine wanted": r.choice(kinds[cat]), "From": frm,
                    "To": frm + r.randint(2, 14) * DAY, "Site address": {"address": site[0], "lat": site[1], "lng": site[2]},
                    "Message": r.choice(["Do you have this machine free on these dates? Delivery to site, please.",
                                         "Please quote for the dates below, incl. transport.",
                                         "Short-notice request, can you deliver this week?",
                                         "Looking for a long-term hire, what is your best rate?"]),
                    "Source": r.choices(["Web form", "Phone", "Email"], [0.5, 0.3, 0.2])[0],
                    "Status": status, "Quoted on": quoted, "Lost reason": reason,
                    "Customer": company if company in customers else None, "Booking": None}

        for _ in range(47):       # quoted, then lost
            got = r.choices(days, weights)[0]
            rows.append(other("Lost", got, got + r.randint(0, 2) * DAY, r.choice(["Price", "Price", "No answer"])))
        for k in range(8):        # quoted, waiting for the answer
            got = T - (2 + k * 2) * DAY
            rows.append(other("Quoted", got, got + DAY, None))
        for _ in range(66):       # lost before a quote
            got = r.choices(days, weights)[0]
            rows.append(other("Lost", got, None, r.choice(["No availability", "No answer"])))
        for k in range(4):        # new, last three days
            got = T - (k % 3) * DAY
            rows.append(other("New", got, None, None))
        rows.sort(key=lambda x: (x["Received on"], x["Company"]))
        seq = defaultdict(int)
        for x in rows:
            seq[x["Received on"].year] += 1
            x["Enquiry"] = f"EQ-{x['Received on'].year}-{seq[x['Received on'].year]:04d}"
        self.S.tables["Enquiries"] = rows

    def monthly(self):
        self.S.tables["Monthly figures"] = monthly_figures(self.S)

    def cleanup(self):
        """Drop the builder's private keys from the rows the seed will read."""
        for b in self.S["Bookings"]:
            b["_handover"] = b.get("_handover")


def machine_stats(S):
    """Per machine, the (C) fields of Equipment computed from the rows."""
    T = S.today
    out = {}
    hand = defaultdict(list)
    for h in S["Handovers"]:
        hand[h["_booking"]["Equipment"]].append(h)
    svc = defaultdict(list)
    for s in S["Service orders"]:
        svc[s["Equipment"]].append(s)
    bk = defaultdict(list)
    for b in S["Bookings"]:
        bk[b["Equipment"]].append(b)
    for e in S["Equipment"]:
        inv = e["Inventory number"]
        meter = e["Hour meter at purchase"]
        if meter is not None:
            ins = [h["Hours in"] for h in hand[inv] if h["Hours in"] is not None]
            meter = max([meter] + ins)
        done_int = [s["Hour meter"] for s in svc[inv] if s["Kind"] == "Interval service" and s["Done on"]]
        last = max(done_int) if done_int else 0.0
        insp = [s["Done on"] for s in svc[inv] if s["Kind"] == "Statutory inspection" and s["Done on"]]
        valid = max(insp) + 365 * DAY if insp else None
        billable = [b for b in bk[inv] if calc_billable(b)]
        active_to = [b["To"] for b in bk[inv] if b["Status"] in ("Reserved", "Out")]
        future = [b["From"] for b in bk[inv] if b["Status"] == "Reserved" and b["From"] > T]
        out[inv] = {
            "hour_meter": meter, "last_service": last,
            "hours_to_next": (round(last + e["Service interval [h]"] - meter, 1) if e["_metered"] else None),
            "inspection_valid_until": valid,
            "rented_days": sum(calc_days(b) for b in billable),
            "revenue": round(sum(calc_value(b) for b in billable), 2),
            "booked_until": max(active_to) if active_to else None,
            "next_booking_from": min(future) if future else None,
        }
    return out


def monthly_figures(S):
    """Available and rented machine-days per calendar month, from the same rows."""
    T = S.today
    first = dt.date(S.start.year, S.start.month, 1)
    months = []
    m = first
    while m <= T:
        months.append(m)
        m = dt.date(m.year + (m.month == 12), m.month % 12 + 1, 1)
    months = months[-12:]
    machines = [e["Inventory number"] for e in S["Equipment"] if e["Category"] != "Attachments"]
    busy_svc = defaultdict(set)
    for s in S["Service orders"]:
        end = s["Done on"] or min(s["_done"], T)
        d = s["Planned date"]
        while d <= end:
            busy_svc[s["Equipment"]].add(d)
            d += DAY
    rented = defaultdict(set)
    for b in S["Bookings"]:
        if not calc_billable(b) or b["Equipment"] not in machines:
            continue
        d = b["From"]
        while d <= b["To"]:
            rented[b["Equipment"]].add(d)
            d += DAY
    rows = []
    for m in months:
        nxt = dt.date(m.year + (m.month == 12), m.month % 12 + 1, 1)
        last = min(nxt - DAY, T)
        days = [m + k * DAY for k in range((last - m).days + 1)]
        avail = sum(1 for inv in machines for d in days if d not in busy_svc[inv] or d in rented[inv])
        rent = sum(1 for inv in machines for d in days if d in rented[inv])
        rows.append({"Month": month_key(m), "Month start": m, "Available machine-days": avail,
                     "Rented machine-days": rent})
    return rows


def credit_status(limit, owed):
    return "Blocked" if limit and owed > 1.25 * limit else "On hold" if limit and owed > limit else "Active"


def cut_window(S, back, ahead):
    """T2602: the same story, cut down for the template gallery: the 48 machines without the
    attachments, the bookings that touch the days `back` before to `ahead` after today, and
    every older booking with an unpaid invoice, so that open balances stay complete. What
    the dropped rows had counted stays as a number: `_meter` (hour meter before the first
    hand-over kept), `_stats` (machine_stats of the whole year), `_hours` and `_parts` of a
    service order, `Revenue` of a month."""
    T = S.today
    out = Story(T, S.seed)
    machines = [e for e in S["Equipment"] if e["Category"] != "Attachments"]
    inv = {e["Inventory number"] for e in machines}
    every = {b["Number"]: b for b in S["Bookings"] if b["Equipment"] in inv}
    unpaid = {i["Booking"] for i in S["Invoices"] if not i["Paid on"]}
    first, last = T - back * DAY, T + ahead * DAY
    keep = {n for n, b in every.items() if n in unpaid or (b["To"] >= first and b["From"] <= last)}

    stats = machine_stats(S)
    meter = {e["Inventory number"]: e["Hour meter at purchase"] for e in machines}
    for h in S["Handovers"]:
        b = every.get(h["Booking"])
        if b and h["Booking"] not in keep and h["Hours in"] is not None:
            meter[b["Equipment"]] = max(meter[b["Equipment"]], h["Hours in"])
    hours, parts = defaultdict(float), defaultdict(float)
    for w in S["Service work"]:
        hours[w["Service order"]] += (w["Duration"] or 0) / 3600.0
    for u in S["Parts used"]:
        parts[u["Service order"]] += u["Qty"] * u["_price"]

    out.tables = {
        "Employees": S["Employees"], "Customers": S["Customers"], "Parts": S["Parts"],
        "Equipment": [dict(e, _meter=meter[e["Inventory number"]], _stats=stats[e["Inventory number"]]) for e in machines],
        "Bookings": [b for b in S["Bookings"] if b["Number"] in keep],
        "Handovers": [h for h in S["Handovers"] if h["Booking"] in keep],
        "Invoices": [i for i in S["Invoices"] if i["Booking"] in keep],
        "Service orders": [dict(s, _hours=round(hours[s["Order"]], 1), _parts=money(parts[s["Order"]]))
                           for s in S["Service orders"] if s["Equipment"] in inv
                           and (s["Done on"] is None or s["Done on"] >= first)],
    }
    owed = defaultdict(float)                  # without the invoices of the attachments
    for i in out["Invoices"]:
        if not i["Paid on"]:
            owed[i["_customer"]] += calc_invoice_gross(i, every)
    out.tables["Customers"] = [dict(c, Status=credit_status(c["Credit limit"], owed[c["Name"]])) for c in S["Customers"]]
    revenue = defaultdict(Decimal)
    for i in S["Invoices"]:
        if i["Booking"] in every:
            revenue[month_key(i["Issued on"])] += _d(calc_invoice_net(i, every))
    out.tables["Monthly figures"] = [dict(m, Revenue=money(revenue[m["Month"]])) for m in S["Monthly figures"]]
    return out


def build_story(today=None, seed=DEFAULT_SEED, window=None):
    """The whole story for `today` (a date; default: the run day), or with
    `window=(days back, days ahead)` the part of it that cut_window() keeps."""
    today = today or dt.date.today()
    b = _Builder(today, seed)
    b.employees()
    b.customers()
    b.fleet()
    b.vehicles()
    b.hires()
    b.conflicts_and_cancellations()
    b.invoices()
    b.numbering()
    b.service_work_and_parts()
    b.finish_invoices()
    b.customer_status()
    b.equipment_state()
    b.force_six_hours()
    b.due_services()
    b.equipment_state()
    b.deliveries()
    b.enquiries()
    b.monthly()
    S = b.S
    S.conflicts = [(o["Number"], d["Number"]) for o, d in b.conflicts]
    S.expired = list(b.expired)
    S.six_hours_machine = b.six_hours_machine
    return cut_window(S, *window) if window else S


# ------------------------------------------------------------------- checks --

def check_story(S):
    """APP_MAP 6.8. Returns a list of failures (empty = consistent)."""
    T = S.today
    fail = []

    def bad(msg):
        fail.append(msg)

    bk = {b["Number"]: b for b in S["Bookings"]}
    eq = {e["Inventory number"]: e for e in S["Equipment"]}
    cust = {c["Name"]: c for c in S["Customers"]}
    emp = {e["Full name"]: e for e in S["Employees"]}
    contacts = {c["Full name"]: c for c in S["Contacts"]}
    if len(bk) != len(S["Bookings"]):
        bad("booking numbers are not unique")

    # links resolve, numbers unique and chronological
    for name, key, datekey in (("Bookings", "Number", "Booked on"), ("Handovers", "Document", "Handed over on"),
                               ("Service orders", "Order", "Planned date"), ("Invoices", "Number", "Issued on"),
                               ("Deliveries", "Delivery no.", "Date"), ("Enquiries", "Enquiry", "Received on"),
                               ("Service work", "Job no.", "Start")):
        rows = S[name]
        keys = [x[key] for x in rows]
        if len(set(keys)) != len(keys):
            bad(f"{name}: duplicate {key}")
        dates = [x[datekey] for x in rows]
        if dates != sorted(dates):
            bad(f"{name}: rows are not in chronological order of {datekey}")
        if any(int(x[key].split("-")[1]) != x[datekey].year for x in rows):
            bad(f"{name}: {key} year differs from {datekey}")
    for b in S["Bookings"]:
        if b["Customer"] not in cust or b["Equipment"] not in eq or b["Adviser"] not in emp:
            bad(f"{b['Number']}: dangling link")
        if contacts.get(b["Ordered by"], {}).get("Customer") != b["Customer"]:
            bad(f"{b['Number']}: ordered by {b['Ordered by']!r} is not a contact of {b['Customer']!r}")
        if not (b["Booked on"] <= b["From"] <= b["To"]) or b["Booked on"] > T:
            bad(f"{b['Number']}: dates out of order")
        expect = "Reserved" if b["From"] > T else None
        if b["Status"] not in ("Cancelled",) and expect and b["Status"] != expect:
            bad(f"{b['Number']}: future booking is {b['Status']}")
        if b["Status"] in ("Returned", "Invoiced") and b["To"] >= T:
            bad(f"{b['Number']}: {b['Status']} but ends {b['To']}")
        if b["Status"] == "Out" and b["From"] > T:
            bad(f"{b['Number']}: Out in the future")
        if b["Discount %"] != discount_for(calc_days(b), cust[b["Customer"]]["_framework"]):
            bad(f"{b['Number']}: discount does not follow the rule")

    # 1. no overlaps per machine, except the deliberate conflicts
    allowed = {frozenset(p) for p in S.conflicts}
    per = defaultdict(list)
    for b in S["Bookings"]:
        if b["Status"] != "Cancelled":
            per[b["Equipment"]].append(b)
    overlaps = 0
    for inv, lst in per.items():
        lst.sort(key=lambda b: b["From"])
        for i, a in enumerate(lst):
            for c in lst[i + 1:]:
                if c["From"] > a["To"]:
                    break
                if frozenset((a["Number"], c["Number"])) not in allowed:
                    bad(f"overlap on {inv}: {a['Number']} {a['From']}..{a['To']} / {c['Number']} {c['From']}..{c['To']}")
                else:
                    overlaps += 1
    if overlaps != 2:
        bad(f"expected exactly 2 deliberate double bookings, found {overlaps}")

    # 2. hand-overs agree with booking status
    hb = defaultdict(list)
    for h in S["Handovers"]:
        hb[h["Booking"]].append(h)
    for b in S["Bookings"]:
        hs = hb.get(b["Number"], [])
        st = b["Status"]
        if st == "Out" and (len(hs) != 1 or hs[0]["Returned on"]):
            bad(f"{b['Number']}: Out needs exactly one open hand-over")
        if st in ("Returned", "Invoiced") and (len(hs) != 1 or not hs[0]["Returned on"]):
            bad(f"{b['Number']}: {st} needs one closed hand-over")
        if st in ("Reserved", "Cancelled") and hs:
            bad(f"{b['Number']}: {st} has a hand-over")
    for h in S["Handovers"]:
        b = bk[h["Booking"]]
        if h["Handed over on"].date() != b["From"]:
            bad(f"{h['Document']}: hand-over date is not the booking start")
        if h["Returned on"] and h["Returned on"].date() != b["To"]:
            bad(f"{h['Document']}: return date is not the booking end")
        for d in (h["Handed over on"], h["Returned on"]):
            if d and d.date() != T and not is_yard_day(d.date()):
                bad(f"{h['Document']}: yard closed on {d.date()} (Sunday or holiday)")
        if h["Handed over by"] not in YARD or (h["Taken back by"] and h["Taken back by"] not in YARD):
            bad(f"{h['Document']}: not yard staff")

    # 3. meters monotonic per machine
    chain = defaultdict(list)
    for h in S["Handovers"]:
        if h["Hours out"] is not None:
            chain[bk[h["Booking"]]["Equipment"]].append(h)
    for inv, hs in chain.items():
        hs.sort(key=lambda h: h["Handed over on"])
        prev = eq[inv]["Hour meter at purchase"]
        for h in hs:
            if h["Hours out"] < prev - 1e-6:
                bad(f"{inv}: meter goes back at {h['Document']} ({h['Hours out']} < {prev})")
            if h["Hours in"] is not None:
                if h["Hours in"] < h["Hours out"]:
                    bad(f"{h['Document']}: Hours in < Hours out")
                prev = h["Hours in"]
            else:
                prev = h["Hours out"]

    # 4. every Invoiced booking has exactly one Hire invoice, Returned has none
    hire_inv = defaultdict(int)
    for i in S["Invoices"]:
        if i["Kind"] == "Hire":
            hire_inv[i["Booking"]] += 1
        if i["Booking"] not in bk:
            bad(f"{i['Number']}: dangling booking")
    for b in S["Bookings"]:
        n = hire_inv.get(b["Number"], 0)
        if b["Status"] == "Invoiced" and n != 1:
            bad(f"{b['Number']}: Invoiced with {n} hire invoices")
        if b["Status"] != "Invoiced" and n:
            bad(f"{b['Number']}: {b['Status']} but has a hire invoice")

    # 5. invoice status agrees with dates
    for i in S["Invoices"]:
        b = bk[i["Booking"]]
        if i["Issued on"] < b["To"] or i["Issued on"] >= T:
            bad(f"{i['Number']}: issued {i['Issued on']} outside (return, today)")
        want = "Paid" if i["Paid on"] else ("Overdue" if i["Payment due"] < T else "Issued")
        if i["Status"] != want:
            bad(f"{i['Number']}: status {i['Status']} but dates say {want}")
        if i["Paid on"] and (i["Paid on"] < i["Issued on"] or i["Paid on"] > T):
            bad(f"{i['Number']}: paid on {i['Paid on']} outside (issued, today)")

    # 6. customer status agrees with the balance
    openb = defaultdict(float)
    for i in S["Invoices"]:
        if not i["Paid on"]:
            openb[bk[i["Booking"]]["Customer"]] += calc_invoice_gross(i, bk)
    for c in S["Customers"]:
        o, lim = openb[c["Name"]], c["Credit limit"]
        want = "Blocked" if lim and o > 1.25 * lim else "On hold" if lim and o > lim else "Active"
        if c["Status"] != want:
            bad(f"customer {c['Name']}: status {c['Status']} but balance says {want}")
    if not any(c["Status"] == "Blocked" for c in S["Customers"]):
        bad("no Blocked customer")
    if not any(b["Status"] == "Cancelled" and "credit limit" in b["Notes"]
               and cust[b["Customer"]]["Status"] == "Blocked" for b in S["Bookings"]):
        bad("the blocked customer has no cancelled booking 'credit limit exceeded'")

    # 7. monthly figures agree with the bookings
    if [(m["Month"], m["Available machine-days"], m["Rented machine-days"]) for m in S["Monthly figures"]] != \
            [(m["Month"], m["Available machine-days"], m["Rented machine-days"]) for m in monthly_figures(S)]:
        bad("Monthly figures disagree with the bookings")
    if len(S["Monthly figures"]) != 12:
        bad(f"expected 12 months, got {len(S['Monthly figures'])}")

    # service orders and machine state
    st = machine_stats(S)
    for s in S["Service orders"]:
        if s["Status"] == "Done" and (not s["Done on"] or s["Done on"] >= T):
            bad(f"{s['Order']}: Done without a past Done on")
        if s["Status"] != "Done" and s["Done on"]:
            bad(f"{s['Order']}: open with a Done on")
        if s["Mechanic"] not in MECHANICS:
            bad(f"{s['Order']}: mechanic {s['Mechanic']!r}")
        if s["Kind"] == "Interval service" and s["Status"] == "Done" and s["Hour meter"] is None:
            bad(f"{s['Order']}: interval service without a meter reading")
    for e in S["Equipment"]:
        inv = e["Inventory number"]
        x = st[inv]
        if e["_metered"] and x["last_service"] == 0:
            bad(f"{inv}: no interval service in the history, Hours to next service would be meaningless")
        if e["State"] == "Available" and e["_metered"] and x["hours_to_next"] is not None and x["hours_to_next"] < 0:
            bad(f"{inv}: available but {x['hours_to_next']} h past its service")
    expired = [inv for inv, x in st.items() if x["inspection_valid_until"] and x["inspection_valid_until"] < T]
    if sorted(expired) != sorted(S.expired):
        bad(f"expired inspections {expired}, expected {S.expired}")
    lifts = [e["Inventory number"] for e in S["Equipment"] if e["Needs statutory inspection"]]
    if any(st[i]["inspection_valid_until"] is None for i in lifts):
        bad("a lift without a statutory inspection")
    for b in S["Bookings"]:
        v = st[b["Equipment"]]["inspection_valid_until"]
        if v and b["Status"] in ("Out", "Returned", "Invoiced") and b["To"] > v:
            bad(f"{b['Number']}: hired past the inspection expiry of {b['Equipment']}")

    # parts stock agrees with usage
    used = defaultdict(int)
    for u in S["Parts used"]:
        used[u["Part"]] += u["Qty"]
    for p in S["Parts"]:
        if p["In stock"] < 0 or p["_start_stock"] - used[p["Part no."]] != p["In stock"]:
            bad(f"{p['Part no.']}: stock does not agree with usage")

    # deliveries
    for x in S["Deliveries"]:
        if emp[x["Driver"]]["Job"] != "Driver":
            bad(f"{x['Delivery no.']}: driver is not a Driver")
        b = bk[x["Booking"]]
        if (x["Kind"] == "Delivery" and x["Date"] != b["From"]) or (x["Kind"] == "Pickup" and x["Date"] != b["To"]):
            bad(f"{x['Delivery no.']}: date does not match the booking")
        if x["Date"] < T and x["Status"] != "Delivered":
            bad(f"{x['Delivery no.']}: past delivery not Delivered")

    # enquiries
    for q in S["Enquiries"]:
        if q["Status"] == "Won":
            b = bk.get(q["Booking"])
            if not b or b["Customer"] != q["Customer"] or q["Received on"] > b["Booked on"]:
                bad(f"{q['Enquiry']}: won enquiry does not match its booking")
        if q["Status"] in ("Won", "Quoted") and not q["Quoted on"]:
            bad(f"{q['Enquiry']}: {q['Status']} without a quote date")

    # the story's volumes and shape
    revenue = sum(calc_invoice_net(i, bk) for i in S["Invoices"])
    # APP_MAP 6.3 estimated 620k, but its own prices x its own season give ~1.4M
    # (sum of daily rates 6,085 EUR x 365 x ~0.68 - discounts); the prices and the
    # season are the spec, the estimate was arithmetic. Reported to the maintainer in T2396.
    if not 1100000 <= revenue <= 1700000:
        bad(f"12-month net revenue {revenue:,.0f} outside 1.1M..1.7M")
    turn = defaultdict(float)
    for i in S["Invoices"]:
        turn[bk[i["Booking"]]["Customer"]] += calc_invoice_net(i, bk)
    top8 = sum(sorted(turn.values(), reverse=True)[:8]) / max(1.0, sum(turn.values()))
    if not 0.42 <= top8 <= 0.68:
        bad(f"top-8 customers bring {top8:.0%} of revenue, expected about 55 %")
    util = {m["Month"][5:]: m["Rented machine-days"] / max(1, m["Available machine-days"])
            for m in S["Monthly figures"][:-1]}       # the running month is partial: not a season sample
    summer = [util[k] for k in ("05", "06", "07", "09") if k in util]
    winter = [util[k] for k in ("12", "01", "02") if k in util]
    if summer and winter and min(summer) <= max(winter) + 0.15:
        bad(f"no visible season: summer {summer} vs winter {winter}")

    # 8. hand-written cases, and every page source is not empty (APP_MAP 6.6 / 6.8)
    out_on_hire = sum(1 for e in S["Equipment"] if e["State"] == "Rented")
    overdue = [h for h in S["Handovers"] if not h["Returned on"] and bk[h["Booking"]]["To"] < T]
    due_today = [h for h in S["Handovers"] if not h["Returned on"] and bk[h["Booking"]]["To"] == T]
    out_today = [h for h in S["Handovers"] if h["Handed over on"].date() == T]
    dl_today = [x for x in S["Deliveries"] if x["Date"] == T]
    sources = {
        "Out on hire": out_on_hire, "Overdue returns (=2)": len(overdue) == 2 and 2,
        "Returns due today (>=1)": len(due_today), "Hand-overs today (>=3)": len(out_today) >= 3 and len(out_today),
        "Service due < 25 h": sum(1 for x in st.values() if x["hours_to_next"] is not None and x["hours_to_next"] < 25),
        "Machine at 6 h to service": S.six_hours_machine and st[S.six_hours_machine]["hours_to_next"] == 6.0,
        "Inspections expiring in 30 days": sum(1 for x in st.values() if x["inspection_valid_until"]
                                               and T <= x["inspection_valid_until"] <= T + 30 * DAY),
        "New enquiries (=4, last 3 days)": sum(1 for q in S["Enquiries"] if q["Status"] == "New"
                                               and q["Received on"] >= T - 2 * DAY) == 4,
        "Invoices > 30 days overdue at the top customer (>=2)":
            sum(1 for i in S["Invoices"] if i["Status"] == "Overdue" and i["Payment due"] < T - 30 * DAY
                and bk[i["Booking"]]["Customer"] == S["Customers"][0]["Name"]) >= 2,
        "Parts below reorder level": sum(1 for p in S["Parts"] if p["In stock"] <= p["Reorder level"]),
        "Waiting for parts (serious damage)": sum(1 for s in S["Service orders"] if s["Status"] == "Waiting for parts"),
        "Deliveries today (3, 2 drivers, 1 on the way)":
            len(dl_today) == 3 and len({x["Driver"] for x in dl_today}) == 2
            and sum(1 for x in dl_today if x["Status"] == "On the way") == 1,
        "Running timer today (1)": sum(1 for w in S["Service work"] if w["End"] is None and w["Start"].date() == T) == 1,
        "Finished timer entries today (2)": sum(1 for w in S["Service work"] if w["End"] and w["Start"].date() == T) == 2,
        "Reserved booking 'do not hand over'": any("Do not hand over" in b["Notes"] and b["Status"] == "Reserved"
                                                   for b in S["Bookings"]),
        "Returned, to invoice": sum(1 for b in S["Bookings"] if b["Status"] == "Returned"),
        "Cancelled": sum(1 for b in S["Bookings"] if b["Status"] == "Cancelled"),
        "In service": sum(1 for e in S["Equipment"] if e["State"] == "In service"),
        "Issued (not due)": sum(1 for i in S["Invoices"] if i["Status"] == "Issued"),
        "Damage charges": sum(1 for i in S["Invoices"] if i["Kind"] == "Damage charge"),
        "Future reservations": sum(1 for b in S["Bookings"] if b["Status"] == "Reserved"),
        "Quoted enquiries": sum(1 for q in S["Enquiries"] if q["Status"] == "Quoted"),
        "Customers On hold or Blocked": sum(1 for c in S["Customers"] if c["Status"] != "Active"),
    }
    for k, v in sources.items():
        if not v:
            bad(f"empty or wrong page source: {k}")
    S.sources = sources
    S.revenue = revenue
    S.top8 = top8
    return fail


def summary(S):
    lines = [f"story for today={S.today} seed={S.seed}: window {S.start}..{S.end}"]
    for k, v in S.counts().items():
        lines.append(f"  {k:<18} {v:>5}")
    lines.append(f"  revenue 12 m net  {getattr(S, 'revenue', 0):>12,.2f}   top-8 share {getattr(S, 'top8', 0):.0%}")
    util = ", ".join(f"{m['Month'][2:]} {100 * m['Rented machine-days'] / max(1, m['Available machine-days']):.0f}%"
                     for m in S["Monthly figures"])
    lines.append(f"  utilisation       {util}")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.strip().split("\n\n")[0])
    ap.add_argument("--today", help="YYYY-MM-DD (default: DEMO_TODAY or the run day)")
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED)
    a = ap.parse_args(argv)
    import os
    today = a.today or os.environ.get("DEMO_TODAY", "").strip()
    S = build_story(dt.date.fromisoformat(today) if today else None, a.seed)
    fails = check_story(S)
    print(summary(S))
    for k, v in S.sources.items():
        print(f"  source  {k:<52} {v}")
    if fails:
        print(f"\n{len(fails)} CONSISTENCY FAILURE(S):")
        for f in fails[:60]:
            print("  -", f)
        return 1
    print("\nconsistency: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
