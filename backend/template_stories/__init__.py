# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/template_stories -- T2593: the sample rows of a RICH app template.
#
# A simple template carries its rows in the JSON. A rich one names a story
# ("story": "clinic"): a module here with
#
#   rows(today) -> {table key: [{field key: value}]}
#
# in exactly the notation of the JSON file (dates as "@today-3T09:30", a select as an
# option id, a link as row indexes, a text in every language), so the validator, apply
# and the preview read both the same way. The rows depend on the day, because a story
# has weekdays and seasons: the same day always gives the same rows.
#
# PURE: no database, no disk, no clock. Nothing in this file knows any one business.

import datetime
import functools

from . import agency, clinic, construction, kitchen, production, property as property_story, rental, retreat, service, warehouse

STORIES = {'agency': agency.rows, 'clinic': clinic.rows, 'construction': construction.rows, 'kitchen': kitchen.rows, 'production': production.rows, 'property': property_story.rows, 'rental': rental.rows, 'retreat': retreat.rows, 'service': service.rows,
           'warehouse': warehouse.rows}


@functools.lru_cache(maxsize=8)
def _rows(name, today):
    return STORIES[name](today)


def with_rows(tpl, today=None):
    """The template with the story's rows for `today` in its tables. A template without a
    story (or with an unknown one, which the validator reports) comes back as it is."""
    name = tpl.get('story') if isinstance(tpl, dict) else None
    if not isinstance(name, str) or name not in STORIES:
        return tpl
    rows = _rows(name, today or datetime.date.today())
    return {**tpl, 'tables': [{**t, 'rows': rows.get(t.get('key'), [])} if isinstance(t, dict) else t
                              for t in tpl.get('tables') or []]}
