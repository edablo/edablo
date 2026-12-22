#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""test_link_date_tokens.py -- a SAVED filter tree carrying a relative date token
must compile to real days, never to the token (T1174).

Why a guard and not just a fix: this hole was LATENT when it was found. No saved
linkFilter or stat-tile condition used a relative token, so nothing was broken on
anyone's screen -- it was armed for the first designer who clicked "is within /
past week", because LinkFilterModal hands through the full FilterControl, tokens
and all. A latent hole is exactly the kind that a later refactor quietly reopens,
and the fix (T1173's single resolver) left no test behind on THIS path.

The two failure modes are different animals and both are asserted:

  * a raw token reaching SQL is `DATE(col) < 'this_month'`, i.e.
    InvalidDatetimeFormat -- a 500 on the whole request, so the picker shows an
    error with no hint of what caused it;
  * a dropped condition is SILENT and worse: the picker just offers a WIDER list
    than the designer configured, and nobody gets a signal. Since T1173 the drop
    at least logs "filter is WIDER than saved"; this pins that it still does.

`date_is_within` is the operator to watch. It is the one that spans two edges,
so it is the one whose absence looks like a working filter.

Pure stdlib, no DB, no network: the cursor is a stub because field types are
passed in as rows, and the same verdict comes back with a database or without
(KL-510).
  python3 backend/scripts/test_link_date_tokens.py
"""
import json
import os
import re
import sys
from datetime import date, timedelta

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)

from backend.filters_sql import _build_where_from_br_filters
from backend import date_tokens as dtok, filter_ops as fop

PASS, FAIL = 0, []
ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DATE_FID, DATE_NAME = 9001, "Order date"
FIELDS = [(DATE_FID, DATE_NAME, "datefield")]


def check(name, cond, detail=""):
    global PASS
    if cond:
        PASS += 1
        print("  ok  " + name)
    else:
        FAIL.append(name)
        print("  FAIL " + name + (("  -- " + str(detail)) if detail else ""))


class _Cur:
    """The compiler only reaches for the cursor on link/select overlays."""
    def execute(self, *a, **k):
        pass

    def fetchall(self):
        return []

    def fetchone(self):
        return None


def compile_cond(op, value, fields=FIELDS, name=DATE_NAME):
    tree = {"filter_type": "AND", "groups": [],
            "filters": [{"field": name, "type": op, "value": value}]}
    return _build_where_from_br_filters(_Cur(), 123, json.dumps(tree), fields, None)


def raw_tokens(params):
    """Anything still looking like a token rather than a day."""
    return [p for p in params
            if isinstance(p, str) and not ISO.match(p)]


# ── every relative token the picker can emit resolves to real days ─────────
TOKENS = ["today", "yesterday", "tomorrow",
          "days_ago::3", "days_from_now::5",
          "weeks_ago::2", "weeks_from_now::1",
          "months_ago::1", "months_from_now::2",
          "years_ago::1", "years_from_now::1",
          "one_week_ago", "one_month_ago", "one_year_ago",
          "this_week", "last_week", "next_week",
          "this_month", "last_month", "next_month",
          "this_year", "last_year", "next_year"]

OPS = ["date_is", "date_is_not", "date_is_before", "date_is_on_or_before",
       "date_is_after", "date_is_on_or_after", "date_is_within"]

bad_raw, dropped, ok_n = [], [], 0
for op in OPS:
    for tok in TOKENS:
        sql, params = compile_cond(op, tok)
        if not sql.strip():
            dropped.append((op, tok))
            continue
        rt = raw_tokens(params)
        if rt:
            bad_raw.append((op, tok, rt))
        else:
            ok_n += 1

check("no operator/token pair leaks a raw token into SQL params",
      not bad_raw, bad_raw[:4])
check("no operator/token pair is silently dropped", not dropped, dropped[:6])
check("the sweep actually compiled something (%d pairs)" % ok_n,
      ok_n == len(OPS) * len(TOKENS), (ok_n, len(OPS) * len(TOKENS)))

# ── date_is_within spans TWO edges, which is the whole point of it ─────────
sql, params = compile_cond("date_is_within", "days_ago::7")
check("date_is_within compiles to a two-edge range", len(params) == 2, params)
check("...with the older edge first and today last",
      len(params) == 2 and params[0] < params[1], params)
check("...and both edges are real days", all(ISO.match(p) for p in params), params)
expect_lo = (date.today() - timedelta(days=7)).isoformat()
check("...seven days ago is seven days ago",
      params and params[0] == expect_lo, (params, expect_lo))

# ── arithmetic spot-checks against the operator's own meaning ──────────────
today = date.today()
for op, tok, want, cmp_ in [
        ("date_is", "today", today.isoformat(), "="),
        ("date_is_before", "days_ago::3", (today - timedelta(days=3)).isoformat(), "<"),
        ("date_is_after", "weeks_ago::2", (today - timedelta(days=14)).isoformat(), ">"),
]:
    sql, params = compile_cond(op, tok)
    check("%s %s -> %s %s" % (op, tok, cmp_, want),
          params == [want] and cmp_ in sql, (sql, params))

# ── a token nobody knows is DROPPED, never handed to Postgres ──────────────
# `past week` is a UI LABEL, not a token; the resolver returns it unchanged and
# the compiler must refuse it. Passing it through is InvalidDatetimeFormat, a 500.
for junk in ("past week", "sometime", "next fortnight", ""):
    sql, params = compile_cond("date_is_within", junk)
    check("unresolvable value %r never reaches SQL" % junk,
          not raw_tokens(params), params)

# ── the vocabularies on the two sides of the wire agree ───────────────────
check("date_is_within is a canonical operator, not an unknown one",
      fop.canonical_op("date_is_within") == "date_is_within",
      fop.canonical_op("date_is_within"))
check("every date operator the compiler knows has a base reading",
      set(dtok.DATE_OP_BASE) <= fop.CANONICAL_OPS,
      set(dtok.DATE_OP_BASE) - fop.CANONICAL_OPS)
check("the N-token separator is '::' on the server",
      dtok.split_token("days_ago::3") == ("days_ago", 3),
      dtok.split_token("days_ago::3"))

FRONT = os.path.join(ROOT, "frontend/src/components/FilterControl/utils.js")
with open(FRONT, encoding="utf-8") as fh:
    front = fh.read()
check("...and '::' on the client too (one wire, one separator)",
      "'::' " in front or "indexOf('::')" in front, "separator drift")

# ── a saved condition that outlived a field TYPE change still resolves ─────
# The tree keeps saying date_is_*; the column is text now. That path exists
# (_txt_date) and must resolve the token too, not compare against its name.
sql, params = compile_cond("date_is_before", "days_ago::3",
                           fields=[(DATE_FID, DATE_NAME, "textfield")])
check("a date operator on a text column resolves the token as well",
      params == [(today - timedelta(days=3)).isoformat()], (sql, params))

# ── THE one that closes this ticket: every value the PICKER can store ─────
# T1174 was latent -- nothing was broken until a designer clicked "is within".
# So the assertion that matters is not "these tokens work" but "everything the
# UI can save resolves", read from the UI's own list rather than from a copy.
# Scope the scrape to DATE_SUB_OPTIONS. A regex over the whole file also picks
# up `value:` rows from the OPERATOR and field-type lists (`boolean`,
# `user_is_not`, ...), which are not dates and would fail as "unresolvable" --
# a false alarm that reads exactly like a real one.
_start = front.index("export const DATE_SUB_OPTIONS = [")
_end = front.index("];", _start)
SUB_RE = re.compile(r"\{\s*value:\s*'([a-z_]+)'")
vocab = sorted(set(SUB_RE.findall(front[_start:_end])))
check("the UI date vocabulary was read from DATE_SUB_OPTIONS (%d values)" % len(vocab),
      len(vocab) >= 20 and "boolean" not in vocab, vocab[:6])

unresolved = []
for v in vocab:
    probe = v + "::3" if v in dtok.N_TOKEN_UNITS else (
        v + "::2026-05-15" if v == "exact_date" else v)
    point = dtok.resolve_date_value(probe)
    lo, hi = dtok.resolve_within_range(probe)
    if not (ISO.match(str(point)) and ISO.match(str(lo)) and ISO.match(str(hi))):
        unresolved.append((v, point, lo, hi))
check("EVERY value the picker can store resolves server-side", not unresolved, unresolved)

# ...and each of them survives the whole compile, not just the resolver.
leaks = []
for v in vocab:
    probe = v + "::3" if v in dtok.N_TOKEN_UNITS else (
        v + "::2026-05-15" if v == "exact_date" else v)
    for op in OPS:
        sql, params = compile_cond(op, probe)
        if not sql.strip() or raw_tokens(params):
            leaks.append((op, probe, sql[:30], params))
check("...and compiles to SQL with real days for every operator", not leaks, leaks[:4])

print()
print("%d passed, %d failed%s" % (PASS, len(FAIL), (": " + ", ".join(FAIL)) if FAIL else ""))
sys.exit(1 if FAIL else 0)
