# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2513 -- what a caller may read about a failure.

Our own sentences ("Create the key first") are written for the reader and go out.
Everything else -- a library's message with an internal address, a SQL statement, a
file path -- stays in the log, and the reader gets a general sentence. pg.refuse_db is
the same rule for a database error; this is the one for the rest.

scripts/check_raw_error_text.py (lint + CI) finds places that skip it.
"""
import json
import logging
import os
import sys

from fastapi import HTTPException

from .observability.swallow import swallow

_log = logging.getLogger("edablo.public_errors")
_BACKEND = os.path.dirname(os.path.abspath(__file__))
_PYTHON_OWN = ("invalid literal for", "could not convert string")   # int("x"), float("x")


def _ours(exc, own):
    """Was this message written by us, for a person?"""
    if own and isinstance(exc, own):
        return True
    if not isinstance(exc, ValueError):
        return False
    cls = type(exc)
    if cls is ValueError:
        return not str(exc).startswith(_PYTHON_OWN)
    # a subclass counts only when it is ours: JSONDecodeError and UnicodeDecodeError are not
    path = getattr(sys.modules.get(cls.__module__), "__file__", None) or ""
    return os.path.abspath(path).startswith(_BACKEND + os.sep)


def public_text(exc, fallback, where=None, *, own=(), http_below=600, **ctx):
    """The text of `exc` when it is ours, else `fallback`.

    `where` logs the hidden error (swallow: traceback + tracker); leave it out only when
    the caller has already logged. `own` = further classes whose text is ours. An
    HTTPException is an answer already; `http_below=500` hides the outage ones too."""
    if isinstance(exc, HTTPException):
        if exc.status_code < http_below:
            d = exc.detail
            return d if isinstance(d, str) else json.dumps(d, ensure_ascii=False, default=str)
    elif _ours(exc, own):
        return str(exc)
    if where:
        swallow(where, error=str(exc)[:500], **ctx)
    return fallback


def error_kind(exc):
    """The one thing about a failed call to another service a reader can act on."""
    reason = getattr(exc, "reason", exc)          # urllib wraps the real one
    if isinstance(reason, TimeoutError) or "timed out" in str(exc).lower():
        return "timed out"
    return "no connection" if isinstance(exc, OSError) else "unexpected answer"


def upstream_error(exc, text, where, status=502):
    """`raise upstream_error(e, "The picture could not be uploaded", "module.func")`.

    A fixed sentence plus error_kind; the raw message goes to the log as a WARNING: a 5xx
    is reported by itself, and an ERROR here would make two issues of one failure. An
    HTTPException on its way out is handed back untouched."""
    if isinstance(exc, HTTPException):
        return exc
    _log.warning("%s: %s: %s", where, type(exc).__name__, str(exc)[:500])
    return HTTPException(status, "%s (%s)" % (text, error_kind(exc)))


def log_answer(where, status, body):
    """What another service answered, for the log only."""
    _log.warning("%s: HTTP %s: %s", where, status, str(body)[:500])


def bulk_error_text(exc, where):
    """One failed row or chunk of a bulk write. An HTTPException keeps its str()
    ("422: ..."), the form the panel and the job rows have always shown."""
    if isinstance(exc, HTTPException):
        return str(exc)
    return public_text(exc, "The server could not write this", where)
