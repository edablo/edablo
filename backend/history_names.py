# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2446: a free `<epoch_ms>.json` name for a rotational `.history` snapshot.

Page-config, the sidebar and the template apply keep a pre-write copy named
after the millisecond of the write. Two writes inside one millisecond got the
same name, so the second copy overwrote the first and a history step was lost
(rare for a person, a coin-flip for a test or a scripted batch). The name
format stays `<epoch_ms>.json` -- the version list, history_retention.py and the
`<epoch_ms>.meta.json` sidecar all read it -- so a taken name moves to the next
free millisecond instead of changing shape; names keep sorting in write order.
"""
import os
import time


def reserve_snapshot(hist_dir: str) -> str:
    """Create (empty) and return `<hist_dir>/<epoch_ms>.json`, the first free ms
    at or after now. O_EXCL makes the claim atomic, so two processes cannot pick
    the same name either; the caller then overwrites the empty file with the copy."""
    ms = int(time.time() * 1000)
    while True:
        path = os.path.join(hist_dir, f"{ms}.json")
        try:
            os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644))
            return path
        except FileExistsError:
            ms += 1
