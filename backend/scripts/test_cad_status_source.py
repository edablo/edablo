#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_cad_status_source.py -- T2431 point 6: the CAD derivative
queue takes a file's type and size from Baserow's record of the upload
(core_userfile), never from the query string.

Before: GET /api/cad/derivative/status?name=<small .jpg>&label=fake.step&size=25000000
queued a heavy OpenCascade job, and ?size=9999999999 on a real STEP wrote `too_large`
into the GLOBAL derivative cache, so nobody could view that model any more.
    python3 backend/scripts/test_cad_status_source.py
"""
import os, sys, tempfile
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
_TMP = tempfile.mkdtemp(prefix="cadsrc-")
os.environ["EDABLO_CAD_DIR"] = _TMP              # read at import time by cad_derivative
from backend.scripts.skip_policy import skip_import  # noqa: E402
try:
    from fastapi import HTTPException
    from backend import cad_derivative as cd
    from backend import router_cad
    from backend.pg import PgError
except Exception as e:   # noqa: BLE001 -- a missing dependency is a skip, not a failure
    skip_import("test_cad_status_source", e)

for d in ("py/OCP", "node/node_modules/gltfpack", "cache", "queue", "work"):
    os.makedirs(os.path.join(_TMP, d), exist_ok=True)

passed = failed = 0
def ok(label, cond, extra=''):
    global passed, failed
    passed += bool(cond); failed += (not cond)
    print(("PASS" if cond else "FAIL") + "  " + label + (("  => " + str(extra)) if (extra and not cond) else ""))

JPG = "smallJpg_" + "a" * 64 + ".jpg"
STEP = "bigStep_" + "b" * 64 + ".step"
NOEXT = "oldImport_" + "c" * 64 + "."
GONE = "deleted_" + "d" * 64 + ".step"
REGISTRY = {   # (unique, sha) -> (size, original_extension, original_name)
    ("smallJpg", "a" * 64): (40_000, "jpg", "photo.jpg"),
    ("bigStep", "b" * 64): (30 * cd.MB, "step", "frame.step"),
    ("oldImport", "c" * 64): (30 * cd.MB, "", "attachment"),
}
DB_DOWN = [False]

class Cur:
    def execute(self, sql, params):
        assert "core_userfile" in sql and "deleted_at IS NULL" in sql
        self.row = REGISTRY.get(tuple(params))
    def fetchone(self):
        return self.row
class Conn:
    def cursor(self):
        if DB_DOWN[0]:
            raise PgError("down")
        return Cur()
    def close(self):
        pass

router_cad.pg_connect = lambda: Conn()
router_cad._check_thumb_token = lambda *a, **k: None   # the token gate has its own tests

def status(name, label="", size=0):
    try:
        return router_cad.derivative_status(name=name, label=label, size=size, sig="", exp="", current={})
    except HTTPException as e:
        return e.status_code

def clear():
    for d in ("cache", "queue"):
        for f in os.listdir(os.path.join(_TMP, d)):
            os.remove(os.path.join(_TMP, d, f))

# -- the audit's payloads, exactly
clear()
r = status(JPG, label="fake.step", size=25_000_000)
ok("small .jpg + ?label=fake.step&size=25000000 is refused", r == 400, r)
ok("... and nothing was queued", not os.listdir(os.path.join(_TMP, "queue")))

clear()
r = status(STEP, label="frame.step", size=9_999_999_999)
ok("real STEP + ?size=9999999999 is queued by its REAL size", isinstance(r, dict) and r.get("status") == "queued", r)
ok("... and `too_large` was NOT written to the global cache", cd.status(STEP).get("status") != "too_large", cd.status(STEP))
st = cd.read_state(STEP)
ok("... the queued job carries the stored size and name", st.get("src_bytes") == 30 * cd.MB and st.get("label") == "frame.step", st)

clear()
r = status(STEP, label="frame.step", size=1)
ok("a too-SMALL client size cannot turn a big STEP into not_needed", isinstance(r, dict) and r.get("status") == "queued", r)

# -- a cache already poisoned before the fix heals on the next view
clear()
cd.write_state(STEP, {"status": "too_large", "name": STEP, "src_bytes": 9_999_999_999, "finished_at": 0})
r = status(STEP)
ok("a previously poisoned too_large entry is re-evaluated from the record", isinstance(r, dict) and r.get("status") == "queued", r)

# -- extensionless record: the visible label is the only type signal, size still stored
clear()
r = status(NOEXT, label="assembly.step", size=1)
ok("extensionless upload with a .step label is queued with the STORED size",
   isinstance(r, dict) and r.get("status") == "queued" and cd.read_state(NOEXT).get("src_bytes") == 30 * cd.MB, r)
clear()
r = status(NOEXT, label="assembly.pdf")
ok("extensionless upload without a STEP label is refused", r == 400, r)

# -- unknown / deleted file, malformed name, database down
ok("a deleted or unknown file is 404", status(GONE, label="x.step") == 404)
ok("a name that is not {unique}_{sha256}.ext is 404", status("notabaserowname.step", label="x.step") == 404)
DB_DOWN[0] = True
ok("registry unreachable -> 503, never a fallback to the client's numbers", status(STEP, size=50 * cd.MB) == 503)
DB_DOWN[0] = False

print("\n%d passed, %d failed" % (passed, failed))
sys.exit(1 if failed else 0)
