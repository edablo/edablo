#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2481: four beta error reports (GlitchTip #394-#399) that were ANSWERS, not faults.

#394 a printed STAT tile with no table -> int('') ValueError, swallowed into GlitchTip.
#395 deleting a table already in Baserow's trash -> Baserow 404 surfaced as a 502.
#398/#399 option list of a missing field -> Baserow 404 as a 502 (the tenant guard
     that now answers first landed in T2462; this covers the trashed-table gap).
#396/#397 the satellite provider refusing us -> a RAISED 502 per tile = an error event.

Exercises the real functions with the network and database stubbed out.
"""
import io
import json
import os
import sys
import urllib.error

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))

PASS = FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  ok  %s" % name)
    else:
        FAIL += 1
        print("FAIL  %s%s" % (name, ("\n      " + detail) if detail else ""))


from backend.scripts.skip_policy import skip_import  # noqa: E402  -- T1507

try:
    from fastapi import HTTPException
    from backend import pdf_stat, router_stat, row_access, baserow_admin, router_map_tiles as mt
except Exception as e:                       # pragma: no cover - env-dependent
    skip_import("test_t2481_glitchtip_answers", e)

print("T2481 GlitchTip #394-#399")

# ---- #394: STAT tile with no table --------------------------------------------
swallowed = []
pdf_stat.swallow = lambda where, **ctx: swallowed.append((where, ctx))
calls = []
real_get_stat = router_stat.get_stat


def fake_get_stat(**kw):
    calls.append(kw)
    raise HTTPException(404, "Table not found")


router_stat.get_stat = fake_get_stat
W = {'id': 'w_stat', 'type': 'stat', 'config': {}}
for tid in ('', None, '  '):
    calls.clear(); swallowed.clear()
    out = pdf_stat._render_stat(W, {'query': {'tableId': tid}}, {'tenant_id': 'sandbox'}, 'pg')
    check("empty tableId %r -> placeholder, server not asked, nothing reported" % (tid,),
          'Stat not configured' in out and not calls and not swallowed, out[:120])

calls.clear(); swallowed.clear()
# T2493: the table is the WIDGET's; the one the browser names no longer counts.
W['config'] = {'tableId': 1990}
out = pdf_stat._render_stat(W, {'query': {'tableId': '1990'}}, {'tenant_id': 'sandbox'}, 'pg')
check("404 from get_stat (table gone) -> placeholder, nothing reported",
      'Value unavailable' in out and len(calls) == 1 and not swallowed, repr(swallowed))


def boom(**kw):
    raise HTTPException(400, "filters is not valid JSON")


router_stat.get_stat = boom
swallowed.clear()
out = pdf_stat._render_stat(W, {'query': {'tableId': '5'}}, {'tenant_id': 'sandbox'}, 'pg')
check("400 (we built a bad request) is still reported", len(swallowed) == 1 and 'Value unavailable' in out)


def crash(**kw):
    raise TypeError("signature drift")


router_stat.get_stat = crash
swallowed.clear()
pdf_stat._render_stat(W, {'query': {'tableId': '5'}}, {'tenant_id': 'sandbox'}, 'pg')
check("a real crash is still reported", len(swallowed) == 1)
router_stat.get_stat = real_get_stat

for bad in ('', 'abc', None):
    try:
        row_access.require_table_read({'tenant_id': 'sandbox'}, bad)
        check("require_table_read(%r) refuses" % (bad,), False, "no exception")
    except HTTPException as exc:
        check("require_table_read(%r) -> 404, not a ValueError" % (bad,), exc.status_code == 404)
    except Exception as exc:  # noqa: BLE001 -- the assertion IS that nothing else escapes
        check("require_table_read(%r) -> 404, not a ValueError" % (bad,), False, repr(exc))

# ---- #395 / #399: Baserow 404 behind a passed guard ---------------------------
import backend.maintenance as _maint  # noqa: E402
_maint.guard_write = lambda method: None
baserow_admin._admin_jwt = lambda: "jwt"


def http_error(code, body):
    def opener(req, timeout=None):
        raise urllib.error.HTTPError(req.full_url, code, "x", {}, io.BytesIO(json.dumps(body).encode()))
    return opener


baserow_admin.urllib.request.urlopen = http_error(404, {"error": "ERROR_TABLE_DOES_NOT_EXIST"})
try:
    baserow_admin._br_j("/api/database/tables/1990/", method="DELETE", raise_400_as_422=True,
                        not_found="Table not found")
    check("not_found: Baserow 404 -> our 404", False, "no exception")
except HTTPException as exc:
    check("not_found: Baserow 404 -> our 404", exc.status_code == 404 and exc.detail == "Table not found",
          "%s %s" % (exc.status_code, exc.detail))
try:
    baserow_admin._br_j("/api/database/tables/1990/")
except HTTPException as exc:
    check("without not_found a Baserow 404 stays 502 (no caller changed)", exc.status_code == 502)
baserow_admin.urllib.request.urlopen = http_error(400, {"error": "ERROR_USER_NOT_IN_GROUP"})
try:
    baserow_admin._br_j("/api/database/fields/1/", not_found="Field not found")
except HTTPException as exc:
    check("not_found does not swallow other refusals (400 stays 502)", exc.status_code == 502)

# ---- #396 / #397: satellite provider down -------------------------------------
mt._variant_or_404 = lambda v, t: None
mt._viewport_rate.require = lambda *a, **k: None
mt._user_rate.require = lambda *a, **k: None


def unavailable(*a, **k):
    raise mt.ImageryUnavailable("status 403")


mt.viewport_info = unavailable
mt.fetch_tile = unavailable
cur = {'tenant_id': 'sandbox'}
try:
    r = mt.map_viewport('satellite', zoom=15, north=52.2, south=52.1, east=21.0, west=20.9, current=cur)
    check("viewport: provider refusal RETURNS 503 (no error event)", r.status_code == 503, str(r.status_code))
except HTTPException as exc:
    check("viewport: provider refusal RETURNS 503 (no error event)", False, "raised %s" % exc.status_code)
try:
    r = mt.map_tile('satellite', 15, 18295, 10788, current=cur)
    check("tile: provider refusal RETURNS 503 (no error event)", r.status_code == 503, str(r.status_code))
except HTTPException as exc:
    check("tile: provider refusal RETURNS 503 (no error event)", False, "raised %s" % exc.status_code)

print("\n%d passed, %d failed" % (PASS, FAIL))
sys.exit(1 if FAIL else 0)
