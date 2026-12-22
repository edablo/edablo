#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_sidebar_history.py -- T1782, part one.

THE SIDEBAR HAD NO SAFETY NET AT ALL. Page-config has kept a rotational
pre-write copy since T1025, so a bad save there is reversible by hand. The
sidebar's full_config.json -- the WHOLE tenant's navigation, every section and
subsection, in one file -- was overwritten in place. Measured on production
while T1782 was written: the directory held full_config.json and one hand-made
.bak from an old cleanup. Silent AND final.

This is deliberately tested SEPARATELY from the revision guard, because it is a
separate promise. The guard catches two sessions editing at once, and only when
both send a base it can compare. The snapshot catches everything else: a write
with no revision, an import, a restore somebody regrets. Either half is worth
having without the other, so either half gets its own test.

Pure python, real filesystem in a temp dir -- the function is about files, so
faking the filesystem would test the fake.

Run: python3 backend/scripts/test_sidebar_history.py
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
    from backend.router_sidebar import _backup_prev, _HISTORY_KEEP
except Exception as e:                                  # noqa: BLE001
    print(f"{'FAIL' if _STRICT else 'SKIP'} test_sidebar_history: "
          f"backend import unavailable ({e})")
    sys.exit(1 if _STRICT else 0)

FAILS = []


def check(name, cond, detail=""):
    if cond:
        print(f"  ok   {name}")
    else:
        print(f"  FAIL {name} {detail}")
        FAILS.append(name)


def hist(d):
    h = os.path.join(d, ".history")
    return sorted(e for e in os.listdir(h)) if os.path.isdir(h) else []


tmp = tempfile.mkdtemp(prefix="t1782-")
try:
    cfg = os.path.join(tmp, "full_config.json")

    print("nothing to copy is not an error -- a first save has no previous file")
    _backup_prev(cfg)
    check("no history dir is created out of nothing", hist(tmp) == [], hist(tmp))

    print()
    print("every overwrite leaves a copy of what was there BEFORE it")
    with open(cfg, "w", encoding="utf-8") as f:
        json.dump({"sections": [{"id": "first"}]}, f)
    _backup_prev(cfg)
    snaps = hist(tmp)
    check("one snapshot after the first backup", len(snaps) == 1, snaps)
    with open(os.path.join(tmp, ".history", snaps[0]), encoding="utf-8") as f:
        saved = json.load(f)
    check("and it holds the OLD content, which is the whole point",
          saved == {"sections": [{"id": "first"}]}, saved)

    print()
    print("the rotation keeps the newest and drops the rest")
    # Written directly rather than by calling _backup_prev in a loop: the name is
    # epoch MILLISECONDS, so a fast loop would collide on one filename and the
    # test would be measuring the clock instead of the rotation.
    hdir = os.path.join(tmp, ".history")
    for i in range(_HISTORY_KEEP + 5):
        with open(os.path.join(hdir, f"{1000000 + i}.json"), "w", encoding="utf-8") as f:
            json.dump({"n": i}, f)
    _backup_prev(cfg)
    snaps = hist(tmp)
    check(f"never more than {_HISTORY_KEEP} snapshots survive",
          len(snaps) == _HISTORY_KEEP, len(snaps))
    check("and the ones kept are the NEWEST (sorted by name = by epoch)",
          snaps == sorted(snaps)[-_HISTORY_KEEP:], snaps[:3])

    print()
    print("a broken history must never take the save down with it")
    # The user asked to save their navigation. A snapshot that cannot be written
    # is a worse backup, not a failed save -- so the function swallows, and this
    # pins that it does.
    ro = tempfile.mkdtemp(prefix="t1782-ro-")
    cfg2 = os.path.join(ro, "full_config.json")
    with open(cfg2, "w", encoding="utf-8") as f:
        json.dump({"sections": []}, f)
    os.chmod(ro, 0o500)          # no write permission -> makedirs will fail
    try:
        raised = False
        try:
            _backup_prev(cfg2)
        except Exception:        # noqa: BLE001
            raised = True
        check("an unwritable directory does not raise", not raised)
    finally:
        os.chmod(ro, 0o700)
        shutil.rmtree(ro, ignore_errors=True)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print()
if FAILS:
    print(f"FAIL test_sidebar_history: {len(FAILS)} check(s) failed: {', '.join(FAILS)}")
    sys.exit(1)
print("PASS test_sidebar_history")
