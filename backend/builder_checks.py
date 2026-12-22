# SPDX-License-Identifier: AGPL-3.0-or-later
"""builder_checks.py -- the named whole-object checks behind the builder
contract's `x-check` extension (builder_schema._semantic runs them).

Each takes (value, path, out) and appends refusals to `out`. They read nothing
from builder_schema, which is why they live apart from it: a check is the place
where a rule the JSON dialect cannot express (formulas that must evaluate, a
default that must name an existing option) is written once.
"""


def _calculator_errors(cfg, path, out):
    """x-check calculator: run every formula through the SAME evaluator the
    widget calls (POST /api/calc/eval -> formula_eval.eval_formula), with each
    input at a neutral sample value, in order, so a later formula sees the
    earlier results under their labels the way router_calc.evaluate feeds them.
    A parse error, an unknown name and an unsupported function are refused; a
    division by zero is a property of the sample, not of the formula."""
    from .formula_eval import eval_formula
    ins = [i for i in cfg.get("inputs") or [] if isinstance(i, dict)]
    outs = [o for o in cfg.get("outputs") or [] if isinstance(o, dict)]
    keys = [str(x.get("key") or "") for x in ins + outs]
    dup = sorted({k for k in keys if k and keys.count(k) > 1})
    if dup:
        out.append("%s: keys must be unique across inputs and outputs -- %s repeats" % (path, ", ".join(dup)))
    row = {}
    for i in ins:
        opts = i.get("options") or []
        sample = (opts[0].get("value") if opts and isinstance(opts[0], dict) else None) \
            if i.get("kind") == "select" else 1
        for name in (i.get("key"), i.get("label")):
            if name:
                row[str(name)] = sample
    for n, o in enumerate(outs):
        value, error, unsupported = eval_formula(str(o.get("formula") or ""), row)
        if error and error != "Division by zero":
            out.append("%s.outputs[%d].formula: %s%s" % (path, n, error,
                       " -- the calculator cannot compute it" if unsupported else ""))
            value = 1
        for name in (o.get("key"), o.get("label")):
            if name:
                row[str(name)] = value if value is not None else 1


def _choice_dropdown_errors(dd, path, out):
    """x-check choice_dropdown (T2278): a userDropdowns entry holding `choices`
    is a CHOICE LIST (T2275) -- bound to no field, the reader picks a named
    option. The panel reads it through FilterControl/choiceDrop.js: the default
    is {defaultCondition:'choice', defaultValue:<option id>}, and an id that
    names no option silently narrows nothing. Refuse what the panel would
    misread; each option's conditions are checked by the filter_tree walk."""
    choices = dd.get("choices")
    cond = dd.get("defaultCondition")
    if choices is None:
        if cond == "choice":
            out.append("%s.defaultCondition: 'choice' belongs to a choice list -- add choices, or use an operator for fieldId"
                       % path)
        return
    if not isinstance(choices, list):
        return  # the type pass already reports it
    if not choices:
        out.append("%s.choices: a choice list needs at least one option" % path)
    ids = [str(c.get("id")) for c in choices if isinstance(c, dict) and c.get("id") not in (None, "")]
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        out.append("%s.choices: option ids must be unique -- %s repeats" % (path, ", ".join(dup)))
    if dd.get("fieldId") not in (None, ""):
        out.append("%s.fieldId: a choice list is bound to no field -- put the field in an option's filters instead"
                   % path)
    if cond not in (None, "choice"):
        out.append("%s.defaultCondition: a choice list takes 'choice' (got %r)" % (path, cond))
    dv = dd.get("defaultValue")
    if dv not in (None, "") and str(dv) not in ids:
        out.append("%s.defaultValue: %r names no option of this choice list -- use one of %s"
                   % (path, dv, ", ".join(ids) or "(none)"))


CHECKS = {"calculator": _calculator_errors, "choice_dropdown": _choice_dropdown_errors}
