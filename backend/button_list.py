# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2700 -- which saved buttons let a role change a field that is locked for it?

  python3 -m backend.button_list <workspace id> [<workspace id> ...] | --all
  edablo button-rights            the same for all workspaces, in the image

Reads the PUBLISHED pages, record cards and forms and, from the database, only its
structure and settings (names of tables, fields, links, roles): no record, and the
session is read-only. Nothing is written. The answer comes from button_rights.extra, the
same function the note in the editor and the connector use.

One line per button:
  workspace | page or card | button | role (locked fields it can change with it) | what it writes
"for all roles" behind the button = nobody chose roles for it. A role stands in a line only
when it can open the page or card and is shown the section, the block and the button (the
functions that strip a page and a card for a role decide that). Only counted: buttons that
are switched off, and quick actions of a card, which this rule does not touch.

Exit: 0 = read; 2 = nothing to read: no such workspace, or none of its buttons sets values
or opens a form (with --all that is an answer, not an error).
"""
import copy
import functools
import json
import os
import sys
from collections import Counter

from . import button_notes, button_rights, tenant_paths as TP

WORDS = {"today": "today", "now": "now", "tomorrow": "tomorrow", "nextMonday": "next Monday", "inOneWeek": "in one week",
         "firstOfNextMonth": "1st of next month", "inOneMonth": "in one month", "currentUser": "the person who pressed",
         "nextFridayAfterValue": "next Friday after its date", "oneWeekAfterValue": "one week after its date",
         "twoWeeksAfterValue": "two weeks after its date", "fourWeeksAfterValue": "four weeks after its date"}


def files(folder):
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else ():
        if name.endswith(".json"):
            with open(os.path.join(folder, name), encoding="utf-8") as f:
                yield name[:-5], json.load(f)


def hidden(b):
    return b.get("hidden") is True or b.get("visibility") == "hidden"


def quick_actions(node):
    if isinstance(node, dict):
        own = node.get("cardActions")
        return sum(isinstance(a, dict) and bool(a.get("type")) for a in own.values()) if isinstance(own, dict) else \
            sum(quick_actions(v) for v in node.values())
    return sum(quick_actions(v) for v in node) if isinstance(node, list) else 0


class Names:
    """Tables and fields in words, each table read once."""

    def __init__(self, tenant):
        from .dependencies import sidebar_page_map, tenant_table_names
        self.tables = {str(k): v for k, v in (tenant_table_names(tenant) or {}).items()}
        self.pages = sidebar_page_map(tenant)
        self.fields = {}

    def table(self, tid):
        return self.tables.get(str(tid)) or "table %s" % tid

    def page(self, pid):
        at = self.pages.get(pid) or {}
        return 'page "%s"' % " / ".join(x for x in (at.get("section"), at.get("subsection")) if x) if at else "page %s (not in the menu)" % pid

    def field(self, tid, fid):
        from .button_press import catalog_of
        if tid not in self.fields:
            self.fields[tid] = {f: n for f, n, _m in catalog_of(tid)}
        return "%s.%s" % (self.table(tid), self.fields[tid].get(fid) or "deleted field %s" % fid)

    def value(self, tid, val):
        if isinstance(val, dict):
            src = val.get("src")
            if src == "otherField":
                fid = str(val.get("field") or "").replace("field_", "")
                return "the value of " + (self.field(tid, int(fid)) if fid.isdigit() else "another field")
            return WORDS.get(src) or json.dumps(val, ensure_ascii=False)
        if val is None or val == "" or val == []:
            return "(empty)"
        return {True: "yes", False: "no"}[val] if isinstance(val, bool) else '"%s"' % (
            ", ".join(map(str, val)) if isinstance(val, list) else val)


def link_targets():
    from .pg import pg_connect
    from .schema_lookup import link_meta

    def target(fid):
        conn = pg_connect()
        try:
            return (link_meta(conn.cursor(), fid) or [None])[0]
        finally:
            conn.close()
    return target


def writes(b, host, tenant, names):
    """What the button does, in words."""
    a, target = b.get("action") or {}, link_targets()

    def sets(button, at):
        return ["%s = %s" % (names.field(t, f), names.value(t, v)) for t, f, v in button_rights.writes(button, at, target)]
    if a.get("kind") != "form":
        return "sets " + ", ".join(sets(b, host))
    form = button_notes._form(tenant, a, TP.NS_LIVE) or {}
    table = int(a["tableId"])
    parts = {own: [names.field(table, f) for f, o in button_rights.form_fields(form) if o == own] for own in (False, True)}
    text = 'opens the form "%s" with %s' % (form.get("name") or a.get("formId") or "all fields", ", ".join(parts[False]) or "no field to fill in")
    if parts[True]:
        text += "; filled in by the form: " + ", ".join(parts[True])
    also = sets({"action": {"kind": "setValues", "alsoSet": form.get("alsoSet")}}, table)
    return text + ("; also sets " + ", ".join(also) if also else "")


def person(tenant, role):
    return {"tenant_id": tenant, "role": role, "user": {"roles": [role], "role": role}, "session": {"login": "check"}}


def key(b):
    return json.dumps(b, sort_keys=True)


def places(tenant, names, left):
    """(where, shown, table the button stands on, button), published ones only.
    shown(role) = the buttons of this page or card that the server gives this role."""
    from fastapi import HTTPException
    from .page_role_strip import strip_blocked_pieces
    from .recordlayout_perms import strip_record_layouts_for_role
    from .recordlayout_schema import normalize_record_layouts
    from .table_reach import nav_page_blocked, reachable_tables

    def on_page(page, cfg):
        def shown(role):
            if nav_page_blocked(person(tenant, role), page):
                return set()
            try:
                return {key(b) for _h, b in button_notes.placed(strip_blocked_pieces(copy.deepcopy(cfg), {role}))}
            except HTTPException:
                return set()      # every view of the page is closed to this role
        return functools.lru_cache(maxsize=None)(shown)

    def on_card(table, cfg):
        def shown(role):
            me = person(tenant, role)
            if table not in (reachable_tables(me) or ()):
                return set()
            return {key(b) for _h, b in button_notes.placed(strip_record_layouts_for_role(cfg, me), table)}
        return functools.lru_cache(maxsize=None)(shown)

    for page, cfg in files(TP.page_configs_dir(tenant, TP.NS_LIVE)):
        left["quick actions of cards, not touched by this rule"] += quick_actions(cfg)
        shown = on_page(page, cfg)
        for host, b in button_notes.placed(cfg):
            yield names.page(page), shown, host, b
    for table, cfg in files(TP.record_layouts_dir(tenant, TP.NS_LIVE)):
        if table.isdigit():
            left["quick actions of cards, not touched by this rule"] += quick_actions(cfg)
            cfg = normalize_record_layouts(cfg, int(table))
            shown = on_card(int(table), cfg)
            for lay in cfg.get("layouts") or []:
                for host, b in button_notes.placed(lay, int(table)):
                    yield 'card "%s" of %s' % ((lay or {}).get("name") or "Layout", names.table(table)), shown, host, b


def listing(tenant):
    """-> (lines, Counter); a line = (where, button, for all roles, {role: [field]}, what it writes)."""
    from .roles_pool import active_slots
    from .tenant_settings import load_tenant_roles
    cfg = load_tenant_roles(tenant)
    labels = {r: (cfg.get(r) or {}).get("label") or r for r in active_slots(cfg) if r != "owner"}
    lines, left, names = [], Counter(), Names(tenant)
    for where, shown, host, b in places(tenant, names, left):
        if button_rights.signature(b) is None:
            continue
        left["buttons read"] += 1
        if hidden(b):
            left["switched off"] += 1
            continue
        by_role = {}
        for role, table, field in button_notes.rights(b, host, tenant, TP.NS_LIVE):
            if role in labels:
                by_role.setdefault(role, []).append(names.field(table, field))
        gains = {labels[r]: list(dict.fromkeys(f)) for r, f in by_role.items() if key(b) in shown(r)}
        if gains:
            lines.append((where, b.get("label") or "(no name)", not b.get("roles") and not b.get("ownerOnly"), gains, writes(b, host, tenant, names)))
        elif by_role:
            left["write a locked field, but no such role sees the button"] += 1
        else:
            left["write no locked field"] += 1
    return lines, left


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 2
    os.environ["PGOPTIONS"] = "-c default_transaction_read_only=on"   # before the first connection
    everyone = argv == ["--all"]
    if everyone:
        from .tenant_manager import list_all_tenants
        argv = [t["tenant_id"] for t in list_all_tenants() or [] if t.get("tenant_id")]
    empty = []
    for tenant in argv:
        lines, left = listing(tenant)
        print("\n== %s: %d button(s) let a role change a field that is locked for it" % (tenant, len(lines)))
        for where, label, wide, gains, does in lines:
            who = "; ".join("%s (locked: %s)" % (r, ", ".join(f)) for r, f in gains.items())
            print(" | ".join((tenant, where, 'button "%s"%s' % (label, ", for all roles" if wide else ""), who, does)).replace("\n", " "))
        print("   counted: " + "; ".join("%s: %d" % kv for kv in sorted(left.items()) if kv[1]))
        if not left["buttons read"]:
            empty.append(tenant)
    if not argv or (empty and not everyone):
        print("NOTHING WAS READ%s: no published button that sets values or opens a form, or this is the wrong folder or the "
              "wrong workspace id. This is not an empty list." % (" for " + ", ".join(empty) if empty else ""), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
