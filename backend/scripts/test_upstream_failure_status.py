#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_upstream_failure_status.py -- regression guard for T1353.

Sibling of test_bulk_failure_status.py (T1292), which locked this rule for the
bulk-patch endpoint. Same rule, two more places:

    502/503/504 mean "we do not know whether it landed".
    4xx means "it did not land, and here is why".

A row deleted from under the user, and a webhook the designer pointed at a path
n8n is not serving, are both DEFINITE answers. Both used to come back as 502 --
which tells the client to keep the optimistic value and tell the user the server
is still working, and tells the designer the panel broke rather than that their
configuration is wrong. Both also filed themselves in GlitchTip as panel faults:
rows 290/291/292 of one bulk operation on 2026-08-29 (three issues, one
incident) and five webhook issues on 2026-08-27.

The NEGATIVE cases matter more than the positive ones here. Widening this to
"any 4xx passes through" would be wrong in both directions, and both are locked
below: Baserow's 401/403 means OUR token is broken and its non-validation 400
means WE built a bad request -- panel faults that must stay 5xx so telemetry
still sees them.

Pure stdlib. Set EDABLO_STRICT_IMPORTS=1 to turn an unavailable import chain
from SKIP into FAIL (T1343 pkt 4: a self-skipping test cannot tell "no module"
apart from "somebody broke the module").

    python3 backend/scripts/test_upstream_failure_status.py
"""

import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

_STRICT = os.environ.get("EDABLO_STRICT_IMPORTS") == "1"

try:
    from fastapi import HTTPException

    from backend.baserow_client import _raise_br_error_body as br
    from backend.router_actions import _webhook_failure_status as wh
except Exception as e:                                  # noqa: BLE001
    print(f"{'FAIL' if _STRICT else 'SKIP'} test_upstream_failure_status: "
          f"backend import unavailable ({e})")
    sys.exit(1 if _STRICT else 0)

FAILS = []


def check(name, cond, detail=""):
    if cond:
        print(f"  ok   {name}")
    else:
        print(f"  FAIL {name} {detail}")
        FAILS.append(name)


class _Resp:
    """Minimal stand-in for a requests.Response -- only status_code is read."""

    def __init__(self, status_code):
        self.status_code = status_code


def _br_status(code, raw="{}"):
    """Status the panel answers for a given Baserow status, or None if it did
    not raise at all (which would itself be a bug -- this helper only ever runs
    on an error body)."""
    try:
        br(code, raw)
    except HTTPException as exc:
        return exc.status_code
    return None


# ── T2659: the second delete of one record ───────────────────────────────────
check("400 already deleted -> 404", _br_status(400, '{"error":"ERROR_CANNOT_DELETE_ALREADY_DELETED_ITEM"}') == 404)
check("another 400 without validation stays 502", _br_status(400, '{"error":"ERROR_SOMETHING"}') == 502)

# ── The webhook side: a designer's configuration is not a gateway failure ────
print("_webhook_failure_status")
check("upstream 404 (path not served) -> 409", wh(_Resp(404)) == 409)
check("upstream 400 (bad payload)     -> 409", wh(_Resp(400)) == 409)
check("upstream 401 (their auth)      -> 409", wh(_Resp(401)) == 409)
check("upstream 403 (their auth)      -> 409", wh(_Resp(403)) == 409)
check("upstream 429 (their rate cap)  -> 409", wh(_Resp(429)) == 409)

# Uncertainty stays uncertainty. If these ever flip to 4xx, a designer is told a
# webhook definitely did not fire when in fact it may well have.
check("upstream 500 -> 502", wh(_Resp(500)) == 502)
check("upstream 502 -> 502", wh(_Resp(502)) == 502)
check("upstream 504 -> 502", wh(_Resp(504)) == 502)
check("no status attribute at all -> 502", wh(object()) == 502)
check("status None                -> 502", wh(_Resp(None)) == 502)
check("status non-numeric         -> 502", wh(_Resp("oops")) == 502)
check("status 0                   -> 502", wh(_Resp(0)) == 502)
# 2xx/3xx never reach this helper (the caller gates on >= 400), but if a future
# caller forgets that gate, "unknown" is the safe answer -- not "refused".
check("status 200 (caller lost its gate) -> 502", wh(_Resp(200)) == 502)

# ── The Baserow side: only 404 survives the hop ──────────────────────────────
print("_raise_br_error_body")
check("404 row does not exist -> 404",
      _br_status(404, '{"error":"ERROR_ROW_DOES_NOT_EXIST","detail":"The rows [290] do not exist."}') == 404)
check("400 field validation -> 422 (T1292 path, unchanged)",
      _br_status(400, '{"error":"ERROR_REQUEST_BODY_VALIDATION","detail":{"f":"bad"}}') == 422)

# The three that must NOT become 4xx: each is the panel's own fault, and each
# would go silent in telemetry if it stopped being a 5xx.
check("400 that is not field validation -> 502 (our malformed request)",
      _br_status(400, '{"error":"ERROR_SOMETHING_ELSE"}') == 502)
check("401 -> 502 (our service token)", _br_status(401, '{"error":"ERROR_NO_PERMISSION"}') == 502)
check("403 -> 502 (our service token)", _br_status(403, '{"error":"ERROR_NO_PERMISSION"}') == 502)
check("500 -> 502 (upstream is down)", _br_status(500, "boom") == 502)
check("502 -> 502", _br_status(502, "boom") == 502)

# The sharp edge, raised by a peer session while this was being written: a 404 is
# ALSO how an API hides something you may not see -- this panel's own
# tenant_context does exactly that, deliberately, to avoid an existence leak. So
# the bare status cannot decide; only the error code can. Anything unrecognised
# stays 502, because "no such row" and "not yours to see" are the same shape of
# answer with opposite meanings, and the second one is a panel fault.
check("404 with a permission-shaped code -> 502",
      _br_status(404, '{"error":"ERROR_NO_PERMISSION_TO_TABLE"}') == 502)
check("404 with an unrecognised code -> 502",
      _br_status(404, '{"error":"ERROR_SOMETHING_NEW"}') == 502)
check("404 with no error key -> 502", _br_status(404, '{"detail":"nope"}') == 502)
check("404 with an unparseable body -> 502", _br_status(404, "<html>404</html>") == 502)
check("404 with a JSON list body -> 502", _br_status(404, '["nope"]') == 502)

# The 404 must carry Baserow's own words: "The rows [290] do not exist" is what
# makes the message actionable instead of a bare "not found".
try:
    br(404, '{"error":"ERROR_ROW_DOES_NOT_EXIST","detail":"The rows [290] do not exist."}')
    _detail = ""
except HTTPException as exc:
    _detail = str(exc.detail)
check("404 keeps the upstream message", "do not exist" in _detail, f"got {_detail!r}")

print()
if FAILS:
    print(f"FAIL test_upstream_failure_status: {len(FAILS)} check(s) failed: {', '.join(FAILS)}")
    sys.exit(1)
print("PASS test_upstream_failure_status")
