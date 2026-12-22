#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_access_cache_revoke.py -- T2432 point 5.

table_reach and widget_scope cached "which tables / widgets does this role
reach" for 30 s and nothing dropped them when access changed: a page removed from
a role, a table closed in Table access, or a Publish kept answering the old way
for up to half a minute. Every writer of those configs now drops both caches.

Run: python3 backend/scripts/test_access_cache_revoke.py
"""
import os
import sys
import tempfile

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, _ROOT)
sys.path.insert(0, os.path.join(_ROOT, "backend"))

from backend import table_reach as TR  # noqa: E402
from backend import widget_scope as WS  # noqa: E402
from backend import atomic_json as AJ  # noqa: E402
from backend import router_interface_publish as RIP  # noqa: E402
from backend import table_access as TA  # noqa: E402
from backend.scoped_cache import ScopedTTLCache  # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    print(f"  {'ok  ' if cond else 'FAIL'} {name} {'' if cond else detail}")
    if not cond:
        FAILS.append(name)


def warm():
    TR._cache.put(("base", "sandbox", frozenset({"role1"}), "live"), {10, 11})
    WS._cache.put(("sandbox", frozenset({"role1"})), {10: []})


def cold():
    return len(TR._cache) == 0 and len(WS._cache) == 0


print("test_access_cache_revoke")
check("both caches are the bounded, locked kind", isinstance(TR._cache, ScopedTTLCache)
      and isinstance(WS._cache, ScopedTTLCache))
box = tempfile.mkdtemp(prefix="t2432-")
for sub in ("page_configs", "sidebar_config", "record_layouts"):
    warm()
    AJ.write_json_atomic(os.path.join(box, "live", sub, "x.json"), {"a": 1})
    check("a write under %s drops both caches" % sub, cold())
warm()
AJ.write_json_atomic(os.path.join(box, "other", "notes.json"), {"a": 1})
check("an unrelated JSON write leaves them alone", not cold())

warm()
src, dst = os.path.join(box, "draft", "page_configs"), os.path.join(box, "live2", "page_configs")
os.makedirs(src)
os.makedirs(dst)
RIP._atomic_swap_dir(src, dst)
check("Publish / rollback (directory swap) drops both caches", cold())

warm()
TA.path_for = lambda t: os.path.join(box, "ta", "table_access.json")
TA.load = lambda t: {}
TA.set_table_roles("sandbox", 10, ["role2"])
check("a Table access change drops both caches", cold())

if FAILS:
    print(f"FAIL test_access_cache_revoke: {len(FAILS)} failed")
    sys.exit(1)
print("PASS test_access_cache_revoke")
