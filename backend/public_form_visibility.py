# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/public_form_visibility.py
# T1533 slice 2: conditional field visibility for the PUBLIC form, server side.
#
# WHY A SERVER HALF AT ALL. Without it the feature is decoration, and it fails in
# BOTH directions at once: a tampered draft simply sends a value for a field the
# rule hides (a constraint the form's author believes in is not enforced), while
# an honest visitor is blocked by the `required` of a field they were never shown
# (a convenience the author believes in gets in the way). The panel already does
# this for record forms -- router_recordform.py strips a hidden field's value and
# skips its required -- so this is that same rule reaching the anonymous channel.
#
# WHY PRUNING RATHER THAN A NEW EVALUATOR HOOK. A public form offers only SOME of
# its table's fields, so a rule can point at a controller this surface does not
# show. The shared evaluator has two answers today -- a value, or "hidden
# controller" which counts as NOT met -- and neither is right for "not offered":
# that is "I cannot tell", and turning it into False makes a dependent field
# vanish for a reason nobody can see. Measured 2026-09-10 on the live engine:
# `equal` returned False (field disappears) while `not_equal` and `empty`
# returned True, so the outcome depended on which operator the author picked for
# what is, to them, the same question.
# The fix is to DROP such a leaf before evaluating. That needs no change to
# form_visibility.eval_node -- which must stay in behavioural lockstep with its
# JS mirror -- and it is expressible identically on both sides, which is the
# whole point: the two halves have to agree, and a shared MECHANISM agrees more
# reliably than two different ones that happen to produce the same answer.
from .edablo_mode import form_attribution
from .form_visibility import eval_node, upgrade_visible_when


def prune_to_offered(node, offered_ids):
    """Copy of a condition tree with every leaf whose controller is NOT offered
    removed. An emptied group is removed with it, so `None` comes back when
    nothing evaluable is left -- which the caller reads as "no opinion", i.e.
    the field stays VISIBLE (the doctrine formVisibility.js already advertises:
    nothing evaluable == always visible).
    """
    if not isinstance(node, dict):
        return None
    conds = node.get("conditions")
    if not isinstance(conds, list):
        return None
    kept = []
    for c in conds:
        if not isinstance(c, dict):
            continue
        if c.get("type") == "group":
            g = prune_to_offered(c, offered_ids)
            if g is not None:
                kept.append({**c, **g})
            continue
        fid = c.get("field") if c.get("field") is not None else c.get("fieldId")
        if fid in offered_ids:
            kept.append(c)
    if not kept:
        return None
    return {"logicalOperator": node.get("logicalOperator") or "and", "conditions": kept}


def hidden_public_fields(visible_when, field_id_by_name, values, max_iter=10):
    """Names of fields this submission must treat as HIDDEN.

    `visible_when`      {field name: rule}      as projected for the public form
    `field_id_by_name`  {field name: 'field_N'} the offered fields, both ways round
    `values`            {field name: value}     the submitted draft, keyed by NAME

    A controller that is itself hidden counts as NOT met, so `and` cascades the
    dependent hidden while `or` can still show it -- computed as a fixpoint and
    capped, exactly as the panel does. A controller that is not offered at all is
    pruned out first and cannot decide anything.
    """
    if not visible_when:
        return set()
    offered = set(field_id_by_name.values())
    name_of = {fid: nm for nm, fid in field_id_by_name.items()}

    rules = {}
    for name, vw in visible_when.items():
        tree = upgrade_visible_when(vw)
        tree = prune_to_offered(tree, offered) if tree else None
        if tree is not None:
            rules[name] = tree
    if not rules:
        return set()

    hidden = set()
    for _ in range(max_iter):
        changed = False
        for name, tree in rules.items():
            def value_of(fid, _v=values):
                nm = name_of.get(fid)
                return _v.get(nm) if nm else None

            def is_hidden(fid, _h=hidden):
                nm = name_of.get(fid)
                return bool(nm and nm in _h)

            res = eval_node(tree, value_of, is_hidden)
            visible = True if res is None else bool(res)
            if not visible and name not in hidden:
                hidden.add(name)
                changed = True
            elif visible and name in hidden:
                hidden.discard(name)
                changed = True
        if not changed:
            break
    return hidden


def _is_blank(v) -> bool:
    """Nothing was supplied. `False` and `0` are VALUES, not blanks, and a
    missing key arrives here as None from `values.get`.

    ⚠ NOT `router_recordform._is_blank`, which is one character different and
    would quietly change this surface: it tests `v == ''`, while the public form
    has always counted a whitespace-only string as empty. Sharing the name
    across both would have loosened `required` on every public form -- "   "
    would pass -- so the duplication here is deliberate and this is its reason.
    """
    return (v is None
            or (isinstance(v, str) and not v.strip())
            or (isinstance(v, list) and not v))


def _required_errors(proj: dict, values: dict, hidden=frozenset()) -> dict:
    """Widget-level required, same error shape as validate_write.

    T1742: this iterates `proj["required"]` -- the RULE -- and not the submitted
    keys. It used to carry `if n in values and ...`, which made a required field
    enforceable only when the client chose to mention it: a hand-made POST that
    simply OMITTED the key sailed past, on the anonymous submit and the preview
    alike. Absent and blank are the same answer to "did they fill this in", and
    `values.get(n)` collapses them.

    `hidden` is how the conditional-visibility exemption survives that change.
    Until now it rode on the omission: the caller stripped hidden fields out of
    `values` first, so `n in values` happened to be false for them. Iterating the
    rule removes that accident, so the exemption has to be SAID -- otherwise a
    field the visitor was never shown would start rejecting honest submissions.
    """
    if not proj or not proj["required"]:
        return {}
    return {n: {"code": "required", "params": {}}
            for n in proj["required"]
            if n not in hidden and _is_blank(values.get(n))}


def _evaluable_rules(proj) -> dict:
    """The rules as hidden_public_fields reads them: conditions on offered fields only."""
    offered = set(((proj or {}).get("fieldIdByName") or {}).values())
    out = {}
    for name, vw in ((proj or {}).get("visibleWhen") or {}).items():
        tree = prune_to_offered(upgrade_visible_when(vw), offered)
        if tree is not None:
            out[name] = tree
    return out


def _rules_payload(proj: dict) -> dict:
    """The conditional/step half of a public-form response. T1742: the live
    route returned these four, the designer preview none -- so the designer
    previewed a form with no conditions and no steps. One builder, both routes.
    T2389: and whether the page carries the attribution line, for the same reason."""
    return {
        "attribution": form_attribution(),
        # T1533: rules + the id<->name bridge they need; empty for a field-list
        # link (no designed form, so no conditions to carry).
        "visibleWhen": _evaluable_rules(proj),
        "fieldIds": (proj.get("fieldIdByName") if proj else {}) or {},
        "schemaMap": (proj.get("schemaMap") if proj else {}) or {},
        # T1533: absent or single-entry = ONE page, no step bar (every
        # field-list link).
        "steps": (proj.get("steps") if proj else []) or [],
    }
