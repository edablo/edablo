#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2704 -- ceilings on what one company keeps in the shared stores.
    python3 backend/scripts/test_t2704_room.py
"""
import io
import json
import os
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from backend.scripts.skip_policy import skip_import   # noqa: E402

try:
    from fastapi import HTTPException
    from backend import copy_import as CI
    from backend import limits as L
    from backend import router_baserow_write as W
    from backend import snapshot_manager as SM
except ImportError as e:
    skip_import("test_t2704_room", e)

FAILS = []


def check(name, got, want=True):
    print(("  ok   " if got == want else "  FAIL ") + name + ("" if got == want else " -- got %r, want %r" % (got, want)))
    if got != want:
        FAILS.append(name)


def refused(fn):
    try:
        fn()
    except (HTTPException, CI.CopyError) as e:
        return getattr(e, "status_code", "copy")
    return None


GB = 1024 ** 3
who = {"tenant_id": "acme", "session": {"login": "ann"}}
check("an ordinary day of files fits", refused(lambda: [L.require_store_room(who, 600 * 1024 ** 2) for _ in range(20)]), None)
check("a person has a ceiling for one day", refused(lambda: [L.require_store_room(who, GB) for _ in range(20)]), 429)
L._STORE_PERSON._used.clear(), L._STORE_COMPANY._used.clear()
bob, full = {"tenant_id": "acme", "session": {"login": "bob"}}, L._STORE_COMPANY.limit
L._STORE_COMPANY.limit = 3 * GB
L.require_store_room(who, 2 * GB)
check("the company's ceiling holds for everybody in it", refused(lambda: [L.require_store_room(bob, 2 * GB) for _ in range(9)]), 429)
L._STORE_COMPANY.limit = full
check("...and a refused file does not count for the person", sum(n for _t, n in L._STORE_PERSON._used.get(L.caller_key(bob), [])), 0)
L._STORE_PERSON.limit, held = 5 * GB, L._STORE_PERSON.limit
check("...who can still store up to the own limit", refused(lambda: [L.require_store_room(bob, GB) for _ in range(5)]), None)
check("...and not more", refused(lambda: L.require_store_room(bob, GB)), 429)
L._STORE_PERSON.limit = held
check("another company is not affected", refused(lambda: L.require_store_room({"tenant_id": "other"}, GB)), None)

copied = []
W._copy_baserow_file = lambda f: (copied.append(f["name"]), {"name": "new-" + f["name"]})[1]
cell = [{"name": "a.pdf", "visible_name": "%d.pdf" % i, "size": 10} for i in range(50)]
out = W._dup_payload({"Files": cell}, {"Files": "file"}, {"tenant_id": "dup"})["Files"]
check("a file listed many times in a cell is copied once", len(copied), 1)
check("every entry keeps its name", (len(out), out[3]["name"], out[3]["visible_name"]), (50, "new-a.pdf", "3.pdf"))


class Cur:
    def __init__(self, row):
        self.row = row

    def execute(self, *a):
        pass

    def fetchone(self):
        return self.row


check("a normal number of snapshots", refused(lambda: SM._require_kept_room(Cur((12, GB)), "acme")), None)
check("too many snapshots", refused(lambda: SM._require_kept_room(Cur((100, GB)), "acme")), 409)
check("snapshots too large together", refused(lambda: SM._require_kept_room(Cur((3, 21 * GB)), "acme")), 409)


def package(size):
    fd, path = tempfile.mkstemp(suffix=".zip")
    os.close(fd)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps({"format": 1, "tables": []}))
        z.writestr("schema.json", json.dumps({"tables": []}))
        z.writestr("files/big", io.BytesIO(b"\0" * size).getvalue())
    return path


CI.UNPACKED_FLOOR = 1024 * 1024
CI.UNPACKED_TIMES = 100000
check("attachments that unpack far past the zip are refused", refused(lambda: CI.Package(package(8 * 1024 * 1024))), "copy")
check("a small copy opens", refused(lambda: CI.Package(package(1000))), None)

print("FAILED: %s" % FAILS if FAILS else "all ok")
sys.exit(1 if FAILS else 0)
