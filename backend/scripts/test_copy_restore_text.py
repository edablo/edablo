#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2654 -- the server says "restore", in the reader's language, and an old snapshot keeps being shown right.

  A. every sentence comes back from its text as the same code, alone and joined as the job joins them
  B. rows and sentences from before the ticket ("upload") get the present code
  C. a text with anything else in it stays as it is
  D. every code has a sentence in all five languages, with the same parameters, and none says upload
  E. the routes answer with the code
  F. a snapshot under the old name is listed, and named in the restore preview, by the new one
"""
import json
import os
import re
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from fastapi import HTTPException  # noqa: E402

from backend import copy_restore_text as crt, restore_preview, router_copy_uploads as ru, snapshot_manager as sm  # noqa: E402
from backend.copy_store import CopyBusy  # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else " -- %s" % (detail,)))
    if not cond:
        FAILS.append(name)


def codes(text):
    return [p["code"] for p in crt.parts(text) or []]


GIVE = {"kind": "OperationalError", "what": "Orders (2026-12-27); page Start"}
for code in crt.SAY:
    text = crt.say(code, **GIVE)
    got = crt.parts(text)
    check("A " + code, codes(text) == [code] and got[0]["params"]["message"] == text, got)
for code, tail in (("copy_restore_failed", "copy_restore_unchanged"), ("copy_restore_no_backup", "copy_restore_unchanged"),
                   ("copy_restore_failed", "copy_restore_leftover")):
    text = "%s %s" % (crt.say(code, **GIVE), crt.say(tail, **GIVE))
    check("A %s + %s" % (code, tail), codes(text) == [code, tail], crt.parts(text))
check("A the parameters arrive", crt.parts(crt.say("copy_restore_leftover", **GIVE))[0]["params"]["what"] == GIVE["what"])

for code, old in crt.OLD.items():
    text = old.format(**GIVE) + " Nothing was changed."
    check("B " + code, "upload" in text and codes(text) == [code, "copy_restore_unchanged"], crt.parts(text))

for text in (None, "", "The copy is damaged: data/x.json Nothing was changed.", "Nothing was changed. And more"):
    check("C %r" % text, crt.parts(text) is None and crt.detail(text) == text, crt.parts(text))

for lang in ("en", "pl", "de", "es", "it"):
    with open(os.path.join(_ROOT, "frontend/src/i18n/locales", lang, "common.json"), encoding="utf-8") as f:
        said = json.load(f)["errors"]
    bad = [c for c, t in crt.SAY.items() if not said.get(c)
           or set(re.findall(r"\{\{(\w+)\}\}", said[c])) != set(re.findall(r"\{(\w+)\}", t))
           or re.search(r"upload|hochgeladen|wgr|przesł|sub(ir|id)|caric", said[c], re.I)]
    check("D " + lang, not bad, bad)
    with open(os.path.join(_ROOT, "frontend/src/i18n/locales", lang, "copies.json"), encoding="utf-8") as f:
        kept = json.load(f)["put"]["kept"]
    check("D %s: the report names the snapshot as the list does" % lang, sm.BEFORE_COPY in kept, kept)


def answer(error):
    def fail():
        raise error
    try:
        ru._do(fail)
    except HTTPException as e:
        return e.status_code, e.detail


busy = answer(CopyBusy(crt.say("copy_restore_busy")))
check("E busy", busy[0] == 409 and busy[1]["code"] == "copy_restore_busy" and "restored" in busy[1]["params"]["message"], busy)
gone = answer(LookupError(crt.say("copy_restore_missing")))
check("E missing", gone[0] == 404 and gone[1]["code"] == "copy_restore_missing", gone)
check("E any other text as before", answer(CopyBusy("This is not possible now")) == (409, "This is not possible now"))


class Cur:
    def __init__(self, row):
        self.row = row

    def execute(self, *a):
        pass

    def fetchone(self):
        return self.row


def listed(label):
    return sm._row_to_dict((1, "acme", "snap_x", label, None, "ann", 1, 2, 3, "ready", False))["label"]


OLD_NAME = "Before uploading a copy"
check("F the list", listed(OLD_NAME) == sm.BEFORE_COPY == "Before restoring a copy", listed(OLD_NAME))
check("F a failed one keeps its reason", listed(OLD_NAME + " — Stopped after 30 minutes") == sm.BEFORE_COPY + " — Stopped after 30 minutes")
check("F the restore preview", restore_preview._point_meta(Cur((OLD_NAME, None)), "acme", "snap_x")["label"] == sm.BEFORE_COPY)
check("F other names stay", [listed(x) for x in ("", None, "Before uploading a copy of March", "Before restore · table 5")]
      == ["", "", "Before uploading a copy of March", "Before restore · table 5"])

print("\n%s" % ("ALL PASS" if not FAILS else "FAILED: %d" % len(FAILS)))
sys.exit(bool(FAILS))
