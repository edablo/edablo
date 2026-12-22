#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2513 -- third audit, errors and limits: one named check per finding (R3-xx-yy).

No database, no network: every outside call is replaced. Each check fails on the code
from before the fix. Run: python3 backend/scripts/test_t2513_findings.py
"""
import asyncio
import io
import json
import os
import sys
import tempfile
import threading
import time
import zipfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)
os.environ.setdefault("BASEROW_URL", "http://localhost")
_TMP = tempfile.mkdtemp(prefix="t2513_")

from fastapi import HTTPException  # noqa: E402

FAILS = []
SECRET = "HTTPConnectionPool(host='10.9.8.7', port=8000): SELECT * FROM database_table_850"
ME = {"tenant_id": "t1", "email": "a@example.org", "roles": ["owner"], "designer": True}


def check(name, cond, detail=""):
    print(("PASS  " if cond else "FAIL  ") + name + ("" if cond else "  -- %s" % (detail,)))
    if not cond:
        FAILS.append(name)


def case(fn):
    """A check that blows up is a failed check, not the end of the run."""
    try:
        fn()
    except Exception as e:   # noqa: BLE001 -- the old code raises here
        check(fn.__name__ + " ran", False, "%s: %s" % (type(e).__name__, str(e)[:160]))


def answer(fn, *a, **k):
    """(status, text) of an HTTPException; (500, ...) for anything else that escapes."""
    try:
        r = fn(*a, **k)
        if asyncio.iscoroutine(r):
            r = asyncio.run(r)
        return 200, r
    except HTTPException as e:
        return e.status_code, str(e.detail)
    except Exception as e:   # noqa: BLE001
        return 500, "%s: %s" % (type(e).__name__, e)


def boom(*_a, **_k):
    raise RuntimeError(SECRET)


def clean(text):
    return "10.9.8.7" not in str(text) and "SELECT" not in str(text)


# ── numbers from a request ───────────────────────────────────────────────────
def r3_02_04_and_siblings():
    from backend.tenant_ids import request_int, number_or_none
    for bad in ("abc", "", None, True, "--5", "\u0665", "1.5", float("nan"), float("inf"), [], "9" * 40):
        st, _ = answer(request_int, bad)
        check("R3-02-04 request_int(%r) is a 422" % (str(bad)[:12],), st == 422, st)
    check("R3-02-04 good numbers pass", [request_int(x) for x in (7, "7", " 7 ", "-3", 7.0)] == [7, 7, 7, -3, 7])
    check("number_or_none answers None, never raises", number_or_none({"a": 1}) is None)


def r3_03_06():
    from backend import router_row_scope as rs, router_aggregate as ra, router_links as rl
    rs.require_owner = lambda *a, **k: None
    rl._perm_is_widget_accessible = lambda *a, **k: True
    for name, fn, args in (("row scope read", rs.get_table_row_scope, ("abc",)),
                           ("row scope write", rs.put_table_row_scope, ("abc", {})),
                           ("footer", ra.aggregate_table, ("abc", {})),
                           ("tab counts", ra.tab_counts, ("abc", {}))):
        st, d = answer(fn, *args, current=ME)
        check("R3-03-06 %s of table 'abc' is a 422" % name, st == 422, (st, d))


# ── error texts ──────────────────────────────────────────────────────────────
def r3_01_03_class():
    from backend.public_errors import public_text, upstream_error
    check("own sentence goes out", public_text(ValueError("Create the key first"), "x") == "Create the key first")
    for e in (RuntimeError(SECRET), KeyError("db_password"), OSError(2, "No such file", "/srv/x")):
        check("R3-01-03 %s is replaced" % type(e).__name__, public_text(e, "general", "t") == "general")
    for bad in ("int('x')", "json.loads('{')", "b'\\xff'.decode()"):
        try:
            eval(bad, {"json": json})   # noqa: S307 -- three literals above
        except ValueError as e:
            check("Python's own ValueError is not ours: " + bad, public_text(e, "general", "t") == "general", str(e))
    got = upstream_error(RuntimeError(SECRET), "The picture could not be uploaded", "t")
    check("R3-01-03 a 502 names no address", got.status_code == 502 and clean(got.detail), got.detail)


def r3_04_04():
    from backend import router_stat as rs
    rs.get_stat = boom
    out = json.loads(rs.get_stat_batch({"queries": [{"tableId": "1"}]}, current=ME).body)["results"][0]
    check("R3-04-04 stat batch hides the database text", clean(out["error"]) and out["status"] == 500, out)

    def ours(**_k):
        raise HTTPException(403, "Not allowed")
    rs.get_stat = ours
    out = json.loads(rs.get_stat_batch({"queries": [{"tableId": "1"}]}, current=ME).body)["results"][0]
    check("R3-04-04 our own refusal is still told", out == {"error": "Not allowed", "status": 403}, out)


def r3_07_01():
    from backend import anthropic_client as ac
    check("R3-07-01 a tool's crash is not told", clean(ac._error_text(RuntimeError(SECRET))))
    check("R3-07-01 a 502 body is not told", clean(ac._error_text(HTTPException(502, SECRET))))
    check("R3-07-01 a 422 with its reasons is told",
          "reason A" in ac._error_text(HTTPException(422, {"errors": ["reason A"]})))
    check("R3-07-01 our ValueError is told", ac._error_text(ValueError("Pick a table")) == "Pick a table")


def r3_11_02():
    src = open(os.path.join(ROOT, "backend", "snapshot_manager.py"), encoding="utf-8").read()
    check("R3-11-02 the label gets no raw exception", "str(e)[:120]" not in src)


def bulk_rows_keep_their_reason():
    from backend.public_errors import bulk_error_text
    check("a refused row keeps its status and reason", bulk_error_text(HTTPException(422, "Bad date"), "t") == "422: Bad date")
    check("a crashed row says nothing internal", clean(bulk_error_text(RuntimeError(SECRET), "t")))


# ── limits and locks ─────────────────────────────────────────────────────────
def r3_04_05():
    from backend import tenant_ids as ti, router_export as rx
    check("R3-04-05 the export shares the footer's cap", getattr(rx, "MAX_SCOPE_ROWS", 0) == ti.MAX_SCOPE_ROWS)
    st, _ = answer(ti.row_ids, list(range(1, ti.MAX_SCOPE_ROWS + 2)), ti.MAX_SCOPE_ROWS, "scopeRowIds")
    check("R3-04-05 one id over the cap is refused", 400 <= st < 500, st)
    src = open(rx.__file__, encoding="utf-8").read()
    check("R3-04-05 membership is a set", "in _scope_set]" in src and "in _scope_ids]" not in src)


def r3_05_05():
    from backend import router_files as rf, public_demo as pd
    rf._require_upload_right = lambda *a, **k: None
    pd.config = lambda t: {"login": "a@example.org", "password": "x"}

    class Req:
        async def json(self):
            return {"url": "http://127.0.0.1/x"}
    st, d = answer(rf.upload_user_file_from_url, Req(), current=ME)
    check("R3-05-05 the public demo fetches no link", st == 403, (st, d))


def r3_05_06():
    from backend import xlsx_fit, thumbnail_prewarm as tp, router_thumbnail as rt
    import openpyxl
    wb = openpyxl.Workbook()
    wb.active["A1"] = "x"
    buf = io.BytesIO()
    wb.save(buf)
    data = buf.getvalue()
    check("R3-05-06 a normal workbook is fitted by both",
          tp._fit_spreadsheet_width(data) != data and rt._fit_spreadsheet_width(data) != data)
    xlsx_fit.XLSX_FIT_MAX_BYTES = 10
    check("R3-05-06 past the cap both leave it alone",
          tp._fit_spreadsheet_width(data) == data and rt._fit_spreadsheet_width(data) == data)
    b = io.BytesIO()
    zipfile.ZipFile(b, "w").close()
    check("not a workbook: unchanged", tp._fit_spreadsheet_width(b.getvalue()) == b.getvalue())


def r3_05_08():
    from backend import router_import_presets as ip
    ip.import_presets_dir = lambda t: _TMP
    ip._require_design = lambda u: None
    ip.require_table_in_tenant = lambda *a, **k: None
    real = ip._load_presets

    def slow(*a):
        out = real(*a)
        time.sleep(0.03)
        return out
    ip._load_presets = slow
    body = {"name": "p", "columns": [{"header": "A", "field_key": "field_1", "index": 0}]}
    ts = [threading.Thread(target=answer, args=(ip.create_preset, 5, dict(body)), kwargs={"_user": ME}) for _ in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    kept = real("t1", 5)
    check("R3-05-08 eight saves at once keep eight presets", len(kept) == 8, len(kept))


def r3_06_01():
    from backend import geo_common as g
    src = open(g.__file__, encoding="utf-8").read()
    check("R3-06-01 the cache uses the shared atomic writer", "write_json_atomic(p, data" in src and "getpid()" not in src)


def r3_10_02():
    from backend import copy_store as cs, copy_daily as cd, copy_import_job as cj
    log = []

    class Cur:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def execute(self, q, *a): log.append(q)

    class Conn:
        fail = False
        def __enter__(self): return self
        def __exit__(self, t, *a):
            if t is None and Conn.fail:
                raise RuntimeError("commit failed")
            return False
        def cursor(self): return Cur()
        def close(self): pass
    cs._conn = lambda: Conn()
    Conn.fail = True
    answer(cs.ensure_tables, Cur())
    n = len(log)
    Conn.fail = False
    cs.ensure_tables(Cur())
    check("R3-10-02 a failed commit does not raise the flag", n > 0 and len(log) == 2 * n, (n, len(log)))
    for mod in (cd, cj):
        mod._ensure(Cur())
    n = len(log)
    for _ in range(5):
        cs.ensure_tables(Cur()), cd._ensure(Cur()), cj._ensure(Cur())
    check("R3-10-02 after that: no DDL and no shared lock", len(log) == n, len(log) - n)


def r3_13_01():
    from backend import validate as v
    check("R3-13-01 ids: words, '--5' and other digits are left out",
          v._ids_from([{"id": "abc"}, "--5", "\u0665", {"id": 7}, "8"]) == [7, 8])
    f = {"option_ids": {5}, "option_values": {"x"}}
    st, d = answer(v._select_ok, "--5", f)
    check("R3-13-01 select '--5' is refused, not a crash", (st, d) == (200, False), (st, d))
    st, d = answer(v._validate_field, None, {"model": "linkrowfield", "link_target": 1, "read_only": False}, {"id": "abc"})
    check("R3-13-01 a link to record 'abc' is a named error",
          st == 200 and d and "linked_not_found" in json.dumps(d), (st, d))


def r3_13_08():
    from backend import usage_traffic as ut
    good = {"ts": 1500, "request": {"host": "northwind.example.com"}, "size": 100, "bytes_read": 10}
    lines = [dict(good, size="many"), dict(good, bytes_read=[1]), 7, dict(good, request="x"), good]
    p = os.path.join(_TMP, "access.log")
    with open(p, "w") as fh:
        fh.write("\n".join(json.dumps(x) for x in lines) + "\n")
    out = ut.count_window([p], 1000, 2000, {"northwind": "northwind"})
    check("R3-13-08 odd lines are skipped and the good one counts",
          out.get("northwind") == {"requests": 1, "bytes": 110}, out)


def r3_01_02():
    from backend import invite_tokens as it, tenant_manager as tm
    shared = {"tenant": "field_1", "email": "field_2", "invite": "field_3", "invite_exp": "field_4"}
    tm.tenant_users_table = lambda t: (850, shared)
    check("R3-01-02 the scan of the shared table is gone", not hasattr(it, "_scan_table_invite"))
    st, _ = answer(it.create_for_row, 1, "t1", 850, shared)
    check("R3-01-02 no link is minted into the shared table", st == 500)
    check("R3-01-02 no link is read from it", it.peek("tok", "t1") is None)
    check("R3-01-02 no link is burned in it", it.consume("tok", "t1", 1) is False)


for fn in (r3_02_04_and_siblings, r3_03_06, r3_01_03_class, r3_04_04, r3_07_01, r3_11_02,
           bulk_rows_keep_their_reason, r3_04_05, r3_05_05, r3_05_06, r3_05_08, r3_06_01,
           r3_10_02, r3_13_01, r3_13_08, r3_01_02):
    case(fn)
print("\ntest_t2513_findings: %d failed" % len(FAILS))
sys.exit(1 if FAILS else 0)
