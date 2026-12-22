#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""test_atomic_json: write_json_atomic never shows a reader a half-written file.

Guards the fix from T793. The bug it locks down: a plain open(path,'w') +
json.dump truncates first and fills afterwards, so a concurrent reader of a
tenant config (page config, sidebar nav, record layout, publish meta) gets a
JSONDecodeError on a random line. Observed while diagnosing T780 -- and it is
not a narrow window: with a writer looping over a ~43 KB payload, 298 of 300
reads came back torn.

Pure stdlib + tempfile: no live registry, no DB, no tenant data root, so this
runs anywhere (see the INSTRUKCJA rule about tests that touch live environments
having to self-skip -- this one has nothing to skip on).
"""
import json
import multiprocessing
import os
import stat
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from backend.atomic_json import write_json_atomic   # noqa: E402

FAILS = []


def check(label, got, want):
    if got != want:
        FAILS.append(f"{label}: got {got!r}, want {want!r}")


# Same shape as the page config that exposed this: several views, each with a
# wide columns map. Size matters -- the torn window scales with the dump.
PAYLOAD = {'views': [{'id': f'v_{i}',
                      'columns': {f'field_{j}': {'visible': j % 2 == 0} for j in range(120)}}
                     for i in range(6)]}
ROUNDS = 200


def _writer(path, stop):
    while not stop.is_set():
        write_json_atomic(path, PAYLOAD, ensure_ascii=False, indent=2)


# ── 1. concurrent reads never tear ──────────────────────────────────────────
d = tempfile.mkdtemp()
path = os.path.join(d, 'page.json')
write_json_atomic(path, PAYLOAD, ensure_ascii=False, indent=2)

# T2237: explicit 'fork' -- the 3.14 default (forkserver) re-imports __main__ and dies
# with ConnectionResetError for a script with no __main__ guard.
_mp = multiprocessing.get_context('fork')
stop = _mp.Event()
proc = _mp.Process(target=_writer, args=(path, stop))
proc.start()
time.sleep(0.05)
torn = 0
for _ in range(ROUNDS):
    try:
        with open(path, encoding='utf-8') as fh:
            json.load(fh)
    except (json.JSONDecodeError, ValueError):
        torn += 1
    time.sleep(0.001)
stop.set()
proc.join(timeout=5)
if proc.is_alive():
    proc.terminate()

check("no torn reads while a writer hammers the same path", torn, 0)
check("no temp files left behind", [e for e in os.listdir(d) if e != 'page.json'], [])

# ── 2. content round-trips ──────────────────────────────────────────────────
with open(path, encoding='utf-8') as fh:
    check("payload round-trips", json.load(fh), PAYLOAD)

# ── 3. permission bits of an existing file survive the replace ──────────────
# mkstemp creates 0600; without the carry-over a 0644 config would silently
# become unreadable to everyone but the writing user.
os.chmod(path, 0o644)
write_json_atomic(path, {'a': 1}, ensure_ascii=False)
check("existing mode preserved", stat.S_IMODE(os.stat(path).st_mode), 0o644)

fresh = os.path.join(d, 'fresh.json')
write_json_atomic(fresh, {'a': 1})
check("new file gets the default mode", stat.S_IMODE(os.stat(fresh).st_mode), 0o644)

# ── 4. a failing serialisation leaves the PREVIOUS file intact ──────────────
# The whole point of writing beside the target: a bad save must not destroy the
# good config that was already there.
write_json_atomic(path, {'good': True}, ensure_ascii=False)
try:
    write_json_atomic(path, {'bad': {1, 2}})   # sets are not JSON-serialisable
    FAILS.append("unserialisable payload should have raised")
except TypeError:
    pass
with open(path, encoding='utf-8') as fh:
    check("failed write left the old content", json.load(fh), {'good': True})
check("failed write left no temp file", [e for e in os.listdir(d) if not e.endswith('.json')], [])

# ── 5. missing parent directory is created ──────────────────────────────────
nested = os.path.join(d, 'sub', 'dir', 'cfg.json')
write_json_atomic(nested, {'ok': 1})
check("nested path created", os.path.exists(nested), True)

if FAILS:
    print("FAIL (%d)" % len(FAILS))
    for f in FAILS:
        print("  " + f)
    sys.exit(1)
print("test_atomic_json: OK")
