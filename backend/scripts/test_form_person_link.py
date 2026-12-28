#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_form_person_link.py -- T1931.

A form field that LINKS to the People table can default to the signed-in person.
Pinned here: the server writes the submitter's own row and never the client's
value, a role that may not edit the field still gets it, an account with no person
row picks one by hand within its rights, a duplicate or a failed lookup refuses,
and an upsert UPDATE keeps the first author. Pure python: the field list, the roles and the people lookup are stubbed.

Run: python3 backend/scripts/test_form_person_link.py
"""
import contextlib
import json
import os
import sys

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

try:
    from backend import people_map as PM
    from backend import permissions as PERMS
    from backend import pg as PG
    from backend import router_baserow as BRW
    from backend import router_baserow_write as WR
    from backend import router_recordform as RF
except Exception as e:                                  # noqa: BLE001
    strict = os.environ.get("EDABLO_STRICT_IMPORTS") == "1"
    print(f"{'FAIL' if strict else 'SKIP'} test_form_person_link: {type(e).__name__}: {e}")
    sys.exit(1 if strict else 0)

FAIL = []
N = 0


def check(label, cond, detail=None):
    global N
    N += 1
    if not cond:
        FAIL.append(f"{label} [{detail}]")


@contextlib.contextmanager
def patched(*triples):
    old = [(o, n, getattr(o, n)) for o, n, _ in triples]
    for o, n, v in triples:
        setattr(o, n, v)
    try:
        yield
    finally:
        for o, n, v in old:
            setattr(o, n, v)


class _Conn:
    def cursor(self):
        return None

    def close(self):
        pass


PEOPLE = 500
FIELDS = [
    {"id": 1, "name": "Name", "type": "text"},
    {"id": 2, "name": "Created by", "type": "link_row", "link_row_table_id": PEOPLE},
    {"id": 3, "name": "Customer", "type": "link_row", "link_row_table_id": 600},
]
USER = {"tenant_id": "t", "email": "ewa@example.com"}
AUTO = {"defaultMode": "dynamic", "dynamicSource": "currentUser"}


def form(cfg):
    ws = {"a": {"type": "field", "config": {"fieldId": "field_1"}},
          "b": {"type": "field", "config": cfg}}
    return {"formId": "f1", "sections": [{"body": {"widgets": ws}}]}


def run(cfg, data, state="found", mapping=True, blocked=()):
    titles, dropped = set(), set()
    with patched((BRW, "_br_read", lambda p: list(FIELDS)),
                 (PERMS, "edit_blocked_cols_for_request", lambda u, t: set(blocked)),
                 (PM, "mapping_for", lambda t: {"tableId": PEOPLE, "emailField": "field_9"} if mapping else {}),
                 (PM, "person_of", lambda cur, t, u: (state, 7 if state == "found" else None)),
                 (PG, "pg_connect", lambda *a, **k: _Conn())):
        errs = RF._enforce_form(938, "t", form(cfg), data, {}, USER, None,
                                dropped_titles=dropped, person_link_titles=titles)
    return errs, data, titles, dropped


ME = [{"id": 7}]
F2 = {"fieldId": "field_2", **AUTO}

errs, data, titles, _ = run(F2, {"Name": "x"})
check("the submitter's own row is written", not errs and data["Created by"] == ME, (errs, data))
check("the title is reported as a person link", titles == {"Created by"}, titles)

_, data, _, _ = run(F2, {"Name": "x", "Created by": [{"id": 99}]})
check("a client-sent person is overwritten", data["Created by"] == ME, data)

errs, data, _, dropped = run(F2, {"Name": "x", "Created by": [{"id": 99}]}, blocked={"field_2"})
check("a role that may not edit the field still gets its own row",
      not errs and data["Created by"] == ME and not dropped, (errs, data, dropped))

_, data, _, _ = run({**F2, "locked": True}, {"Name": "x"})
check("locked + signed-in person works too", data["Created by"] == ME, data)

for label, kw in (("two person rows", {"state": "duplicate"}), ("lookup failed", {"state": "unknown"}),
                  ("no people table", {"mapping": False})):
    errs, data, titles, _ = run(F2, {"Name": "x", "Created by": [{"id": 99}]}, **kw)
    check(f"{label}: refused", "Created by" in errs, errs)
    check(f"{label}: the client's value is gone", "Created by" not in data and not titles, data)
    errs, _, _, _ = run({**F2, "required": True}, {"Name": "x"}, **kw)
    check(f"{label}, required: the message names the cause",
          errs.get("Created by") not in (None, "This field is required"), errs)

errs, data, _, _ = run({"fieldId": "field_3", **AUTO}, {"Name": "x", "Customer": [{"id": 5}]})
check("a link to another table is refused, not guessed",
      "Customer" in errs and "Customer" not in data, (errs, data))

RULE = {"logic": "and", "conditions": [{"fieldId": "field_1", "op": "eq", "value": "show"}]}
errs, data, _, _ = run({**F2, "visibleWhen": RULE}, {"Name": "x"}, state="duplicate")
check("hidden by a condition: an unknown person does not block the save",
      not errs and "Created by" not in data, (errs, data))
errs, _, _, _ = run({**F2, "visibleWhen": RULE}, {"Name": "show"}, state="duplicate")
check("...and the same rule showing the field does", "Created by" in errs, errs)

# -- an account with no person row: an ordinary link, judged like one ---------
PICK = [{"id": 99}]
errs, data, titles, _ = run(F2, {"Name": "x", "Created by": PICK}, state="missing")
check("no person: the picked person is saved", not errs and data["Created by"] == PICK and not titles, (errs, data))
errs, data, _, dropped = run(F2, {"Name": "x", "Created by": PICK}, state="missing", blocked={"field_2"})
check("no person, role may not edit the field: the pick is dropped and named",
      "Created by" not in data and dropped == {"Created by"}, (data, dropped))
errs, data, _, _ = run(F2, {"Name": "x"}, state="missing")
check("no person, nothing picked, not required: saves empty", not errs and "Created by" not in data, (errs, data))
errs, _, _, _ = run({**F2, "required": True}, {"Name": "x"}, state="missing")
check("no person, required, nothing picked: the ordinary required message",
      errs == {"Created by": "This field is required"}, errs)
errs, data, _, _ = run({**F2, "locked": True}, {"Name": "x", "Created by": PICK}, state="missing")
check("no person, LOCKED: the client's value is not taken", not errs and "Created by" not in data, (errs, data))
errs, _, _, _ = run({**F2, "locked": True, "required": True}, {"Name": "x"}, state="missing")
check("no person, locked and required: refused with the cause",
      "unlock" in errs.get("Created by", ""), errs)


class _Cur:
    def __init__(self, ids=None):
        self.ids = ids

    def execute(self, *a):
        if self.ids is None:
            raise RuntimeError("down")

    def fetchall(self):
        return [(i,) for i in self.ids]


with patched((PM, "mapping_for", lambda t: {"tableId": PEOPLE, "emailField": "field_9"})):
    for ids, want in (([7], ("found", 7)), ([], ("missing", None)), ([7, 8], ("duplicate", None)),
                      (None, ("unknown", None))):
        PM.clear_cache()
        got = PM.person_of(_Cur(ids), "t", {"user": USER, **USER})
        check(f"person_of with rows {ids}", got == want, got)
    check("a failed lookup is not cached as 'missing'",
          PM.person_of(_Cur([7]), "t", {"user": USER, **USER}) == ("found", 7))
PM.clear_cache()

# control: without the default the client's value is kept, so the pass above is what replaced it
errs, data, titles, _ = run({"fieldId": "field_2"}, {"Name": "x", "Created by": [{"id": 99}]})
check("control: no default -> the picked person stays",
      not errs and data["Created by"] == [{"id": 99}] and not titles, (errs, data))


def upsert(match):
    sent = {}

    def upd(tid, rid, data, *a, **k):
        sent["update"] = dict(data)
        return {"id": rid}

    def cre(tid, data, *a, **k):
        sent["create"] = dict(data)
        return {"id": 1}
    with patched((RF, "_upsert_match", lambda *a, **k: match),
                 (RF, "_match_within_link_scope", lambda *a: True),
                 (WR, "update_row_core", upd), (BRW, "create_row_core", cre)):
        __import__("backend.table_reach").table_reach.reachable_tables = lambda user: None   # T2692: test_t2692_replies.py
        res = RF._upsert_submit(938, "t", "field_1", {}, {"Name": "x", "Created by": ME}, USER,
                                {}, set(), set(), {"Created by"})
    return sent, json.loads(res.body)


sent, body = upsert([42])
check("upsert UPDATE keeps the first author", sent == {"update": {"Name": "x"}} and body["created"] is False, sent)
sent, body = upsert([])
check("upsert CREATE writes the author", sent == {"create": {"Name": "x", "Created by": ME}}, sent)

for f in FAIL:
    print("FAIL", f)
print(f"test_form_person_link: {N - len(FAIL)}/{N} ok")
sys.exit(1 if FAIL else 0)
