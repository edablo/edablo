# SPDX-License-Identifier: AGPL-3.0-or-later
"""One place for "we fell back -- and we are not going to be quiet about it".

A broad `except Exception` that returns a neutral value (0, [], {}, None) is a
LEGITIMATE pattern: a 2FA badge must not break the users list, a DB hiccup must
fail closed rather than open. What is never legitimate is doing it SILENTLY --
the caller then cannot tell a real answer from a failed one, and neither can we.

Two incidents, same shape:
  T944 (2026-08-08) `except: pass` in a recursive walk -> 28 pins indexed
      instead of 36; a pinned form vanished from "usage" and looked unused.
  T985 (2026-08-10) a NameError in the filter engine -> single StatTiles 502'd
      (visible, reported), multi-source tiles quietly rendered 0.0 as a result.

Usage -- keep the fallback, drop the silence:

    from .observability.swallow import swallow
    try:
        ...
    except Exception:
        swallow("automation_deps.automations_using_field", field_id=field_id)
        return []

logging.exception() puts the traceback in the journal AND, via the Sentry
LoggingIntegration (event_level=ERROR), raises a GlitchTip issue -- so a
fallback that fires in production stops being invisible.

swallow() never raises: a helper called from inside an except-block must not
become the next silent failure, nor mask the error it is reporting.
"""

import logging
import threading

_log = logging.getLogger("edablo.swallow")

_lock = threading.Lock()
_counts: dict[str, int] = {}


def swallow(where: str, **ctx) -> None:
    """Record that a fallback path was taken. Call from inside an except block.

    `where` is a stable "module.function" label (grep-able, and the key the
    counter is kept under). `ctx` is whatever makes the line actionable --
    ids, table names -- never secrets, never whole payloads.
    """
    try:
        with _lock:
            _counts[where] = _counts.get(where, 0) + 1
            n = _counts[where]
        bits = " ".join(f"{k}={v!r}" for k, v in ctx.items())
        # T2040: the running count is NOT in the message. GlitchTip groups a log
        # event by its rendered text, so "(#1)", "(#2)", ... "(#25)" were 25
        # issues -- and 25 mails -- for ONE fallback firing 25 times (the
        # wingtip date dropdown, 2026-10-24). The count still reaches the
        # event, as `extra`, and the per-`where` total is swallow_counts().
        _log.exception("[swallow] %s fell back%s", where, f" {bits}" if bits else "",
                       extra={"swallow_count": n})
    except Exception:  # silent-ok: a broken logger must not replace the original error
        pass


def swallowed(where: str, value, **ctx):
    """swallow() that hands the substitute back: `return swallowed("x.y", fallback, id=1)`.

    T1300: for the handler that RETURNS a stand-in instead of dropping the value
    -- the shape that hid T1297, because a well-formed substitute is
    indistinguishable from success. Same log line, same counter; one expression
    so the fallback stays countable in files that cannot grow a line."""
    swallow(where, **ctx)
    return value


def swallow_counts() -> dict:
    """Snapshot of fallback counts since process start, keyed by `where`.
    Read-only view for diagnostics (health payload, ad-hoc inspection)."""
    with _lock:
        return dict(_counts)
