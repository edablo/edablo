#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2640 -- the AI helpers know which day it is, in the zone of the person asking.

    python3 backend/scripts/test_ai_today.py

The chat assistant had no date at all and asked the person for it. The other helpers had
the date of the server's zone and no weekday.
"""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
from backend.scripts.skip_policy import skip_import  # noqa: E402

try:
    from backend import (ai_today, router_ai, router_ai_chat, router_ai_fill, router_ai_nlfilter,
                         router_ai_operator, router_automations)
except ImportError as e:
    skip_import("test_ai_today", e)

FAILS = 0


def check(name, cond, extra=""):
    global FAILS
    FAILS += not cond
    print(("ok    " if cond else "FAIL  ") + name + ("" if cond else "  => %s" % (extra,)))


class Req:
    def __init__(self, zone=None):
        self.headers = {"x-time-zone": zone} if zone else {}


# One moment, two days: Saturday evening in New York is Sunday in Warsaw.
AT = dt.datetime(2026, 12, 27, 2, 30, tzinfo=dt.timezone.utc)
line = ai_today.today_line
check("date and weekday in the person's zone", line(Req("Europe/Warsaw"), AT)
      == "Today is 2026-12-27 (Sunday), time zone Europe/Warsaw.", line(Req("Europe/Warsaw"), AT))
check("the same moment is still yesterday in New York", line(Req("America/New_York"), AT)
      == "Today is 2026-12-26 (Saturday), time zone America/New_York.", line(Req("America/New_York"), AT))
server = AT.astimezone()
for label, req in (("no request", None), ("no header", Req()), ("an unknown zone", Req("Mars/Base"))):
    got = line(req, AT)
    check(label + " -> the server's zone, named", got.startswith("Today is " + server.date().isoformat())
          and "of the server, " + server.tzname() in got, got)
check("no clock time: it would break the caching of the conversation",
      line(Req("Europe/Warsaw"), AT) == line(Req("Europe/Warsaw"), AT + dt.timedelta(minutes=7)))

# Every helper, on two different days.
USER = {"tenant_id": "t2640-none", "email": "o@example.com", "role": "owner"}
FIELDS = [{"id": "1", "fid": 1, "key": "field_1", "title": "Due", "uidt": "Date", "model": "datefield", "options": [], "col": "field_1"}]
day = ["2026-12-27"]
real = ai_today.today_line


def fake(request=None, now=None):
    return real(request, dt.datetime.fromisoformat(day[0] + "T11:00:00+00:00"))


for m in (router_ai, router_ai_chat, router_ai_fill, router_ai_nlfilter, router_ai_operator, router_automations):
    m.today_line = fake
W = Req("Europe/Warsaw")
CACHED = {
    "chat, Ask": lambda: router_ai_chat._system(USER, "en", "ask", W),
    "chat, Designer": lambda: router_ai_chat._system(USER, "en", "design", W),
    "filter": lambda: router_ai_nlfilter._system_prompt("Orders", FIELDS, W),
    "operator": lambda: router_ai_operator._operator_system("Orders", FIELDS, W),
    "automation builder": lambda: router_automations._nl_system_prompt("tables", W),
    "formula": lambda: router_ai._formula_system_prompt("Orders", FIELDS, request=W),
    "fill": lambda: router_ai_fill._fill_system_prompt(),
}
for name, build in CACHED.items():
    day[0] = "2026-12-27"
    one = build()
    day[0] = "2026-12-28"
    two = build()
    check(name + ": the part after the breakpoint names the day", "2026-12-27 (Sunday)" in one[1]["text"]
          and "2026-12-28 (Monday)" in two[1]["text"], one[1]["text"][:200])
    check(name + ": the cached part is the same on both days", one[0] == two[0] and "cache_control" in one[0]
          and "2026-12-27" not in one[0]["text"])
day[0] = "2026-12-27"
for name, text in (("rollup formula", router_ai._formula_system_prompt("Orders", FIELDS, agg_values="Price", request=W)),
                   ("automation formula", router_ai._automation_formula_prompt("Orders", 5, FIELDS, "value", request=W)),
                   ("text assistant", router_ai._text_system_prompt(False, W))):
    check(name + ": names the day", "Today is 2026-12-27 (Sunday), time zone Europe/Warsaw." in text)

print("\n%s" % ("%d FAILED" % FAILS if FAILS else "all passed"))
sys.exit(1 if FAILS else 0)
