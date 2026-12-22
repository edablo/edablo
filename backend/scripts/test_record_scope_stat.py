#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/scripts/test_record_scope_stat.py
Regression guard for T1032 _record_scope_ids — the server-side resolver that
turns {hostTable, hostRow, linkField} into (target_table_id, row_ids) for a
record-scoped stat tile. Runs against an injected fake cursor (pure python,
no database): the guard pins the SQL SHAPE — which junction/table names and
columns the walk touches — not live data.

Covers: field-id parsing (field_123 / 123 / garbage), field-not-on-host and
non-link models (400), the plain-link one-hop walk (junction + trashed guard),
self-link column direction (from_/to_ by field id), the lookup-of-link two-hop
walk, and the empty-relation fast path. Exit 0 = all pass, 1 = any fail.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from fastapi import HTTPException                      # noqa: E402
from backend.router_stat import _record_scope_ids, _parse_field_id, _resolve_stat_filters  # noqa: E402
from backend import sql_ident as _sid                  # noqa: E402

PASS = 0
FAIL = 0


def chk(label, got, expected):
    global PASS, FAIL
    if got == expected:
        PASS += 1
        print("PASS  " + label)
    else:
        FAIL += 1
        print("FAIL  " + label + "\n        got      = " + repr(got)
              + "\n        expected = " + repr(expected))


