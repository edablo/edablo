# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/button_notes.py -- T2700: what a button lets people do that they may not do by
# hand, said in one sentence. The same answer, from button_rights.extra, for the note in
# the editor, the answer of a save and of a proposal, and the list before a release.
import json
import os

from . import button_rights
from .observability.swallow import swallowed


def placed(cfg, host=None):
    """(table id of the list or card it stands in, or None; button) for every action button."""
    if isinstance(cfg, list):
        for v in cfg:
            yield from placed(v, host)
    elif isinstance(cfg, dict):
        for h in (cfg, cfg.get("shared"), cfg.get("config")):
            if isinstance(h, dict) and str(h.get("tableId") or "").isdigit():
                host = int(h["tableId"])
        if isinstance(cfg.get("action"), dict) and (cfg.get("buttonId") or cfg.get("id")):
            yield host, cfg
            return
        for v in cfg.values():
            if isinstance(v, (dict, list)):
                yield from placed(v, host)


def news(cfg, stored, host=None):
    """The buttons of `cfg` that `stored` does not have with the same writes and people."""
    def key(at, b):
        return json.dumps([str(b.get("buttonId") or b.get("id")), at, button_rights.signature(b), b.get("ownerOnly") is True,
                           sorted(map(str, b.get("roles") or []))])
    before = {key(at, b) for at, b in placed(stored or {}, host)}
    return [(at, b) for at, b in placed(cfg, host) if button_rights.signature(b) and key(at, b) not in before]


def _form(tenant_id, action, ns):
    from .tenant_paths import record_forms_dir
    path = os.path.join(record_forms_dir(tenant_id, ns), "%d.json" % int(action["tableId"]))
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        forms = json.load(f).get("forms") or []
    return next((x for x in forms if x.get("formId") == action.get("formId")), None)


def rights(button, host, tenant_id, ns=None):
    """button_rights.extra with the links and the form looked up."""
    from .pg import pg_connect
    from .schema_lookup import link_meta
    from .tenant_paths import NS_DRAFT
    a = button.get("action") or {}
    form = _form(tenant_id, a, ns or NS_DRAFT) if a.get("kind") == "form" and str(a.get("tableId") or "").isdigit() else None
    conn = pg_connect()
    try:
        cur = conn.cursor()
        return button_rights.extra(button, host, tenant_id, form=form, link_target=lambda f: (link_meta(cur, f) or [None])[0])
    finally:
        conn.close()


def _and(words):
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


def sentence(button, got, names, labels):
    """`got` = [(role, table, field)] in words; None when it gives nothing."""
    got = [(r, t, f) for r, t, f in got if r in labels]
    if not got:
        return None
    fields = list(dict.fromkeys(names.get(f) or "a field" for _r, _t, f in got))
    roles = [labels[r] for r in labels if r in {r for r, _t, _f in got}]
    return "Everybody who sees the button \"%s\" can change %s with it, although %s locked for %s." % (
        button.get("label") or "Button", _and(fields), "the field is" if len(fields) == 1 else "the fields are", _and(roles))


def told(pairs, tenant_id):
    """One sentence for each (host, button) that gives a role more than it has by hand."""
    pairs = list(pairs)
    if not pairs:
        return []
    from .tenant_context import filter_table_ids_in_tenant
    from .button_press import catalog_of
    from .roles_pool import active_slots
    from .tenant_settings import load_tenant_roles
    cfg = load_tenant_roles(tenant_id)
    labels = {r: (cfg.get(r) or {}).get("label") or r for r in active_slots(cfg) if r != "owner"}
    out = []
    for host, button in pairs:
        got = rights(button, host, tenant_id)
        own = {int(t) for t in filter_table_ids_in_tenant(sorted({t for _r, t, _f in got}), tenant_id)}
        got = [g for g in got if g[1] in own]
        names = {f: n for t in {t for _r, t, _f in got} for f, n, _m in catalog_of(t)}
        line = sentence(button, got, names, labels)
        if line and line not in out:
            out.append(line)
    return out


def of_proposal(ops, befores, tenant_id):
    """The sentences for the pages and cards a proposal would save."""
    out = []
    for i, op in enumerate(ops or []):
        table = (op.get("target") or {}).get("tableId")
        host = int(table) if op.get("kind") == "record_layout.save" and str(table or "").isdigit() else None
        if op.get("kind") in ("page.save", "page.create", "record_layout.save") and isinstance(op.get("payload"), dict):
            out += told_or_none(news(op["payload"], befores.get(i), host), tenant_id) or []
    return out


def told_or_none(pairs, tenant_id):
    """told() for an answer that must not fail because of a note: None = not known."""
    try:
        return told(pairs, tenant_id)
    except Exception:
        return swallowed("button_notes.told", None, tenant_id=tenant_id)
