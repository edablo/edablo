#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1021: the NL filter's operator table is a MIRROR, so make the mirror provable.

backend/router_ai_nlfilter.py carries `_OPS` -- kind -> {operator: valueType} --
hand-copied from OPERATORS in frontend/src/components/FilterControl/utils.js. The
model is told which operators exist from _OPS, and _transform coerces the value
by the valueType it finds there; the builder then RENDERS the returned condition
from utils.js. When the two disagree the failure is silent and of the T874 shape:
the NL filter emits a row the builder cannot show as what it means -- a value
typed as text where the picker expects an option, or an operator the dropdown
does not list at all, so the row reads as some other condition entirely.

It has drifted twice already: T985 added formula_select to utils.js and the
mirror never learned it, T1019 added lookup_select and the mirror would not have
either had this test not been written alongside.

The invariant is deliberately one-directional plus an allowlist:
  * every kind and operator in _OPS must EXIST in utils.js with the SAME
    valueType -- a phantom or stale key here reaches a user;
  * _OPS may cover FEWER operators per kind (the NL filter skips the ones a
    sentence rarely asks for, e.g. the multi-select count family), so extra
    operators in utils.js are fine;
  * a whole KIND missing from _OPS is NOT fine by default -- it means a field
    class the NL filter silently mis-vocabularies -- so it must be named in
    KINDS_NOT_MIRRORED with the reason. Adding a kind in utils.js then forces a
    decision instead of passing unnoticed.

Pure stdlib -- no DB, no FastAPI (router_ai_nlfilter uses relative imports and
cannot be imported flat, so its table is read with ast instead).

Run: python3 backend/scripts/test_nlfilter_ops_mirror.py   (exit 0 = all passed).
"""
import ast
import os
import re
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_PY = os.path.join(_ROOT, "backend", "router_ai_nlfilter.py")
_JS = os.path.join(_ROOT, "frontend", "src", "components", "FilterControl", "utils.js")

# kind -> why the NL filter does not offer it. Each entry is a decision, not a
# leftover: revisit it when the underlying reason stops being true.
KINDS_NOT_MIRRORED = {
    "formula_select": (
        "a T981 selectStyle formula carries its options only as a frontend "
        "field_meta overlay; the server schema (ai_common._fetch_schema) cannot "
        "see them, so the vocabulary would have no values to canonicalise against"
    ),
}

n = 0
failed = 0


def ok(cond, label):
    global n, failed
    n += 1
    if not cond:
        failed += 1
        print("FAIL: " + label)


def _literal(name):
    """A module-level dict literal out of the router, without importing it."""
    with open(_PY, encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and t.id == name:
                    return ast.literal_eval(node.value)
    raise SystemExit("could not find " + name + " in " + _PY)


_KIND_LINE = re.compile(r"^  (\w+): \[\s*$")
_END_LINE = re.compile(r"^  \],\s*$")
_VALUE = re.compile(r"value:\s*'([^']+)'")
_VTYPE = re.compile(r"valueType:\s*'([^']+)'")
_NOVALUE = re.compile(r"noValue:\s*true")


def js_ops():
    """OPERATORS out of utils.js as kind -> {operator: valueType}.

    One operator per line is the file's format; `noValue: true` is expressed on
    the Python side as the 'none' valueType, and a missing valueType as None.
    """
        # T1654: read the whole module family -- utils.js is at its 974-line cap
        # with five siblings, so a re-export seam would leave this without the
        # symbol and red on a refactor that changed nothing.
    import os as _os
    _d = _os.path.dirname(_JS)
    _joined = "\n".join(open(_os.path.join(_d, _f), encoding="utf-8").read()
                        for _f in sorted(_os.listdir(_d)) if _f.endswith(".js"))
    import io as _io
    with _io.StringIO(_joined) as fh:
        lines = fh.read().split("\n")
    start = next((i for i, ln in enumerate(lines) if ln.startswith("export const OPERATORS = {")), None)
    if start is None:
        raise SystemExit("could not find OPERATORS in " + _JS)
    out, kind = {}, None
    for ln in lines[start + 1:]:
        if ln.startswith("};"):
            break
        if kind is None:
            m = _KIND_LINE.match(ln)
            if m:
                kind, out[m.group(1)] = m.group(1), {}
            continue
        if _END_LINE.match(ln):
            kind = None
            continue
        if ln.lstrip().startswith("//"):
            continue
        mv = _VALUE.search(ln)
        if not mv:
            continue
        mt = _VTYPE.search(ln)
        out[kind][mv.group(1)] = "none" if _NOVALUE.search(ln) else (mt.group(1) if mt else None)
    return out


PY = _literal("_OPS")
JS = js_ops()

# A regex that matches nothing would make every assertion below vacuously true,
# so prove the parse first.
ok(len(JS) >= 15, "utils.js parse found >= 15 kinds (got " + str(len(JS)) + ")")
ok(sum(len(v) for v in JS.values()) >= 100,
   "utils.js parse found >= 100 operators (got " + str(sum(len(v) for v in JS.values())) + ")")
ok("text" in JS and JS["text"].get("equal", "missing") is None, "utils.js text/equal parsed as a plain-value op")
ok(JS.get("singleSelect", {}).get("single_select_is_any_of") == "select_multi",
   "utils.js singleSelect/single_select_is_any_of parsed as select_multi")
ok(JS.get("text", {}).get("empty") == "none", "utils.js noValue op parsed as 'none'")

# 1. every mirrored kind exists on the frontend
for kind in sorted(PY):
    ok(kind in JS, "_OPS kind '" + kind + "' exists in utils.js OPERATORS")

# 2. every mirrored operator exists there too, with the same valueType
for kind in sorted(PY):
    if kind not in JS:
        continue
    for op in sorted(PY[kind]):
        if op not in JS[kind]:
            ok(False, "_OPS['" + kind + "']['" + op + "'] exists in utils.js")
            continue
        ok(PY[kind][op] == JS[kind][op],
           "valueType matches for " + kind + "/" + op
           + " (py=" + repr(PY[kind][op]) + " js=" + repr(JS[kind][op]) + ")")

# 3. a frontend kind the NL filter does not mirror must be a named decision
for kind in sorted(JS):
    ok(kind in PY or kind in KINDS_NOT_MIRRORED,
       "utils.js kind '" + kind + "' is mirrored in _OPS or listed in KINDS_NOT_MIRRORED")

# 4. _kind_of() must never resolve to a kind _OPS does not carry: the lookup
#    would fall back to the text vocabulary without a word.
for uidt, kind in sorted(_literal("_KIND").items()):
    ok(kind in PY, "_KIND['" + uidt + "'] -> '" + kind + "' exists in _OPS")

# 5. the select-lookup vocabulary specifically (T1019/T1021): its whole point is
#    that the two option operators carry pickable values.
ok(PY.get("lookup_select", {}).get("has_any_select_option_equal") == "select_multi",
   "lookup_select/has_any_select_option_equal is select_multi")
ok(PY.get("lookup_select", {}).get("has_value_equal") == "select_single",
   "lookup_select/has_value_equal is select_single")

print(("PASS" if not failed else "FAIL") + ": " + str(n - failed) + "/" + str(n) + " checks")
sys.exit(1 if failed else 0)
