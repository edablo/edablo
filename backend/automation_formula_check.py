# SPDX-License-Identifier: AGPL-3.0-or-later
"""backend/automation_formula_check.py -- T2205.

Refuse an automation step whose formula calls a function the Baserow runtime
does not have, BEFORE it reaches Baserow.

Why: Baserow validates every formula of a service when the service is SAVED
(core/formula/parser/formula_validation_visitor.py). An unknown function raises
InvalidRuntimeFormula("Unsupported function 'x'"), which Baserow does not
catch, so the editor gets a bare HTML 500 and the step cannot be saved at all.
Measured 2026-11-12 on trial2 (GlitchTip EDABLO-BACKEND-6H): a router
condition `equalget('previous_node.….')` -- the user typed `equal`, then
inserted a variable at the caret, and the two names were glued together.
Reproduced on sandbox: `equalget('previous_node.358.id')` -> Baserow 500.

The list of known names is AUTOMATION_FORMULA_FUNCTIONS (one source of truth,
checked against the live 2.4.1 registry in core/apps.py: 58 names, the same
58). Baserow lower-cases the name before the lookup, so do we. Only formulas
Baserow PARSES are checked: mode 'raw' is plain text and is never parsed.
Syntax errors are left to Baserow -- those already come back as a 400 with a
readable message, only the unknown-function path is a 500.
"""
import re

from fastapi import HTTPException

from .baserow_formula_reference import AUTOMATION_FORMULA_FUNCTIONS

KNOWN = frozenset(f["name"] for f in AUTOMATION_FORMULA_FUNCTIONS)

# A whole word before a bracket; digits it starts with are not part of the name.
_CALL = re.compile(r"(?<![A-Za-z0-9_])([A-Za-z0-9_]+)\s*\(")


def _strip_strings(formula: str) -> str:
    """Blank out string literals so a name inside quotes is not read as a call.
    Both quote kinds, and backslash escapes: the only escape Baserow's grammar has.
    A doubled quote ends one text and starts the next, which Baserow refuses (T2622)."""
    out = []
    quote = None
    i = 0
    n = len(formula)
    while i < n:
        ch = formula[i]
        if quote:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == quote:
                quote = None
                out.append(" ")
            i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
            out.append(" ")
        else:
            out.append(ch)
        i += 1
    return "".join(out)


_MAX_NAMED = 20   # unknown names read from one formula; a sentence that names more helps nobody


def unknown_functions(formula: str) -> list:
    """Names called in `formula` that the automation runtime does not know."""
    if not isinstance(formula, str) or "(" not in formula:
        return []
    bad = {}                                   # a dict: asked once per call in the formula (T2695)
    for m in _CALL.finditer(_strip_strings(formula)):
        name = m.group(1).lstrip("0123456789").lower()
        if name and name not in KNOWN:
            bad[name] = None
            if len(bad) >= _MAX_NAMED:
                break
    return list(bad)


def _split_glued(name: str):
    """'equalget' -> ('equal', 'get') when the name is two known ones glued."""
    if len(name) > 2 * max(map(len, KNOWN)):   # longer than any two glued; splitting costs its square
        return None
    for i in range(2, len(name) - 1):
        a, b = name[:i], name[i:]
        if a in KNOWN and b in KNOWN:
            return a, b
    return None


# Read-only parts of a service as Baserow RETURNS it. The editor may echo them
# back, and the schema's field metadata carries TABLE field formulas (totext,
# field(...)) -- a different language that Baserow does not validate here.
# Measured: without this skip 3 of 29 existing nodes were flagged falsely.
_SKIP_KEYS = frozenset({"schema", "context_data", "context_data_schema",
                        "sample_data", "metadata"})


def _walk(value, where, out):
    if isinstance(value, dict):
        f = value.get("formula")
        if isinstance(f, str) and str(value.get("mode") or "simple") != "raw":
            for name in unknown_functions(f):
                out.append((name, where))
        for k, v in value.items():
            if k == "formula" or k in _SKIP_KEYS:
                continue
            _walk(v, where if k in ("condition", "value") else k, out)
    elif isinstance(value, list):
        for item in value:
            label = where
            if isinstance(item, dict):
                label = item.get("label") or item.get("key") or where
            _walk(item, label, out)


def describe_problems(service: dict) -> list:
    """Human sentences, one per unknown function in the service's formulas."""
    found = []
    _walk(service or {}, "", found)
    msgs = []
    for name, where in found:
        where_txt = f" (in '{where}')" if where else ""
        glued = _split_glued(name)
        if glued:
            msgs.append(f"'{name}'{where_txt} is not a function: it looks like "
                        f"'{glued[0]}' and '{glued[1]}' joined together. "
                        f"Write {glued[0]}({glued[1]}(...), ...).")
        elif name == "field":
            msgs.append(f"field(...){where_txt} does not work in an automation: "
                        f"insert the value from a step via Variables instead.")
        else:
            msgs.append(f"'{name}'{where_txt} is not a function an automation "
                        f"formula can use.")
    return msgs


def refuse_unknown_functions(service: dict) -> None:
    """422 with a readable sentence instead of Baserow's bare 500 (T2205)."""
    problems = describe_problems(service)
    if problems:
        raise HTTPException(status_code=422, detail=" ".join(problems))
