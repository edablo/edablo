#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The pivot and chart ROUTES, above the machinery they share (T1586 point 2).

T1483 already pins the part these two have in common: both resolve a dimension
through ONE `dim_sql`, asserted by IDENTITY in test_dim_sql_shared.py. That left
an open question rather than a closed one -- is there anything in the routes
WORTH testing above the shared function, or does the machinery's coverage answer
for them? Measured, the answer is yes, and what is left is permission-shaped:

  * both routes gate on WIDGET context and answer 403 before touching anything;
  * both refuse a field the caller's role may not read, named as a dimension or
    an aggregate -- the field ids come from the CLIENT, so this is the only
    thing standing between a blocked column and its values arriving as chart
    categories;
  * the refusals are ORDERED. A role that may not see the widget must not learn
    from the reply whether its body was well formed, and a table in another
    tenant must answer 404 before either.

And the split that exists because it broke once (T1111/T1101): the endpoint is a
thin HTTP skin that reads the reader's collation locale off the request, and
every IN-PROCESS caller must call the CORE. When `request` was inserted into the
endpoint signature, each existing in-process caller silently shifted one slot --
`body` landed where `request` was expected -- and it surfaced as a 500 on pivot
export and a "Pivot could not be rendered" box in print. A test that calls only
the core cannot see that, so it is asserted on the source.

No database and no network: every case here is answered BEFORE `pg_connect`, and
this suite proves that rather than assuming it -- `pg_connect` is replaced with
something that raises, so a check that reaches the connection fails loudly
instead of silently depending on whether the runner has credentials (T1203).

  python3 backend/scripts/test_aggregate_route_gates.py
