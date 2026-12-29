# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/button_rights.py -- T2700: who may press a button may do all that it does.
#
# ONE rule for every button, old and new (the maintainer, 2026-12-29): chosen roles = these roles
# may press it; no roles chosen = everybody who sees it. Nothing about it is stored in a
# button. button_press decides at the press and checks the rest: a published button, the
# record seen, the condition, only what the button writes.
#
# This module only reads settings. extra() says what a role may do through a SAVED button
# that it may not do by hand. The note in the designer, the answer of the connector and
# the list (button_list.py) show it, so that none of them can differ from the press.
#
# WHO MAY SAVE. Saving needs the designer capability, and a designer may edit every
# field by hand (permissions_common.gate_roles, T2416): nobody gives a right they lack.
import json

KINDS = ("setValues", "form")      # delete never asked about a field: its button was always the offer
SLOTS = tuple("role%d" % i for i in range(1, 21))


def _fid(key):
    text = str(key).replace("field_", "")
    return int(text) if text.isdigit() else None


def signature(button):
    """What the action writes, without the values: a changed value gives no new right. None = nothing to say."""
    a = button.get("action") if isinstance(button.get("action"), dict) else {}
    if a.get("kind") not in KINDS:
        return None
    also = a.get("alsoSet") if isinstance(a.get("alsoSet"), dict) else {}
    return json.dumps([a["kind"], sorted(map(str, a.get("values") or {})), a.get("scope") or "",
                       sorted((str(k), sorted(map(str, v))) for k, v in also.items() if isinstance(v, dict) and v),
                       str(a.get("tableId") or "") if a["kind"] == "form" else "", str(a.get("formId") or "")])


# ── what a role gains ────────────────────────────────────────────────────────
def writes(button, host_table, link_target):
    """[(table id, field id, value or None)] of a set-values button.
    link_target(field id) -> the table a link field points to, or None."""
    a = button.get("action") or {}
    out = []
    if a.get("kind") == "setValues":
        for key, val in (a.get("values") or {}).items():
            if _fid(key) is not None and host_table:
                out.append((int(host_table), _fid(key), val))
        for via, vals in (a.get("alsoSet") or {}).items():
            target = link_target(_fid(via)) if _fid(via) is not None else None
            for key, val in (vals.items() if target and isinstance(vals, dict) else ()):
                if _fid(key) is not None:
                    out.append((int(target), _fid(key), val))
    return out


def form_fields(form):
    """[(field id, the form itself fills it)] of the fields placed on a form. An old widget
    "linked" is shown as a field too (RecordFormModal, T908), but the server never fills it."""
    widgets = {}
    for sec in form.get("sections") if isinstance(form.get("sections"), list) else []:
        widgets.update((sec.get("body") or {}).get("widgets") or {})
    widgets.update(form.get("widgets") or {})
    out = []
    for w in widgets.values():
        kind = w.get("type") if isinstance(w, dict) else None
        cfg = (w.get("config") or {}) if kind in ("field", "linked") else {}
        if _fid(cfg.get("fieldId")) is not None:
            own = kind == "field" and (bool(cfg.get("locked")) or (cfg.get("defaultMode") == "dynamic" and cfg.get("dynamicSource") == "currentUser"))
            out.append((_fid(cfg["fieldId"]), own))
    return out


def pressing_roles(button, slots=SLOTS):
    if button.get("ownerOnly") is True:
        return []
    roles = button.get("roles")
    chosen = {str(r) for r in roles} if isinstance(roles, list) and roles else None
    return [s for s in slots if chosen is None or s in chosen]


def extra(button, host_table, tenant_id, *, link_target, form=None, slots=SLOTS):
    """[(role, table id, field id)]: what each role may change through this button and not
    by hand."""
    from .permissions_fields import field_edit_blocked_cols, field_role_blocked_cols
    a = button.get("action") or {}
    pairs = [(t, f, False) for t, f, _v in writes(button, host_table, link_target)]
    linked = set()
    if a.get("kind") == "form" and form and _fid(a.get("tableId")) is not None:
        pairs = [(_fid(a["tableId"]), f, own) for f, own in form_fields(form)]
        also = writes({"action": {"kind": "setValues", "alsoSet": form.get("alsoSet")}}, a["tableId"], link_target)
        linked = {(t, f) for t, f, _v in also}
        pairs += [(t, f, False) for t, f in sorted(linked)]
    out = []
    for role in pressing_roles(button, slots):
        shut, hidden = {}, {}
        for t, f, own in pairs:
            if t not in shut:
                shut[t] = field_edit_blocked_cols(t, {role}, tenant_id)
                hidden[t] = field_role_blocked_cols(t, {role}, tenant_id)
            col = "field_%d" % f
            if a.get("kind") == "form" and (t, f) not in linked:
                # a hidden field is not on the form this role sees; one the form fills
                # itself was exempt from "may this role edit" already, not from "see"
                gains = col in hidden[t] if own else (col in shut[t] and col not in hidden[t])
            else:
                gains = col in shut[t] or col in hidden[t]
            if gains:
                out.append((role, t, f))
    return out
