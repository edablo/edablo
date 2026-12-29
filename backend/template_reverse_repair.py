# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2697: the rules for the other side of links, once, where a role template is installed.

A template installed before T2694 gave its roles rules on a link field but none on the
field that shows the same link from the other table. This adds them at a start after an
update: only on a reverse field that has no rule of its own (never over one somebody
set), recorded in the access audit, and marked on the install so it happens once."""
import os
import threading

from . import app_templates as at
from . import template_roles as tr
from .access_audit import read_json_or_empty, write_field_meta
from .app_template_apply import _field_meta_path, load_state, save_state
from .baserow_client import _pg
from .config_lock import config_write_lock
from .field_meta_schema import normalize_field_meta, validate_field_meta
from .observability.swallow import swallow
from .schema_lookup import field_catalog, link_meta_many

DONE = "reverseRules"
ACTOR = "update"


def _link_fields(cur, table_id):
    """{field id: (name, linked table id, id of the field on the other side)}"""
    links = {fid: name for fid, name, model in field_catalog(cur, table_id) if model == "linkrowfield"}
    meta = link_meta_many(cur, list(links))
    return {fid: (links[fid], meta[fid][0], meta[fid][2]) for fid in meta}


def _forward(found, spec, target_id):
    """The installed field of link `spec`: by one of its names, among the links to the target."""
    names = {at.tr(spec["name"], lang) for lang in at.LANGS}
    hits = [rid for name, to, rid in found.values() if to == target_id and name in names and rid]
    return hits[0] if len(hits) == 1 else None   # renamed or not to be told apart: left alone


def planned(template, record, links_of):
    """{(table id, reverse field id): rules} a fresh install would give this one.
    links_of(table id) -> _link_fields."""
    roles = list(template.get("roles") or [])
    slots = dict(zip([r["key"] for r in roles], record.get("roles") or []))
    if len(slots) != len(roles) or not roles:
        return {}
    tables, out = record.get("tables") or {}, {}
    for table in template.get("tables") or []:
        sk = table["key"]
        for spec in table.get("fields") or []:
            to = spec.get("to")
            if spec.get("type") != "link_row" or to == sk or spec.get("reverse_of"):
                continue
            if sk not in tables or to not in tables:
                continue
            rid = _forward(links_of(int(tables[sk])), spec, int(tables[to]))
            if rid is None:
                continue
            other = next((t for t in template["tables"] if t["key"] == to), {})
            back = next((f.get("key") for f in other.get("fields") or []
                         if f.get("reverse_of") == spec["key"] and f.get("to") == sk), None)
            rules = tr.reverse_rules(roles, slots, to, back, sk, spec["key"])
            if rules:
                out[(int(tables[to]), int(rid))] = rules
    return out


def _add(tenant_id, table_id, field_id, rules):
    """True when written; False when the field already has a rule of its own."""
    path = _field_meta_path(tenant_id, table_id)
    with config_write_lock(path):   # read, change and write as one: a save meanwhile is not lost
        stored = read_json_or_empty(path)
        if not stored and os.path.exists(path):
            raise ValueError("the field settings cannot be read")   # never written over
        doc = normalize_field_meta(stored, table_id)
        key = f"field_{field_id}"
        entry = (doc.get("fields") or {}).get(key) or {}
        if entry.get("roleAccess") or entry.get("editRoles"):
            return False
        fields = {**(doc.get("fields") or {}), key: {**entry, **rules}}
        new = normalize_field_meta({**doc, "fields": fields}, table_id)
        if validate_field_meta(new):
            raise ValueError("the field settings are not valid")
        write_field_meta(path, new, tenant_id, table_id, ACTOR)
    return True


def repair(tenant_id, templates, links_of):
    """One workspace. -> number of rules added. An install whose step fails is tried
    again at the next start."""
    state = load_state(tenant_id)
    added = 0
    for record in state.get("applied") or []:
        template = templates.get(record.get("templateId"))
        if record.get(DONE) or not record.get("roles") or template is None:
            continue
        try:
            for (table_id, field_id), rules in planned(template, record, links_of).items():
                added += _add(tenant_id, table_id, field_id, rules)
            latest = load_state(tenant_id)   # an apply may have run meanwhile: mark in the fresh file
            for r in latest.get("applied") or []:
                if r.get("id") == record.get("id"):
                    r[DONE] = True
            save_state(tenant_id, latest)
        except Exception:   # noqa: BLE001 -- tried again at the next start
            swallow("template_reverse_repair.install", tenant=tenant_id)
    return added


def _run_all():
    from .tenant_manager import list_all_tenants
    try:
        templates = {tid: tpl for tid, tpl, _err in at.load_all() if tpl}
        conn = None

        def links_of(table_id):
            nonlocal conn
            conn = conn or _pg()
            try:
                return _link_fields(conn.cursor(), table_id)
            except Exception:
                broken, conn = conn, None   # a failed query spoils the transaction: start a new one
                broken.close()
                raise
        try:
            for tenant in list_all_tenants():
                try:
                    added = repair(tenant["tenant_id"], templates, links_of)
                except Exception:   # noqa: BLE001 -- one workspace does not stop the others
                    swallow("template_reverse_repair.tenant", tenant=tenant["tenant_id"])
                    continue
                if added:
                    print(f"[T2697] {tenant['tenant_id']}: {added} rules added to reverse link fields")
        finally:
            if conn is not None:
                conn.close()
    except Exception:   # noqa: BLE001 -- a start never fails over this
        swallow("template_reverse_repair.run")


def start():
    threading.Thread(target=_run_all, daemon=True, name="template-reverse-repair").start()
