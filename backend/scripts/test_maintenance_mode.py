#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_maintenance_mode.py -- T1993.

Pins the three decisions of backend/maintenance.py that fail quietly:

  * PRESENCE of the flag file is the switch. An empty or unreadable file must
    still be ON -- otherwise a half-written flag re-opens writes mid-restart.
  * Only MUTATIONS are refused (423); reads pass, so the panel stays usable.
  * The gate lives in BOTH Baserow write transports. A route list would block
    the many read-POSTs (aggregate, pivot, export...) or miss the next write
    route, so the source check below is the contract, not a style test.

No app, no database: the module is pure apart from the probe, which is not
exercised here (it needs a live Baserow; verified on the host instead).

Run: python3 backend/scripts/test_maintenance_mode.py
"""
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

_TMP = tempfile.mkdtemp(prefix="t1993-")
FLAG = os.path.join(_TMP, "maint.json")
os.environ["EDABLO_MAINTENANCE_FILE"] = FLAG

_STRICT = os.environ.get("EDABLO_STRICT_IMPORTS") == "1"
try:
    from backend import maintenance as m
    from fastapi import HTTPException
except Exception as e:                                   # noqa: BLE001
    print(f"{'FAIL' if _STRICT else 'SKIP'} test_maintenance_mode: import unavailable ({e})")
    sys.exit(1 if _STRICT else 0)

FAILS = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else "  => " + str(detail)[:300]))
    if not cond:
        FAILS.append(name)


def fresh():
    """Drop the 1 s stat cache so each step reads the file system."""
    m._cache.update({"checked": 0.0, "mtime": None, "state": None})


def refused(method):
    try:
        m.guard_write(method)
        return None
    except HTTPException as e:
        return e


check("the env override is honoured", m.MAINT_FILE == FLAG, m.MAINT_FILE)

# ---- OFF ---------------------------------------------------------------------
fresh()
check("no file -> state() is None", m.state() is None)
check("no file -> a POST passes", refused("POST") is None)

# ---- ON, with a message ------------------------------------------------------
with open(FLAG, "w", encoding="utf-8") as f:
    f.write('{"msg": "Baserow upgrade", "since": "2026-10-22T20:00:00+01:00"}')
fresh()
s = m.state()
check("file present -> ON", bool(s) and s.get("on") is True, s)
check("...carrying its message", (s or {}).get("msg") == "Baserow upgrade", s)
for meth in ("POST", "PATCH", "PUT", "DELETE", "post"):
    e = refused(meth)
    check(f"{meth} is refused with 423", e is not None and e.status_code == 423, e)
e = refused("POST")
check("...with a {code, params} detail (T2150: the client translates errors.maintenance_on; params.message keeps the English)",
      e is not None and isinstance(e.detail, dict) and e.detail.get("code") == "maintenance_on"
      and "maintenance" in str((e.detail.get("params") or {}).get("message", "")).lower(), e and e.detail)
check("...and a Retry-After header", e is not None and (e.headers or {}).get("Retry-After"), e and e.headers)
for meth in ("GET", "HEAD", "OPTIONS", None):
    check(f"{meth} still passes (read-only, not offline)", refused(meth) is None)

# ---- presence is the switch --------------------------------------------------
with open(FLAG, "w", encoding="utf-8") as f:
    f.write("")
fresh()
check("an EMPTY file is still ON", m.state() is not None)
with open(FLAG, "w", encoding="utf-8") as f:
    f.write("{not json")
fresh()
check("an unreadable file is still ON", m.state() is not None)
check("...and still refuses writes", refused("PATCH") is not None)

# ---- OFF again ---------------------------------------------------------------
os.remove(FLAG)
fresh()
check("file removed -> OFF", m.state() is None)
check("CONTROL: the same POST passes again", refused("POST") is None)

# ---- the gate sits in both transports ---------------------------------------
def src(rel):
    return open(os.path.join(ROOT, rel), encoding="utf-8").read()


def body_of(text, head):
    i = text.index(head)
    j = text.find("\ndef ", i + 1)
    return text[i:j if j != -1 else len(text)]


bc = body_of(src("backend/baserow_client.py"), "def _br_user_write(")
check("row-write transport (_br_user_write) calls guard_write",
      "maintenance.guard_write(method)" in bc)
check("...BEFORE the request is built",
      "maintenance.guard_write(method)" in bc and bc.index("guard_write") < bc.index("urllib.request.Request("))
ba = body_of(src("backend/baserow_admin.py"), "def _br_j(")
check("admin/schema transport (_br_j) calls guard_write",
      "guard_write(method)" in ba and ba.index("guard_write") < ba.index("urlopen("))

os.rmdir(_TMP)
print()
if FAILS:
    print("FAILED %d:" % len(FAILS))
    for f in FAILS:
        print("  - " + f)
    sys.exit(1)
print("maintenance mode OK")
