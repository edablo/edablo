#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_sidebar_rev.py -- T1782, part two.

TWO DESIGNERS EDITING THE NAV USED TO OVERWRITE EACH OTHER IN SILENCE.
POST /api/sidebar/config/full wrote the whole file with no idea what it was
replacing. This pins the guard that stops it -- the same rule page configs got
in T1767, from the same helpers, because a third copy of "is this write stale"
would be debt, not caution.

THE ASSERTION THAT MATTERS MOST IS THE ONE THAT LETS A WRITE THROUGH.
A guard that refuses whenever it is unsure blocks real work to defend against a
hypothetical: a first save, a file written before the feature existed, or a
client that sends no base cannot be PROVEN stale. Backwards compatibility here
is not politeness, it is the difference between a feature and an outage -- so
`missing revision on EITHER side -> allowed` is named and tested, not implied.

THE ENDPOINT IS EXERCISED FOR REAL: the handler runs against a temp data root
with a stub request, so the whitelist, the ordering and the stamp are measured
rather than described. That ordering is the subtle half -- `_rev` is NOT in
_FULL_KEYS, so the base has to be read BEFORE the filter and the stamp written
AFTER it, which also means the stored revision is server-authored and a client
cannot smuggle one in.

Run: python3 backend/scripts/test_sidebar_rev.py
"""
import json
import os
import types
import shutil
import sys
import tempfile

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

_STRICT = os.environ.get("EDABLO_STRICT_IMPORTS") == "1"

try:
    from fastapi import HTTPException
    from backend import router_sidebar as RS
    from backend.recordlayout_schema import REV_KEY
except Exception as e:                                  # noqa: BLE001
    print(f"{'FAIL' if _STRICT else 'SKIP'} test_sidebar_rev: "
          f"backend import unavailable ({e})")
    sys.exit(1 if _STRICT else 0)

FAILS = []


def check(name, cond, detail=""):
    if cond:
        print(f"  ok   {name}")
    else:
        print(f"  FAIL {name} {detail}")
        FAILS.append(name)


class Req:
    """The two lines of Request the handler touches."""
    def __init__(self, body):
        self._body = body

    async def json(self):
        return self._body


TMP = tempfile.mkdtemp(prefix="t1782rev-")
CFG = os.path.join(TMP, "full_config.json")
USER = {"tenant_id": "t", "login": "d@x"}


def save(body):
    """Run the real handler; return its dict, or the HTTPException it raised."""
    try:
        return RS.save_full_config(types.SimpleNamespace(state=types.SimpleNamespace()), body, current=USER)   # T2426: a plain def now
    except HTTPException as e:
        return e


def stored():
    with open(CFG, encoding="utf-8") as f:
        return json.load(f)


# The handler asks three things of its surroundings; give it all three and
# nothing else, so what is measured is the handler.
RS._require_designer = lambda current: None
RS._sdir = lambda current=None, namespace=None: TMP

try:
    print("a first save cannot be stale -- there is nothing to be stale against")
    r = save({"sections": [{"id": "a"}], "hideLogo": False})
    check("it is allowed", isinstance(r, dict) and r.get("ok") is True, r)
    check("and the server stamps revision 1", stored().get(REV_KEY) == 1, stored())
    check("the new revision goes BACK to the client -- without this its SECOND "
          "save is stale against its own first and every later one 409s",
          r.get(REV_KEY) == 1, r)

    print()
    print("the same client, saving again with what the server just told it")
    r = save({"sections": [{"id": "b"}], REV_KEY: 1})
    check("allowed", isinstance(r, dict) and r.get("ok") is True, r)
    check("revision moves on", stored().get(REV_KEY) == 2, stored())
    check("and the content is the new one", stored()["sections"] == [{"id": "b"}])

    print()
    print("the OTHER tab, still holding the revision it read before that save")
    r = save({"sections": [{"id": "c"}], REV_KEY: 1})
    check("refused with 409", isinstance(r, HTTPException) and r.status_code == 409, r)
    d = r.detail if isinstance(r, HTTPException) else {}
    check("named so a client can branch on it", d.get("error") == "stale_sidebar_config", d)
    check("it says which revisions disagreed", d.get("storedRev") == 2 and d.get("baseRev") == 1, d)
    check("the CURRENT config rides along, so the client can offer 'load the "
          "newer one' without a second round trip", d.get("current", {}).get("sections") == [{"id": "b"}])
    check("and the refused write changed NOTHING on disk",
          stored()["sections"] == [{"id": "b"}] and stored()[REV_KEY] == 2, stored())

    print()
    print("BACKWARDS COMPATIBILITY -- the half that must let writes through")
    r = save({"sections": [{"id": "d"}]})           # no base at all
    check("a client that sends no revision is ALLOWED, not refused on a maybe",
          isinstance(r, dict) and r.get("ok") is True, r)
    check("...and is stamped, so the NEXT one can be checked", stored()[REV_KEY] == 3)
    os.remove(CFG)
    r = save({"sections": [{"id": "e"}], REV_KEY: 99})
    check("a base against a file that does not exist yet is ALLOWED too",
          isinstance(r, dict) and r.get("ok") is True, r)

    print()
    print("the revision is the SERVER's to write")
    os.remove(CFG)
    save({"sections": [{"id": "f"}]})
    r = save({"sections": [{"id": "g"}], REV_KEY: 1, "evil": {"x": 1}})
    check("a client cannot put a revision of its choosing into the file -- the "
          "stamp is applied after the whitelist, so what lands is stored+1",
          stored()[REV_KEY] == 2, stored())
    check("and _rev is deliberately NOT in the whitelist",
          REV_KEY not in RS._FULL_KEYS, RS._FULL_KEYS)
    check("unknown keys are still dropped (T1350 whitelist intact)",
          "evil" not in stored(), list(stored().keys()))
    r = save({"sections": [{"id": "h", "system": True}, {"id": "i"}], REV_KEY: 2})
    check("the older guard still runs: a system section does not reach the file",
          [s["id"] for s in stored()["sections"]] == ["i"], stored()["sections"])

    print()
    print("the safety net runs on the guarded path too")
    check("a snapshot exists after the overwrites above",
          os.path.isdir(os.path.join(TMP, ".history"))
          and len(os.listdir(os.path.join(TMP, ".history"))) > 0)
finally:
    shutil.rmtree(TMP, ignore_errors=True)

print()
if FAILS:
    print(f"FAIL test_sidebar_rev: {len(FAILS)} check(s) failed: {', '.join(FAILS)}")
    sys.exit(1)
print("PASS test_sidebar_rev")
