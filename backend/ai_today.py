# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2640 -- the one sentence that tells an AI helper which day it is.

A model has no clock. Without this line it asks "what is today's date?" or guesses,
and "overdue", "this week", "by Friday" become guesses with it.

WHOSE today: the zone of the person's browser (the header X-Time-Zone, the source the
printed sheets and the app templates read). Without a request, or with a zone this
server does not know, it is the server's own zone, and the sentence names it.

The sentence changes every day, so it belongs AFTER the cache breakpoint
(anthropic_client.cached_system, `volatile`). It carries no clock time on purpose: a
sentence that changed every minute would sit in front of the conversation and undo the
caching of its earlier messages.
"""
import datetime as _dt
from zoneinfo import ZoneInfo

from .router_pdf import _print_tz

_DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def today_line(request=None, now=None):
    """'Today is 2026-12-27 (Sunday), time zone Europe/Warsaw.' `now` (aware) is for tests."""
    now = now or _dt.datetime.now(_dt.timezone.utc)
    name = _print_tz(request) if request is not None else ""
    if name:
        local = now.astimezone(ZoneInfo(name))
    else:
        local = now.astimezone()
        name = "of the server, " + (local.tzname() or "UTC")
    return "Today is %s (%s), time zone %s." % (local.date().isoformat(), _DAYS[local.weekday()], name)
