# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2605 -- what the web server may write about a request.

Some addresses are a key by themselves (a form link, an invitation, a webhook, a signed
file link), and a query can carry a search text. The filter shortens the address before
uvicorn formats the line; client, method, route, status and time stay as they were, so
the shape of a line does not change.

It sits on uvicorn's own loggers and is installed by backend/main.py, so every start
command gets it: `python3 -m uvicorn`, systemd, the self-hosted image.
"""
import logging
import re

HIDDEN = "[hidden]"
# The segment after one of these is a key.
_KEY_AFTER = re.compile(r"(/(?:public-form|f|invite|webhooks?|webhook-test|mcp|newsletter/(?:confirm|unsubscribe))/)(?!\[hidden\])[^/?]+", re.I)
# Safety net for a route nobody listed: a long segment mixing letters and digits.
_OPAQUE = re.compile(r"(?<=/)(?=[^/]*\d)(?=[^/]*[A-Za-z])[^/]{20,}")
_ASSETS = "/panel/assets/"      # build files: long names, public
# Ids that scripts/check_widget_gates_tenant.py reads from the log.
_QUERY_KEEP = frozenset({"pageId", "widgetId", "recordTableId", "tableId"})
_ID = re.compile(r"[\w.:-]{1,80}\Z")


def safe_address(address):
    path, mark, query = str(address).partition("?")
    path = _KEY_AFTER.sub(r"\1" + HIDDEN, path)
    if not path.startswith(_ASSETS):
        path = _OPAQUE.sub(HIDDEN, path)
    if not mark:
        return path
    parts = query.split("&")
    kept = [p for p in parts if p.partition("=")[0] in _QUERY_KEEP and _ID.match(p.partition("=")[2])]
    if len(kept) < len(parts):
        kept.append(HIDDEN)
    return path + "?" + "&".join(kept)


class AddressFilter(logging.Filter):
    """uvicorn.access: (client, method, address, http version, status).
    uvicorn.error, WebSocket lines: (client, address[, status])."""

    def filter(self, record):
        args = record.args
        at = None
        if isinstance(args, tuple):
            if record.name == "uvicorn.access":
                at = 2
            elif "WebSocket" in str(record.msg):
                at = 1
        if at is not None and len(args) > at:
            record.args = args[:at] + (safe_address(args[at]),) + args[at + 1:]
        return True


def install():
    for name in ("uvicorn.access", "uvicorn.error"):
        logger = logging.getLogger(name)
        if not any(isinstance(f, AddressFilter) for f in logger.filters):
            logger.addFilter(AddressFilter())