"""
import contextlib, inspect, os, re, sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)

PASS, FAIL = 0, []


def check(label, cond, detail=None):
    global PASS
    if cond:
        PASS += 1
    else:
        FAIL.append(label + ("" if detail is None else f"  [{detail}]"))


@contextlib.contextmanager
def _patched(pairs):
    """Swap several module attributes for the duration of a block."""
    old = [(o, n, getattr(o, n)) for o, n, _ in pairs]
    for o, n, v in pairs:
        setattr(o, n, v)
    try:
        yield
    finally:
        for o, n, v in old:
            setattr(o, n, v)


from fastapi import HTTPException
from backend import router_chart as RC
from backend import router_pivot as RP
from backend import row_access as RA
# T1953: the reachable-tables gate has its own suite (test_table_reach.py) and
# needs the sidebar/page files and the DB; these cases test the gates around it.
RA.require_table_reachable = lambda *a, **k: None

USER = {"tenant_id": "t", "email": "someone@example.com"}
PIVOT_OK = {"pageId": "p1", "widgetId": "w1", "rows": {"fieldId": "field_1"},
            "metrics": [{"agg": "count"}]}
CHART_OK = {"pageId": "p1", "widgetId": "w1", "x": {"fieldId": "field_1"}, "y": {"agg": "count"}}


def _boom_conn(*a, **k):
    raise AssertionError("pg_connect reached -- the refusal came too late to be a gate")


def call(mod, fn, body, *, widget_ok=True, tenant=None):
    """Run one aggregate CORE with its two gates forced and the database removed.
    Returns (status_code, detail) for an HTTPException, or ('OK', ...) if it got
    past every refusal -- which, with pg_connect booby-trapped, it must not."""
    def _tenant(tid, tenant_id):
        if tenant is not None:
            raise tenant
    with _patched([(RA, "require_table_in_tenant", _tenant),     # T2443: both cores ask row_access
                   (RA, "is_widget_accessible", lambda *a, **k: widget_ok),
                   (mod, "pg_connect", _boom_conn)]):
        try:
            return ("OK", fn("938", body, USER, None))
        except HTTPException as e:
            return (e.status_code, str(e.detail))
        except AssertionError as e:
            return ("REACHED_DB", str(e))


# ── the widget gate: both routes, same answer, before any work ──
for mod, fn, body, name in ((RP, RP._pivot_aggregate, PIVOT_OK, "pivot"),
                            (RC, RC._chart_aggregate, CHART_OK, "chart")):
    code, detail = call(mod, fn, body, widget_ok=False)
    check(f"{name}: a widget this role may not open answers 403", code == 403, (code, detail))
    check(f"{name}: ...and says so in words, not by returning nothing",
          isinstance(detail, str) and "widget" in detail.lower(), detail)

    # The gate has to be a GATE: reached after the connection it would be a
    # filter on data already fetched, and the test could not tell the difference
    # from the status code alone.
    code2, _ = call(mod, fn, body, widget_ok=False)
    check(f"{name}: the refusal happens BEFORE the database is touched", code2 == 403, code2)

    # A denied widget with a MALFORMED body must still answer 403, never 400:
    # the shape of the reply must not tell a role that cannot see the widget
    # whether its request was well formed.
    code3, _ = call(mod, fn, {"pageId": "p1", "widgetId": "w1"}, widget_ok=False)
    check(f"{name}: a denied widget answers 403 even for a malformed body "
          f"(the reply must not double as a probe)", code3 == 403, code3)

    # ...and the tenant check outranks both.
    code4, _ = call(mod, fn, body, widget_ok=False,
                    tenant=HTTPException(status_code=404, detail="no such table"))
    check(f"{name}: a table in another tenant answers 404 first", code4 == 404, code4)

# ── shape validation: 400, and also before the database ──
PIVOT_BAD = [
    ({"pageId": "p", "widgetId": "w", "metrics": [{"agg": "count"}]}, "rows.fieldId"),
    ({"pageId": "p", "widgetId": "w", "rows": {"fieldId": "field_1"}, "metrics": []}, "metrics"),
    ({"pageId": "p", "widgetId": "w", "rows": {"fieldId": "field_1"}, "metrics": "count"}, "metrics"),
    ({"pageId": "p", "widgetId": "w", "rows": {"fieldId": "field_1"},
      "metrics": [{"agg": "count"}] * (RP._MAX_METRICS + 1)}, "too many"),
]
for body, why in PIVOT_BAD:
    code, detail = call(RP, RP._pivot_aggregate, body)
    check(f"pivot: {why!r} is a 400 answered before the database", code == 400, (code, detail))

CHART_BAD = [
    ({"pageId": "p", "widgetId": "w", "y": {"agg": "count"}}, "x.fieldId"),
    ({"pageId": "p", "widgetId": "w", "x": {"fieldId": "field_1"}, "y": {"agg": "nonsense"}}, "invalid agg"),
    ({"pageId": "p", "widgetId": "w", "x": {"fieldId": "field_1"}, "y": {"agg": "sum"}}, "y.fieldId"),
    # T2087: distinct is not a numeric agg but still needs a column -- it used
    # to reach _agg_sql with None and 500 on str + None (EDABLO-BACKEND-63).
    ({"pageId": "p", "widgetId": "w", "x": {"fieldId": "field_1"}, "y": {"agg": "distinct"}}, "y.fieldId"),
    ({"pageId": "p", "widgetId": "w", "x": {"fieldId": "field_1"}, "y": {"agg": "count"},
      "y2": {"agg": "distinct"}}, "y2.fieldId"),
]
for body, why in CHART_BAD:
    code, detail = call(RC, RC._chart_aggregate, body)
    check(f"chart: {why!r} is a 400 answered before the database", code == 400, (code, detail))

check("the metric cap is a real number, not an accident", isinstance(RP._MAX_METRICS, int)
      and RP._MAX_METRICS > 0, RP._MAX_METRICS)

# ── T1111: the HTTP skin, and every in-process caller reaching past it ──
for mod, ep, core, name in ((RP, "pivot_aggregate", "_pivot_aggregate", "pivot"),
                            (RC, "chart_aggregate", "_chart_aggregate", "chart")):
    params = list(inspect.signature(getattr(mod, ep)).parameters)
    check(f"{name}: the endpoint takes `request` -- that is what the skin exists for",
          "request" in params, params)
    core_params = list(inspect.signature(getattr(mod, core)).parameters)
    check(f"{name}: the core takes an explicit locale instead of reading headers",
          core_params[-1] == "loc" and "request" not in core_params, core_params)

SRC = {p: open(os.path.join(ROOT, p), encoding="utf-8").read()
       for p in ("backend/pdf_pivot.py", "backend/pdf_chart.py",
                 "backend/router_pivot.py", "backend/router_chart.py")}
# An in-process call to the ENDPOINT is the T1111 bug: FastAPI owns that
# signature, so inserting a parameter shifts every positional caller by one and
# the failure lands far away (a 500 on export, an empty box in print).
CALL_EP = re.compile(r"(?<![_\w])(pivot|chart)_aggregate\s*\(")
for path, src in SRC.items():
    hits = []
    for i, line in enumerate(src.splitlines(), 1):
        stripped = line.strip()
        if stripped.startswith("#") or stripped.startswith("@router"):
            continue          # a decorator line and a comment are not calls
        if stripped.startswith("def "):
            continue          # the definition itself
        if CALL_EP.search(line):
            hits.append(f"{path}:{i}: {stripped}")
    check(f"{path}: nothing calls the ENDPOINT in-process (T1111) -- the core, always",
          not hits, hits)
check("...and the in-process callers this protects still exist, so the check is not vacuous",
      "_pivot_aggregate(" in SRC["backend/pdf_pivot.py"]
      and "_chart_aggregate(" in SRC["backend/pdf_chart.py"]
      and SRC["backend/router_pivot.py"].count("_pivot_aggregate(") >= 2)

print(f"{PASS} passed, {len(FAIL)} failed")
for f in FAIL:
    print("FAIL: " + f)
sys.exit(1 if FAIL else 0)
