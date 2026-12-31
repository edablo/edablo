#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2728: edablo_update_many saves all records in one request, and still says per record what
was saved, refused, unknown or not tried. An edablo without the route gets one request each.
Run: python3 backend/scripts/test_mcp_update_many.py
"""
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
from skip_policy import skip_import  # noqa: E402

for k in ("EDABLO_TOKEN", "EDABLO_TOKEN_FILE", "EDABLO_MCP_ALLOWED_HOSTS", "EDABLO_MCP_SECRET"):
    os.environ.pop(k, None)
os.environ.update(EDABLO_URL="http://127.0.0.1:1", EDABLO_MCP_TRANSPORT="http")
try:
    sys.path.insert(0, os.path.join(ROOT, "mcp"))
    spec = importlib.util.spec_from_file_location("edablo_mcp_server", os.path.join(ROOT, "mcp", "server.py"))
    srv = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(srv)
except Exception as e:  # noqa: BLE001
    skip_import("test_mcp_update_many", e)

passed = failed = 0


def check(name, ok, detail=""):
    global passed, failed
    passed += bool(ok)
    failed += not ok
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  -- {str(detail)[:400]}"))


SENT, ANSWERS = [], []
ROWS = {i: {"id": i, "Name": f"n{i}"} for i in range(1, 6)}


def api(method, path, body=None, **k):
    SENT.append((method, path.rsplit("/tables/7/", 1)[1], body))
    a = ANSWERS.pop(0) if ANSWERS else {}
    if isinstance(a, Exception):
        raise a
    return a(body) if callable(a) else a


srv._api = api
srv._token = lambda: "t"
srv._table = lambda t: (7, "Orders")
srv._field = lambda tid, k: {"id": 1, "title": k}
srv._loc_ids = lambda tid: set()
srv._primary = lambda tid: {"title": "Name"}
srv._resolve_values = lambda tid, vals: dict(vals)
srv._rows_now = lambda tid, ids: {i: ROWS[i] for i in ids if i in ROWS}
tool = getattr(srv.edablo_update_many, "fn", srv.edablo_update_many)


def save(n, *answers):
    SENT.clear()
    ANSWERS[:] = []
    rows = [{"id": i, "values": {"Name": "new"}} for i in range(1, n + 1)]
    first = tool("7", rows)
    assert first["saved"] is False and not SENT, first
    ANSWERS[:] = answers
    return tool("7", rows, confirm=True)


def said(**status):
    return lambda body: {"rows": [{"id": r["id"], "status": "ok", **status.get(f"r{r['id']}", {})} for r in body["rows"]],
                         "stopped": status.get("stopped")}


NO = srv.EbError("edablo does not answer. The change MAY have been saved", status=504, outcome_unknown=True)

r = save(3, said())
check("three records, one request", [s[:2] for s in SENT] == [("POST", "rows/patch-each")] and r["saved_rows"] == 3 and not r["errors"], (SENT, r))
check("each record keeps its own values", SENT[0][2]["rows"][1] == {"id": 2, "values": {"Name": "new"}}, SENT)

r = save(3, said(r2={"status": "refused", "code": 403, "detail": "No access to one or more fields"}))
check("one refused record is named, the others are saved", r["saved_rows"] == 2 and [e["id"] for e in r["errors"]] == [2]
      and "Not allowed" in r["errors"][0]["error"], r)

r = save(3, said(r2={"status": "unknown", "code": 504, "detail": "x"}, r3={"status": "skipped"}, stopped="unknown"))
check("no answer for one: unknown with a warning, the next not attempted", [u["id"] for u in r["unknown"]] == [2] and "MAY" in r["warning"]
      and [e["id"] for e in r["errors"]] == [3] and "not attempted" in r["errors"][0]["error"] and len(SENT) == 1, r)

r = save(3, NO)
check("no answer at all: every record is unknown, nothing is sent again", len(r["unknown"]) == 3 and r["saved_rows"] == 0 and len(SENT) == 1, r)

r = save(3, said(r3={"status": "skipped"}, stopped="time"), said())
check("out of time: the rest goes in a second request", r["saved_rows"] == 3 and [len(s[2]["rows"]) for s in SENT] == [3, 1], (SENT, r))

r = save(2, said(r1={"status": "skipped"}, r2={"status": "skipped"}, stopped="time"))
check("no progress: it ends and says so", r["saved_rows"] == 0 and len(r["errors"]) == 2 and len(SENT) == 1, r)

r = save(3, srv.EbError("Not found in edablo", status=404), {}, srv.EbError("edablo refused the value", status=422), {})
check("an older edablo: one request per record, as before", [s[0] for s in SENT] == ["POST", "PATCH", "PATCH", "PATCH"]
      and r["saved_rows"] == 2 and [e["id"] for e in r["errors"]] == [2], (SENT, r))

r = save(3, srv.EbError("edablo 500", status=500), {}, {}, {})
check("an error of the server: a part may be stored, so nothing is sent again", len(SENT) == 1 and len(r["unknown"]) == 3
      and r["saved_rows"] == 0 and "MAY" in r["warning"], (SENT, r))

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
