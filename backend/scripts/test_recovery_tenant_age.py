#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/scripts/test_recovery_tenant_age.py -- T1888 headless checks.
#
# A recovery point taken before the tenant existed cannot contain it. Job 52
# (14.10.2026) learned that after restoring a whole dump for 4m45s and left a
# failed edablo-recovery@52 unit. The refusal now happens in open_point, before
# a job row is written, a helper spawned or a WAL segment forced -- this file
# pins exactly that, with every database / filesystem call stubbed.
#
#   python3 backend/scripts/test_recovery_tenant_age.py
import os
import sys
import tempfile
from datetime import datetime, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
from backend import recovery_manager as rm  # noqa: E402

fails = []


def check(label, cond, detail=""):
    print(("  ok    " if cond else "  FAIL  ") + label + ("" if cond else "  -- " + detail))
    if not cond:
        fails.append(label)


BORN = datetime(2026, 10, 14, 11, 58).astimezone()       # tenant created 11:58 local
OLD, NEW = "20261014_0200", "20261015_0200"               # nightly before / after it

base = tempfile.mkdtemp()
for d in (OLD, NEW):
    os.makedirs(os.path.join(base, d))
    open(os.path.join(base, d, "{}_baserow_db.sql.gz.enc".format(d)), "w").close()

calls = {"conn": 0, "wal": 0, "spawn": 0}


class _Boom(Exception):
    pass


def _conn():
    calls["conn"] += 1          # the job registry: reaching it means a job WOULD start
    raise _Boom("registry reached")


rm._BACKUP_BASE = base
rm.tenant_app_ids = lambda t: [323]
rm._tenant_born_at = lambda ids: BORN
rm._conn = _conn
rm.pitr_window = lambda: {"available": True, "earliest": "2026-10-01T00:00:00+02:00",
                          "enough_disk": True}
rm._parse_target_time = lambda s: datetime.fromisoformat(s).astimezone()
rm._check_free_to_open = lambda *a: calls.__setitem__("free", calls.get("free", 0) + 1)      # T2734: asked before the WAL switch
rm._ensure_wal_archived = lambda t: calls.__setitem__("wal", calls["wal"] + 1)


def open_(source, point_id="", target=None):
    try:
        rm.open_point("fabrikam", source, point_id, {}, target_time=target)
        return "started"
    except ValueError as e:
        return "400: " + str(e)
    except _Boom:
        return "registry"


# -- list -----------------------------------------------------------------------
pts = {p["id"]: p for p in rm.list_points(BORN)}
check("list flags the nightly taken before the tenant", pts[OLD]["before_tenant"] is True, repr(pts[OLD]))
check("list leaves a later nightly openable", pts[NEW]["before_tenant"] is False, repr(pts[NEW]))
check("without a birth date nothing is flagged", not any(p["before_tenant"] for p in rm.list_points(None)))

# -- nightly ----------------------------------------------------------------------
r = open_("nightly", OLD)
check("nightly before the tenant -> 400 naming both moments",
      r.startswith("400:") and "2026-10-14 11:58" in r and "2026-10-14 02:00" in r, r)
check("... and no job registry touched", calls["conn"] == 0, repr(calls))
r = open_("nightly", NEW)
check("nightly after the tenant goes on to the job registry", r == "registry", r)

# -- PITR -------------------------------------------------------------------------
calls.update(conn=0, wal=0)
r = open_("pitr", target=(BORN - timedelta(minutes=5)).isoformat())
check("PITR before the tenant -> 400", r.startswith("400:"), r)
check("... refused BEFORE a WAL switch is forced", calls["wal"] == 0, repr(calls))
check("... and no job registry touched", calls["conn"] == 0, repr(calls))
r = open_("pitr", target=(BORN + timedelta(minutes=5)).isoformat())
check("PITR after the tenant goes on (WAL archived, registry reached)",
      r == "registry" and calls["wal"] == 1, "{} {}".format(r, calls))

# -- unknown birth / unparseable point: behaviour as before -------------------------
rm._tenant_born_at = lambda ids: None
calls.update(conn=0, wal=0)
check("unknown birth date refuses nothing", open_("nightly", OLD) == "registry")
check("_point_moment of a non-nightly id is None", rm._point_moment("pitr_x") is None)

print("FAIL: %d" % len(fails) if fails else "ALL OK")
sys.exit(1 if fails else 0)
