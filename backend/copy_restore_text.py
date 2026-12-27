# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2654 -- what the server says about restoring a copy: one table for writing and for reading.

The row (panel.copy_uploads.error) and the logs hold the English sentence. The panel shows it in
the reader's language, so on the way out a sentence is turned into {code, params} (errors.<code>
in common.json, resolveErrPayload in client.js). Rows written before T2654 say "upload": OLD.
A text with a sentence that is not here (a damaged file, a full disk) stays English as a whole.
"""
from __future__ import annotations

import re

SAY = {
    "copy_restore_busy": "A copy is being restored already",
    "copy_restore_missing": "This restore does not exist",
    "copy_restore_restarted": "The server was restarted during the restore, so it was undone. Start again.",
    "copy_restore_restarted_check": "The server was restarted during the check. Start again.",
    "copy_restore_no_backup": "The copy of the present state is not complete, so nothing was restored. Try again.",
    "copy_restore_failed": "The restore did not work ({kind}).",
    "copy_restore_unchanged": "Nothing was changed.",
    "copy_restore_leftover": "Not everything could be removed: {what}",
}
OLD = {
    "copy_restore_restarted": "The server was restarted during the upload, so it was undone. Start again.",
    "copy_restore_no_backup": "The copy of the present state is not complete, so nothing was uploaded. Try again.",
    "copy_restore_failed": "The upload did not work ({kind}).",
}
_PARAM = {"kind": r"(?P<kind>\w+)", "what": r"(?P<what>.+)"}


def say(code, **params):
    return SAY[code].format(**params)


def _pattern(text):
    parts = re.split(r"\{(\w+)\}", text)
    return re.compile("".join(_PARAM[p] if i % 2 else re.escape(p) for i, p in enumerate(parts)), re.S)


_READ = [(code, _pattern(text)) for table in (SAY, OLD) for code, text in table.items()]


def parts(text):
    """[{code, params}] of a text made of our sentences; None when any of it is not ours."""
    out, at = [], 0
    text = (text or "").strip()
    while at < len(text):
        hit = next(((c, m) for c, m in ((c, p.match(text, at)) for c, p in _READ) if m), None)
        if not hit:
            return None
        code, m = hit
        out.append({"code": code, "params": {**m.groupdict(), "message": m.group(0)}})
        at = m.end()
        while at < len(text) and text[at] == " ":
            at += 1
    return out or None


def detail(text):
    """The detail of an HTTP answer: coded when it is one sentence of ours, else the text."""
    found = parts(text)
    return found[0] if found and len(found) == 1 else text
