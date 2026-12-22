#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_demo_rental_story.py -- T2396 S1: the Northfield Rentals story
is consistent (APP_MAP 6.8) on any day the nightly reset or a pinned film can pick,
and the same day always gives the same rows.

Runs without a tenant, Baserow or network: demo_rental_story is pure Python.

    python3 backend/scripts/test_demo_rental_story.py
"""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import demo_rental_story as story  # noqa: E402

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("PASS  " if cond else "FAIL  ") + name + ("" if cond else "  " + str(detail)))


# Days that have broken the generator before or are worth pinning: the manual's
# pinned day, a Sunday, Easter Monday (a holiday ON T), Christmas Day with a
# Sunday right after, New Year's Day, a day in the frost weeks, the first of a
# month (a one-day running month) and the end of a leap February.
DAYS = ["2026-10-14", "2026-12-20", "2026-04-06", "2026-12-25", "2027-01-01",
        "2027-01-20", "2026-06-01", "2028-02-29", "2026-12-18"]

for day in DAYS:
    S = story.build_story(dt.date.fromisoformat(day))
    fails = story.check_story(S)
    check(f"{day}: consistency checks", not fails, fails[:5])
    c = S.counts()
    check(f"{day}: volumes in the planned range",
          1700 <= c["Bookings"] <= 2700 and 1500 <= c["Handovers"] <= 2400 and 1500 <= c["Invoices"] <= 2400
          and c["Customers"] == 40 and c["Equipment"] == 58 and c["Employees"] == 12
          and c["Enquiries"] == 220 and c["Monthly figures"] == 12, c)
    check(f"{day}: no date outside the window",
          all(S.start - 30 * story.DAY <= b["Booked on"] and b["To"] <= S.end + 30 * story.DAY
              for b in S["Bookings"]))

# determinism: same day + seed -> identical rows; another seed -> other rows
a = story.build_story(dt.date(2026, 10, 14))
b = story.build_story(dt.date(2026, 10, 14))
key = lambda S: [(x["Number"], x["Equipment"], x["From"], x["To"], x["Status"]) for x in S["Bookings"]]  # noqa: E731
check("same day and seed give the same bookings", key(a) == key(b))
check("same day and seed give the same invoices",
      [(i["Number"], i["Paid on"]) for i in a["Invoices"]] == [(i["Number"], i["Paid on"]) for i in b["Invoices"]])
c = story.build_story(dt.date(2026, 10, 14), seed=7)
check("another seed gives another story", key(a) != key(c))

# every picture the story names is in the repo (the seed leaves a missing one out silently)
HERE = os.path.dirname(os.path.realpath(__file__))
have = {os.path.splitext(f)[0] for d in ("demo_images", os.path.join("screenshots", "people"))
        for f in os.listdir(os.path.join(HERE, d)) if f.endswith(".jpg")}
named = {k for rows in a.tables.values() for r in rows for f in ("Photo", "Photos", "Photos out", "Photos in", "Proof photo")
         for k in ([r[f]] if isinstance(r.get(f), str) else r.get(f) or [])}
check("every picture of the story exists", named and named <= have, sorted(named - have))
check("every employee, machine, part and vehicle has a picture",
      all(r["Photo"] for t in ("Employees", "Equipment", "Parts", "Vehicles") for r in a[t]))
shown = {"cond-scratch-boom": "oom", "cond-dented-bucket": "ucket", "cond-cracked-light": "light",
         "cond-flat-tyre": "tyre", "cond-mud-undercarriage": "rack"}
check("a damage photo shows what its note says",
      all(shown[h["Photos in"][0]] in h["Damage notes"] for h in a["Handovers"] if h["Damage notes"] and h["Photos in"]))
own = {e["Inventory number"]: e["Photo"] for e in a["Equipment"]}
kind = {"cond-clean-1": "crawler-excavator", "cond-clean-2": "scissor-lift", "cond-clean-4": "generator"}
machine = {b["Number"]: b["Equipment"] for b in a["Bookings"]}
wrong = [h["Document"] for h in a["Handovers"] for k in h["Photos out"][:1] + (h["Photos in"][:1] if not h["Damage notes"] else [])
         if kind.get(k, k) != own[machine[h["Booking"]]]]
check("a hand-over photo shows the kind of machine that was hired", not wrong, wrong[:5])

# the checker is not a rubber stamp: break the story three ways, each must be caught
S = story.build_story(dt.date(2026, 10, 14))
inv = next(i for i in S["Invoices"] if i["Status"] == "Paid")
inv["Status"] = "Issued"
check("checker catches an invoice status that disagrees with its dates",
      any(inv["Number"] in f for f in story.check_story(S)))
S = story.build_story(dt.date(2026, 10, 14))
h = next(h for h in S["Handovers"] if h["Hours in"] is not None and h["Hours in"] > h["Hours out"] + 5)
h["Hours in"] = h["Hours out"] - 1
check("checker catches a meter that goes backwards", any("Hours in < Hours out" in f or "meter goes back" in f
                                                       for f in story.check_story(S)))
S = story.build_story(dt.date(2026, 10, 14))
x = next(b for b in S["Bookings"] if b["Status"] == "Invoiced")
x["Status"] = "Returned"
check("checker catches an Invoiced booking turned back to Returned",
      any(x["Number"] in f for f in story.check_story(S)))

# the calc rules the seed's formulas must mirror
b = {"From": dt.date(2026, 5, 4), "To": dt.date(2026, 5, 18), "Daily rate": 110.0, "Discount %": 20}
check("Days counts both ends", story.calc_days(b) == 15)
check("Value = days x rate x (1 - discount)", story.calc_value(b) == 1320.0)
check("discount 0 / 10 / 20 and +5 for a framework customer",
      [story.discount_for(n, False) for n in (4, 5, 14, 15)] == [0, 10, 10, 20] and story.discount_for(15, True) == 25)
check("Berlin holidays include Women's Day and Whit Monday 2026",
      story.is_holiday(dt.date(2026, 3, 8)) and story.is_holiday(dt.date(2026, 5, 25)))

print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
sys.exit(1 if FAIL else 0)
