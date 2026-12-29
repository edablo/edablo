# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/checklist_value.py -- T701: a Checklist cell as readable text.
#
# Twin of frontend/src/utils/checklist.js (parseChecklist / checklistText); both
# sides are tested against scripts/checklist_cases.json. A Checklist field is a
# long_text column whose cell holds [{"id","text","done"}, ...].
#
# STRICT like location_value.py: a text column may hold any JSON, so only a
# non-empty list whose every item is exactly {id?, text: str, done: bool} counts.
# Everything else returns None and the caller keeps the raw string.

import json

_KEYS = {"id", "text", "done"}


def parse_checklist(raw):
    """Checklist cell -> [{"text", "done"}, ...]. None = not a checklist."""
    if not isinstance(raw, str):
        return None
    s = raw.strip()
    if not s.startswith("["):
        return None
    try:
        items = json.loads(s)
    except (ValueError, TypeError, RecursionError):   # T2718: deep nesting is just text
        return None
    if not isinstance(items, list) or not items:
        return None
    for it in items:
        if (not isinstance(it, dict) or not set(it) <= _KEYS
                or not isinstance(it.get("text"), str) or not isinstance(it.get("done"), bool)):
            return None
    return [{"text": it["text"], "done": it["done"]} for it in items]


def checklist_text(raw):
    """Checklist cell -> one line per item with a box sign. None = not a checklist."""
    items = parse_checklist(raw)
    if items is None:
        return None
    return "\n".join(("☑ " if it["done"] else "☐ ") + it["text"] for it in items)
