#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_rejected_write_log.py -- T2063.
#
# GlitchTip EDABLO-FRONTEND-34: a row PATCH answered 422 "Date has wrong format"
# and the cause could not be named -- the backend logged timing, not what it had
# sent, and the frontend stack ended in the generic apiPatch. Every user write to
# Baserow (_br_user_write) now prints ONE line on a Baserow 400: the error body +
# the SENT value of the refused fields only. This pins: the line names field and
# value (single row and batch), unrelated fields stay out, a broken body never
# raises, and the transport calls it before translating the error.
#
#   python3 backend/scripts/test_rejected_write_log.py
import contextlib
import io
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)

from backend.observability.rejected_write import log_rejected_write  # noqa: E402

PASS = FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  ok  {}".format(name))
    else:
        FAIL += 1
        print("  FAIL  {}  -- {}".format(name, str(detail)[:300]))


def run(*a):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        log_rejected_write(*a)
    return buf.getvalue()


MSG = "Date has wrong format. Use one of these formats instead: YYYY-MM-DD."
raw = json.dumps({"error": "ERROR_REQUEST_BODY_VALIDATION",
                  "detail": {"Szacunkowa data realizacji": [{"error": MSG, "code": "invalid"}]}})
body = {"Szacunkowa data realizacji": "202-10-30", "Krotki opis": "secret text"}
out = run("PATCH", "/api/database/rows/table/875/1063/?user_field_names=true", body, raw)
check("one [T2063] line is printed", out.count("[T2063]") == 1 and out.count("\n") == 1, out)
check("it names method and path, without the query", "PATCH /api/database/rows/table/875/1063/ " in out, out)
check("it carries Baserow's message", "Date has wrong format" in out, out)
check("it carries the refused field's SENT value", "202-10-30" in out, out)
check("a field Baserow did not refuse stays out of the log", "secret text" not in out, out)

braw = json.dumps({"error": "ERROR_REQUEST_BODY_VALIDATION",
                   "detail": {"items": {"1": {"Kiedy": [{"error": MSG, "code": "invalid"}]}}}})
bbody = {"items": [{"id": 1, "Kiedy": "2026-10-30"}, {"id": 2, "Kiedy": "2026-10-30T09:00:00.000Z", "Opis": "x"}]}
out = run("PATCH", "/api/database/rows/table/875/batch/", bbody, braw)
check("batch: the refused row's value is named by index", "items[1].Kiedy" in out and "2026-10-30T09:00:00.000Z" in out, out)
check("batch: the accepted row's value stays out", "'2026-10-30'" not in out, out)

for label, args in [("a non-JSON body", ("PATCH", "/p", body, "<html>502</html>")),
                    ("no body sent", ("POST", "/p", None, raw)),
                    ("a non-dict detail", ("PATCH", "/p", body, json.dumps({"detail": "nope"}))),
                    ("a junk batch index", ("PATCH", "/p", bbody, json.dumps({"detail": {"items": {"x": {"a": 1}}}})))]:
    try:
        out = run(*args)
        check("{} still prints one line and never raises".format(label), out.count("[T2063]") == 1, out)
    except Exception as e:
        check("{} still prints one line and never raises".format(label), False, e)

# Wiring: the transport logs a 400 BEFORE translating it.
src = open(os.path.join(ROOT, "backend", "baserow_client.py"), encoding="utf-8").read()
fn = src.split("def _br_user_write(", 1)[1].split("\ndef ", 1)[0]
i_log = fn.find("log_rejected_write(method, path, body, _raw)")
i_raise = fn.find("_raise_br_error_body(e.code, _raw)")
check("_br_user_write logs a Baserow 400 ...", i_log > 0 and "if e.code == 400" in fn[max(0, i_log - 60):i_log], fn[i_log - 80:i_log + 60])
check("... before the error is translated", 0 < i_log < i_raise, (i_log, i_raise))

print("\n{} passed, {} failed".format(PASS, FAIL))
raise SystemExit(1 if FAIL else 0)
