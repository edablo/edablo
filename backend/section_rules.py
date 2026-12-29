# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1081: section visibility rules, answered where the values live.

A record section can carry `header.visibleWhen` (T1073) -- a condition on the
record it is mounted on. Until now the CLIENT answered it, and that broke the
moment the controlling field was role-restricted: `field_meta.roleAccess` strips
the column before the row leaves the server, so the browser evaluated the rule
against a hole and got a confident, wrong answer. The maintainer hit it on table 859,
where the two controller checkboxes are `roleAccess: ['owner']` -- the rule
worked for him and for View-As-as-owner, and silently stopped working for every
real role.

Why a VERDICT and not the value. Sending the controller's value back to a client
that is not allowed to see it would undo the strip for the sake of a layout
decision. Sending one boolean per section leaks nothing new: whether the section
is on screen ALREADY tells the viewer that bit, by construction -- it is the
whole point of the feature. So the server answers the question and ships the
answer, and the value it answered from never leaves.

Namespaces: both are evaluated and merged. A designer reads the DRAFT layout, an
end user reads LIVE, and the caller does not tell us which -- but section ids
survive publish, so one map keyed by section id serves both. A section present in
only one namespace simply appears once.

Cost: this runs on the single-record read only (row_id set). A grid read pays
nothing.
"""
import json
import os

from .tenant_paths import record_layouts_dir, NS_DRAFT, NS_LIVE
from .observability.swallow import swallow   # T1125: a fallback may be broad, never silent


def _layout_path(table_id, tenant_id, ns):
    return os.path.join(record_layouts_dir(tenant_id, ns), f"{table_id}.json")


def _iter_sections(cfg):
    for lay in (cfg.get("layouts") or []):
        if not isinstance(lay, dict):
            continue
        for sec in (lay.get("sections") or []):
            if isinstance(sec, dict) and sec.get("id"):
                yield sec


def _served_to(current):
    """(layout namespaces, receives(item)) for the caller; a designer is served all."""
    from .permissions import can_access_widget, can_design, gate_roles
    if current is None or can_design(current):
        return (NS_LIVE, NS_DRAFT), lambda item, button=False: True

    def receives(item, button=False):
        if not button:
            return can_access_widget(gate_roles(current), item)
        from .router_actions import _role_allowed
        return _role_allowed(item, current)
    return (NS_LIVE,), receives


def section_verdicts(table_id, row, field_rows, tenant_id, current=None):
    """{sectionId: bool} for every RECORD-arm rule on this table's layouts.

    `row` must be the WHOLE row -- call before the field strip, which is the
    only moment it is whole. `field_rows` is the (fid, title, model) triple list
    the caller already has, so this costs no extra schema read.

    The STAT arm is skipped on purpose: it asks a table, not this row, and the
    client answers it through the aggregate batch (T1076). Only conditions that
    read the mounted record belong here.

    Fail-open per section: anything unanswerable is omitted from the map rather
    than reported as False, so a caller that finds no entry falls back to showing
    the section -- a rule that cannot be answered must never be the reason a
    section disappears.
    """
    out = {}
    if not row:
        return out
    by_col = {}
    for fid, fname, _m in (field_rows or []):
        by_col[f"field_{fid}"] = fname

    def value_of(field_id):
        title = by_col.get(field_id)
        return row.get(title) if title else None

    def _field_ids(node, acc, depth=0):
        if not isinstance(node, dict) or depth > 6:
            return acc
        for c in (node.get("conditions") or []):
            if not isinstance(c, dict):
                continue
            if c.get("type") == "group":
                _field_ids(c, acc, depth + 1)
            elif c.get("field"):
                acc.add(c["field"])
        return acc

    from .form_visibility import eval_node, upgrade_visible_when
    namespaces, receives = _served_to(current)
    for ns in namespaces:
        path = _layout_path(table_id, tenant_id, ns)
        if not os.path.exists(path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                cfg = json.load(f)
        except Exception:
            # T1125: an unreadable layout yields NO verdicts for any of its
            # sections, and no entry means the client shows them all. A truncated
            # or half-written file therefore turns every conditional section in
            # that table permanently visible -- the opposite of what its author
            # configured, and invisible from the screen.
            swallow("section_rules.section_verdicts.layout",
                    table_id=table_id, tenant_id=tenant_id, namespace=ns)
            continue
        for sec in _iter_sections(cfg):
            hdr = sec.get("header") or {}
            if not receives(hdr):
                continue   # T2717: a section the role does not receive says nothing about the row
            hit = _verdict(hdr.get("visibleWhen"), by_col, value_of, _field_ids,
                           eval_node, upgrade_visible_when,
                           where=dict(table_id=table_id, section_id=sec.get("id"), namespace=ns))
            if hit is not None:
                out[sec["id"]] = hit
            # T2001: the same question asked of an action BUTTON on this record
            # surface -- the section header's own buttons and every body widget
            # that carries a `buttons` list (Text, Buttons block). Measured on 859:
            # every controller checkbox there is roleAccess ['owner'], so a rule
            # the browser answered would see a hole for every other role and show
            # the button regardless. Keyed `btn:<buttonId>` in the SAME map, so
            # the verdicts ride the existing `_sectionRules` envelope and a client
            # that does not know buttons simply ignores the extra keys.
            for btn in _iter_buttons(sec):
                if not receives(btn, button=True):
                    continue
                hit = _verdict(btn.get("visibleWhen"), by_col, value_of, _field_ids,
                               eval_node, upgrade_visible_when,
                               where=dict(table_id=table_id, button_id=btn.get("buttonId"), namespace=ns))
                if hit is not None:
                    out[BUTTON_KEY_PREFIX + btn["buttonId"]] = hit
    return out


def record_rule(vw, row, field_rows):
    """T2700: one record rule asked of the whole `row`: True, False, or None = cannot be
    answered (no rule, a rule on a number of records, a field that is gone)."""
    from .form_visibility import eval_node, upgrade_visible_when
    by_col = {f"field_{fid}": name for fid, name, _m in (field_rows or [])}

    def fields(node, acc, depth=0):
        for c in (node.get("conditions") or []) if isinstance(node, dict) and depth <= 6 else ():
            if isinstance(c, dict) and c.get("type") == "group":
                fields(c, acc, depth + 1)
            elif isinstance(c, dict) and c.get("field"):
                acc.add(c["field"])
        return acc
    return _verdict(vw, by_col, lambda fid: row.get(by_col.get(fid)), fields, eval_node, upgrade_visible_when,
                    where={"rule": "button"})


# T2001: verdict keys for buttons share the section map; the prefix keeps them
# from ever colliding with a section id (sec_*) and tells the client which is which.
BUTTON_KEY_PREFIX = "btn:"


def _iter_buttons(sec):
    """Every action button on a record section that may carry a record rule."""
    holders = [sec.get("header") or {}]
    body = sec.get("body") or {}
    for w in (body.get("widgets") or {}).values():
        if isinstance(w, dict) and isinstance(w.get("config"), dict):
            holders.append(w["config"])
    for h in holders:
        for b in (h.get("buttons") or []):
            if isinstance(b, dict) and isinstance(b.get("buttonId"), str) and b.get("buttonId"):
                yield b


def _verdict(vw, by_col, value_of, field_ids, eval_node, upgrade_visible_when, where):
    """True/False for one RECORD-arm rule, or None when there is nothing to say.

    None is the fail-open answer: no rule, a stat rule (answered elsewhere), an
    empty rule, a rule on a field this table no longer has, or an evaluator that
    found nothing evaluable. The caller writes no entry for None, and no entry
    means the client shows the thing -- decoration must never vanish because a
    rule could not be answered."""
    if not isinstance(vw, dict) or vw.get("source") == "stat":
        return None
    if not vw.get("conditions"):
        return None
    # A rule pointing at a field this table no longer has cannot be answered, and
    # eval_node would say False rather than say so -- the exact confusion this
    # module exists to end.
    tree = upgrade_visible_when(vw) or vw
    if any(fid not in by_col for fid in field_ids(tree, set())):
        return None
    try:
        hit = eval_node(tree, value_of)
    except Exception:
        # T1125: the "cannot be answered" cases are handled ABOVE, deliberately
        # and by name. Reaching here means the evaluator itself broke on a rule
        # that looked answerable -- a bug, not a shrug -- and the target is shown
        # as if the rule had said so.
        swallow("section_rules.section_verdicts.eval", **where)
        return None
    return None if hit is None else bool(hit)