def chk_true(label, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("PASS  " + label)
    else:
        FAIL += 1
        print("FAIL  " + label + "  " + detail)


def expect_http(label, status, fn):
    try:
        fn()
    except HTTPException as e:
        chk(label, e.status_code, status)
    except Exception as e:  # noqa: BLE001 - a test harness reports, never hides
        global FAIL
        FAIL += 1
        print("FAIL  " + label + "  raised " + repr(e))
    else:
        globals()["FAIL"] += 1
        print("FAIL  " + label + "  did not raise")


class FakeCur:
    """Scripted cursor: entries are (sql_substring, fn(params) -> result).
    First matching substring wins; result is a row tuple (fetchone) or a
    list of row tuples (fetchall)."""

    def __init__(self, script):
        self.script = script
        self.executed = []
        self._next = None

    def execute(self, sql, params=None):
        self.executed.append((sql, params))
        for sub, fn in self.script:
            if sub in sql:
                self._next = fn(params)
                return
        self._next = None

    def fetchone(self):
        n = self._next
        if isinstance(n, list):
            return n[0] if n else None
        return n

    def fetchall(self):
        n = self._next
        if isinstance(n, list):
            return n
        return [n] if n else []


# ── field-id parsing ─────────────────────────────────────────────────────────
chk("parse: field_123", _parse_field_id("field_123"), 123)
chk("parse: bare 123", _parse_field_id("123"), 123)
chk("parse: int 123", _parse_field_id(123), 123)
expect_http("parse: garbage -> 422", 422, lambda: _parse_field_id("abc"))

# ── guards ───────────────────────────────────────────────────────────────────
# Field lives on table 999, host claims 5 -> 400.
cur = FakeCur([("FROM database_field", lambda p: (999, "linkrowfield"))])
expect_http("field not on host -> 400", 400,
            lambda: _record_scope_ids(5, 11, "field_70", cur=cur))

# Field is not a link nor a lookup -> 400.
cur = FakeCur([("FROM database_field", lambda p: (5, "textfield"))])
expect_http("non-link model -> 400", 400,
            lambda: _record_scope_ids(5, 11, 70, cur=cur))

# ── plain link, one hop ──────────────────────────────────────────────────────
junction_rows = [(101,), (102,), (102,)]
cur = FakeCur([
    ("FROM database_field", lambda p: (5, "linkrowfield")),
    # _link_relation_meta's richer read first: it shares the table name with the
    # target-table read below, so the substring must be the extra column.
    # T1347: the target read is schema_lookup.link_meta -- five columns, ANY(%s).
    ("link_row_multiple_relationships", lambda p: [(p[0][0], 9, 44, 130, True)]),
    ("link_row_relation_id", lambda p: (9, 44, 130)),
    ("SELECT DISTINCT", lambda p: junction_rows),
])
got = _record_scope_ids(5, 11, "field_70", cur=cur)
chk("plain link: target + deduped ids", got, (9, {101, 102}))
jsql, jparams = cur.executed[-1]
chk_true("plain link: reads the field's relation table",
         f'"{_sid.rel(44)}"' in jsql, jsql)
chk_true("plain link: host side column filters the host row",
         '"table5model_id" = %s' in jsql and jparams == (11,), jsql)
chk_true("plain link: joins the target table and drops trashed rows",
         f'"{_sid.tbl(9)}"' in jsql and "t.trashed = false" in jsql, jsql)

# ── self-link: from_/to_ columns, direction by field id ──────────────────────
cur = FakeCur([
    ("FROM database_field", lambda p: (5, "linkrowfield")),
    ("link_row_multiple_relationships", lambda p: [(p[0][0], 5, 44, 90, True)]),
    ("link_row_relation_id", lambda p: (5, 44, 90)),   # related twin id 90 > 70
    ("SELECT DISTINCT", lambda p: [(7,)]),
])
got = _record_scope_ids(5, 11, 70, cur=cur)
chk("self link: target is the host table", got, (5, {7}))
jsql, _ = cur.executed[-1]
chk_true("self link: field 70 < twin 90 -> from_ side is the source",
         '"from_table5model_id" = %s' in jsql and '"to_table5model_id"' in jsql, jsql)

# ── empty relation (link field exists, relation row missing) ────────────────
cur = FakeCur([
    ("FROM database_field", lambda p: (5, "linkrowfield")),
    ("link_row_multiple_relationships", lambda p: [(p[0][0], 9, None, None, True)]),
    ("link_row_relation_id", lambda p: None),
])
chk("empty relation -> empty scope", _record_scope_ids(5, 11, 70, cur=cur), (9, set()))

# ── lookup-of-link, two hops ─────────────────────────────────────────────────
def _lr_meta(params):
    fid = params[0]
    return {71: (6, 44, 130), 72: (9, 45, 131)}.get(fid)


def _lr_target(params):
    fid = params[0]
    return {71: (6,), 72: (9,)}.get(fid)


cur = FakeCur([
    ("FROM database_field", lambda p: (5, "lookupfield")),
    ("FROM database_lookupfield", lambda p: (71, 72)),
    ("link_row_multiple_relationships", lambda p: [(p[0][0], _lr_target(p[0])[0], None, None, True)] if _lr_target(p[0]) else []),
    ("link_row_relation_id", _lr_meta),
    ("SELECT DISTINCT", lambda p: [(201,), (202,)]),
])
got = _record_scope_ids(5, 11, "field_70", cur=cur)
chk("lookup link: target + ids", got, (9, {201, 202}))
jsql, jparams = cur.executed[-1]
chk_true("lookup link: walks both relation tables",
         f'"{_sid.rel(44)}"' in jsql and f'"{_sid.rel(45)}"' in jsql, jsql)
chk_true("lookup link: host row enters on hop one",
         'j1."table5model_id" = %s' in jsql and jparams == (11,), jsql)
chk_true("lookup link: target join drops trashed rows",
         f'"{_sid.tbl(9)}"' in jsql and "t.trashed = false" in jsql, jsql)

# Lookup whose looked-up field is not a link -> 400.
cur = FakeCur([
    ("FROM database_field", lambda p: (5, "lookupfield")),
    ("FROM database_lookupfield", lambda p: (71, 72)),
    ("link_row_multiple_relationships",
     lambda p: [(71, 6, None, None, True)] if p[0][0] == 71 else []),
])
expect_http("lookup of non-link -> 400", 400,
            lambda: _record_scope_ids(5, 11, 70, cur=cur))

# ── _resolve_stat_filters (S5): dynamic values pre-resolve, literals pass ────
_lit = {"logicalOperator": "and", "conditions": [{"field": "f", "operator": "eq", "value": "x"}]}
chk("dyn: literal tree passes untouched, unflagged",
    _resolve_stat_filters(_lit, None, None), (_lit, False))
_dyn = {"logicalOperator": "and", "conditions": [
    {"field": "f", "operator": "link_row_has", "value": {"kind": "self"}}]}
_out, _had = _resolve_stat_filters(_dyn, None, None)
chk("dyn: {kind:self} without a host -> dropped (skip) and flagged",
    (_out.get("conditions"), _had), ([], True))

print("\n%d passed, %d failed" % (PASS, FAIL))
sys.exit(1 if FAIL else 0)
