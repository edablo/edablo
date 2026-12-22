#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_permission_fail_closed.py -- T1340 item 4 (audit 2026-09-02 §5).

A permission gate that cannot read its own rules used to answer PERMISSIVE.

  permissions_common._field_meta_fields   `except Exception: return {}`
  recordlayout_perms (record op gate)     `except Exception: return True`

{} is not "we do not know" -- it is the positive claim "this table restricts
nothing", and every consumer acts on it: permissions.py builds the hidden and
read-only column sets from it, link_scope filters the link picker with it,
filters_sql compiles it into WHERE clauses. So ONE unparseable field_meta file
un-hid every roleAccess field and un-locked every editRoles field, for every
role, with nothing in the log.

The old docstring defended it with "the overlay is only ever written through the
validated owner-only PUT" -- which is true of the WRITER and no protection at all
against a partial write, an interrupted restore, a hand-edit or a bad disk.

Order asserted here: an ABSENT file still means {} (nothing configured, which is
the honest reading), a file that exists but will not read prefers the last value
we read successfully (stale beats open), and with no such value it raises.

Run: python3 backend/scripts/test_permission_fail_closed.py   (pure python, tmp files)
"""

import json
import os
import shutil
import sys
import tempfile

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

_STRICT = os.environ.get("EDABLO_STRICT_IMPORTS") == "1"

try:
    from backend import permissions_common as PC
    from backend import tenant_paths as TP
except Exception as e:                                  # noqa: BLE001
    print(f"{'FAIL' if _STRICT else 'SKIP'} test_permission_fail_closed: "
          f"backend import unavailable ({e})")
    sys.exit(1 if _STRICT else 0)

FAILS = []


def check(name, cond, detail=""):
    if cond:
        print(f"  ok   {name}")
    else:
        print(f"  FAIL {name} {detail}")
        FAILS.append(name)


TID = 999001
TMP = tempfile.mkdtemp(prefix="t1340fm_")
_orig_dir = TP.field_meta_dir


def _fake_dir(tenant_id=None):
    return TMP


def _path():
    return os.path.join(TMP, "%d.json" % TID)


def _write(text):
    with open(_path(), "w", encoding="utf-8") as f:
        f.write(text)
    # mtime granularity: make sure the cache sees a NEW file, not a cached one
    st = os.stat(_path())
    os.utime(_path(), (st.st_atime, st.st_mtime + 10))


GOOD = json.dumps({"fields": {"field_1": {"roleAccess": ["owner"]}}})

try:
    TP.field_meta_dir = _fake_dir
    PC.field_meta_dir = _fake_dir if hasattr(PC, "field_meta_dir") else None
    PC._FM_CACHE.clear()

    print("an absent overlay is still {} -- that genuinely means 'nothing configured'")
    check("no file -> {}", PC._field_meta_fields(TID, "t") == {})

    print("a readable overlay is read")
    _write(GOOD)
    got = PC._field_meta_fields(TID, "t")
    check("roleAccess survives the read", got.get("field_1", {}).get("roleAccess") == ["owner"],
          f"got {got!r}")

    print("a corrupt overlay prefers the last good value over {}")
    _write("{ this is not json")
    got2 = PC._field_meta_fields(TID, "t")
    check("stale value returned, not {}", got2.get("field_1", {}).get("roleAccess") == ["owner"],
          f"got {got2!r}")
    check("and it is NOT the permissive answer", got2 != {})

    print("a corrupt overlay with no cached value raises instead of answering {}")
    PC._FM_CACHE.clear()
    _write("{ still not json")
    raised = None
    try:
        res = PC._field_meta_fields(TID, "t")
    except PC.FieldMetaUnreadable as exc:
        raised = exc
        res = "<raised>"
    check("FieldMetaUnreadable raised", raised is not None, f"returned {res!r} instead")
    check("the message names the table", raised is not None and str(TID) in str(raised))

    print("the absent case still wins after a failure (no sticky error)")
    os.remove(_path())
    PC._FM_CACHE.clear()
    check("file removed -> {} again", PC._field_meta_fields(TID, "t") == {})

    print("a non-numeric table id is rejected before any file is touched")
    check("garbage id -> {}", PC._field_meta_fields("not-a-number", "t") == {})
    check("None id -> {}", PC._field_meta_fields(None, "t") == {})
finally:
    TP.field_meta_dir = _orig_dir
    PC._FM_CACHE.clear()
    shutil.rmtree(TMP, ignore_errors=True)

# The record-operation gate: source-level assertion, because calling it needs a
# tenant, a layout tree and a role set. What matters is that the unreadable-layout
# branch no longer answers True -- the permissive value.
print("the record operation gate no longer answers True on an unreadable layout")
_src = open(os.path.join(_ROOT, "backend", "recordlayout_perms.py"), encoding="utf-8").read()
_marker = "swallow('recordlayout_perms.layout_unreadable'"
check("the branch reports itself", _marker in _src)
_after = _src.split(_marker, 1)[1][:200] if _marker in _src else ""
check("and returns False, not True", "return False" in _after,
      f"tail was {_after[:80]!r}")

# ---------------------------------------------------------------------------
# T1422: the CALL SITES. T1340 made the loaders refuse; these are the frames one
# level up that caught the refusal and substituted permission anyway, so the
# gate raised and the request was granted. Everything below drives the real
# function with a loader that raises, and asserts the request is REFUSED rather
# than widened. Each case is paired with a control on the working path, because
# "refuses on error" is easy to satisfy by refusing always.
print("T1422: gates that cannot read their rules refuse at the call site too")

from fastapi import HTTPException                        # noqa: E402
from backend import baserow_rows_common as BRC           # noqa: E402
from backend import permissions_linkfilter as PLF        # noqa: E402

_OWNER = {"tenant_id": "t", "role": "role1", "roles": ["role1"], "user_id": 1}


def _raises_503(fn, *a, **kw):
    """Run fn and report (was_http_503, exception)."""
    try:
        fn(*a, **kw)
    except HTTPException as e:
        return e.status_code == 503, e
    except Exception as e:                               # noqa: BLE001
        return False, e
    return False, None


# --- the write gate: _reject_hidden_write ----------------------------------
_orig_hidden = BRC._perm_hidden_cols
try:
    def _boom(*a, **kw):
        raise PC.FieldMetaUnreadable("field_meta for 999001 will not read")

    BRC._perm_hidden_cols = _boom
    ok, exc = _raises_503(BRC._reject_hidden_write, _OWNER, None, None, TID, ["Secret"])
    check("_reject_hidden_write refuses (503) instead of allowing the write", ok,
          f"got {exc!r}")

    # CONTROL: with the rules readable and nothing hidden, the write proceeds.
    BRC._perm_hidden_cols = lambda *a, **kw: set()
    _orig_blocked, _orig_edit = BRC._perm_field_blocked, BRC._perm_edit_blocked
    BRC._perm_field_blocked = lambda *a, **kw: set()
    BRC._perm_edit_blocked = lambda *a, **kw: set()
    try:
        BRC._reject_hidden_write(_OWNER, None, None, TID, ["Anything"])
        check("CONTROL: a readable, unrestricted table still lets the write through", True)
    except Exception as e:                               # noqa: BLE001
        check("CONTROL: a readable, unrestricted table still lets the write through",
              False, f"raised {e!r}")
    finally:
        BRC._perm_field_blocked, BRC._perm_edit_blocked = _orig_blocked, _orig_edit
finally:
    BRC._perm_hidden_cols = _orig_hidden

# --- the echo strip: cannot refuse (the write already happened) ------------
_orig_hidden = BRC._perm_hidden_cols
try:
    BRC._perm_hidden_cols = _boom
    row = {"id": 7, "Salary": 100000, "Name": "visible"}
    out = BRC._strip_blocked_row(_OWNER, TID, row)
    check("_strip_blocked_row keeps the id", out.get("id") == 7)
    check("_strip_blocked_row drops values it cannot clear (no leak)",
          "Salary" not in out and "Name" not in out, f"got {out!r}")
finally:
    BRC._perm_hidden_cols = _orig_hidden

# --- the link picker: a corrupt config must not mean "no filter" -----------
import backend.tenant_paths as _TP                       # noqa: E402
_LTMP = tempfile.mkdtemp(prefix="t1422lf_")
_orig_forms_dir = _TP.record_forms_dir
try:
    _TP.record_forms_dir = lambda tenant_id=None, ns=None: _LTMP

    # CONTROL first: an ABSENT config genuinely means "nothing configured".
    got = PLF._link_filter_local(_OWNER, table_id=TID, field_col="field_1",
                                 form_id="f1", form_widget_id="w1")
    check("CONTROL: an absent record_forms file still means no filter (None)",
          got is None, f"got {got!r}")

    with open(os.path.join(_LTMP, "%d.json" % TID), "w", encoding="utf-8") as f:
        f.write('{"forms": [ this is not json')
    ok, exc = _raises_503(PLF._link_filter_local, _OWNER, table_id=TID,
                          field_col="field_1", form_id="f1", form_widget_id="w1")
    check("a corrupt record_forms refuses the picker instead of widening it", ok,
          f"got {exc!r}")
finally:
    _TP.record_forms_dir = _orig_forms_dir
    shutil.rmtree(_LTMP, ignore_errors=True)

# --- the helper itself ------------------------------------------------------
try:
    raise ValueError("simulated")
except ValueError:
    ok, exc = _raises_503(PC.refuse_unreadable, "test.call_site", tid=TID)
    check("refuse_unreadable answers 503, not 403", ok, f"got {exc!r}")
    check("and says the rules are unavailable, not that the role was denied",
          bool(exc) and "unreadable" in str(getattr(exc, "detail", "")).lower())


print()
if FAILS:
    print(f"FAIL test_permission_fail_closed: {len(FAILS)} check(s) failed: {', '.join(FAILS)}")
    sys.exit(1)
print("PASS test_permission_fail_closed")
