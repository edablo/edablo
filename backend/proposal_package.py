# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/proposal_package.py -- T2519: ONE proposal for a whole small app.
#
# Until now no op could name what an earlier op of the same proposal makes: the
# fields needed the id of the table, the page the ids of the fields, so a small
# app took three proposals and three approvals. A PACKAGE is an ordinary proposal
# whose steps may point at earlier steps BY NAME:
#
#   {"kind": "table.create", "as": "tools", "payload": {"name": "Tools", "fields": ["Tool"]}}
#   {"kind": "field.create", "target": {"tableId": "$table:tools"}, "payload": {...}}
#   {"kind": "page.create",  ... "tableId": "$table:tools", "field": "$field:tools.Tool" ...}
#
#   $table:<name>              -> the table id (a number: targets, links, cards, forms)
#   $tableText:<name>          -> the table id as text (widgets on a page want "501")
#   $field:<table>.<Field>     -> "field_<id>"    (<table> = a name from `as`, or
#   $fieldId:<table>.<Field>   -> the id (number)  the id of a table that exists)
#   $row:<name>                -> the row id (a number)
#
# THREE RULES, each enforced here and not by the model's manners:
#
# 1. CHECKED WHOLE, BEFORE ANYTHING IS WRITTEN. The server gives every planned
#    table / field / row a VIRTUAL id, puts those ids where the names stand and
#    runs the SAME validation every single proposal gets (proposal.
#    validate_proposal_semantic) against a context that knows the planned
#    objects (VirtualContext). Nothing is checked less than a single proposal:
#    the package is the same ops, the same allowlist, the same gates, one by one.
#
# 2. THE SERVER RESOLVES, THE CLIENT ONLY REPORTS. While applying, the client
#    tells the server which id a named step produced (POST .../resolve); the
#    server VERIFIES it (new: above the id floor taken at the lock, in the
#    tenant, the name the step gave it), finds the field ids itself by name, and
#    hands back the next steps with real ids. The stored proposal is rewritten
#    with them, so everything that reads a proposal afterwards -- the inverse
#    check, the token guards, dependents, the description -- sees real ids and
#    needs no second code path. The ops as proposed are kept in `template`; a
#    proposal that returns to `proposed` gets them back.
#
# 3. A NAME REACHES ONLY BACKWARDS, AND ONLY INTO THIS PACKAGE. A reference to a
#    step that comes later, or to a name no step gives, is refused at propose
#    time. A reference can never name an existing table by anything but its id,
#    which then passes the ordinary tenant and role checks.
#
# NOT in a package: the kinds that travel alone (delete, type change) -- the
# solo rule of validate_proposal already refuses them -- and automations.
import copy
import json
import re

from .proposal import OpError

__all__ = ["is_package", "has_refs", "build_plan", "virtualise", "VirtualContext", "check",
           "summary", "resolve_ops", "pristine", "PackageNames", "dependents_of", "without"]

VBASE = 9_000_000_000_000          # virtual ids start here; no real id is near
_ALIAS = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,39}$")
_REF = re.compile(r"^\$(table|tableText|field|fieldId|row):(.+)$", re.S)
MAX_REFS_DEPTH = 40

# Kinds a package step may be when it carries a reference. Everything else that
# names an earlier step is refused: a row.update of a row that does not exist
# yet, an automation, a template.
REF_KINDS = ("table.create", "field.create", "field_meta.save", "table_access.save", "page.create", "page.save",
             "sidebar.save", "record_layout.save", "record_form.save", "row.create")
AS_KINDS = ("table.create", "row.create")

# What Baserow can create through POST .../fields. A type outside it would be
# refused by the route at apply time -- after the tables exist.
FIELD_TYPES = ("text", "long_text", "number", "boolean", "date", "single_select", "multiple_select",
               "link_row", "file", "formula", "lookup", "rollup", "count", "email", "url",
               "phone_number", "rating", "duration", "autonumber", "created_on", "last_modified",
               "created_by", "last_modified_by", "multiple_collaborators", "uuid", "password", "ai")
# The fields Baserow gives a table created without `fields`.
_DEFAULT_FIELDS = (("Name", "text"), ("Notes", "long_text"), ("Active", "boolean"))


def _walk(v, fn, depth=0):
    """fn(string) for every string VALUE and dict KEY under v."""
    if depth > MAX_REFS_DEPTH:
        return
    if isinstance(v, str):
        fn(v)
    elif isinstance(v, dict):
        for k, x in v.items():
            if isinstance(k, str):
                fn(k)
            _walk(x, fn, depth + 1)
    elif isinstance(v, list):
        for x in v:
            _walk(x, fn, depth + 1)


def _map(v, fn, depth=0):
    """A copy of v with fn applied to every string value and dict key (fn returns
    the replacement, or the string itself)."""
    if depth > MAX_REFS_DEPTH:
        return v
    if isinstance(v, str):
        return fn(v)
    if isinstance(v, dict):
        out = {}
        for k, x in v.items():
            nk = fn(k) if isinstance(k, str) else k
            out[nk if isinstance(nk, str) else str(nk)] = _map(x, fn, depth + 1)
        return out
    if isinstance(v, list):
        return [_map(x, fn, depth + 1) for x in v]
    return v


# T2578: what a step CARRIES from the data -- the name of a record, the values read before
# the change, names of files, the words of a comment -- is never a reference, however it
# begins. Mirrored in frontend/src/state/proposalPackage.js (test_proposal_mirror).
DATA_KINDS = ("row.update_many", "row.shift", "row.move", "row.duplicate", "row.trash", "comment.create", "comment.resolve")
DATA_KEYS = ("before", "files", "record")


def _names(op):
    """(target, payload) of one op without what it carries from the data."""
    target, payload = op.get("target"), op.get("payload")
    if op.get("kind") in DATA_KINDS:
        return None, None
    if isinstance(target, dict):
        if "files" in target:
            payload = None   # whole lists of files, made by the server
        target = {k: v for k, v in target.items() if k not in DATA_KEYS}
    return target, payload


def _mapped(op, fn):
    """A copy of the op with fn applied where references may stand."""
    target, payload = _names(op)
    new = dict(op)
    if isinstance(target, dict):
        new["target"] = dict(_map(target, fn), **{k: v for k, v in op["target"].items() if k in DATA_KEYS})
    if payload is not None:
        new["payload"] = _map(payload, fn)
    return new


def refs_in(op):
    """Every reference string in the target and payload of one op, in reading order."""
    found = []
    if isinstance(op, dict):
        _walk(list(_names(op)), lambda s: found.append(s) if _REF.match(s) else None)
    return found


def has_refs(op):
    return bool(refs_in(op))


def is_package(proposal):
    """Does this (raw or stored) proposal use the package form at all?"""
    if isinstance(proposal, dict) and isinstance(proposal.get("template"), list):
        return True
    for op in (proposal or {}).get("ops") or [] if isinstance(proposal, dict) else []:
        if isinstance(op, dict) and (op.get("as") not in (None, "") or has_refs(op)):
            return True
    return False


def _parse(ref):
    """'$field:tools.Tool' -> ('field', 'tools', 'Tool'); '$table:tools' -> ('table', 'tools', None)."""
    m = _REF.match(ref)
    kind, body = m.group(1), m.group(2).strip()
    if kind in ("field", "fieldId"):
        table, dot, name = body.partition(".")
        return kind, table.strip(), (name.strip() if dot else "")
    return kind, body, None


def _key(name):
    return str(name or "").strip().casefold()


def _real_tid(s):
    s = str(s if s is not None else "").strip()
    return int(s) if s.isdigit() else None


class Plan:
    """What the steps of a package make, in order. Built without any database."""

    def __init__(self):
        self.tables = {}     # alias -> {index, vid, name, fields: {key: field}}
        self.real = {}       # real table id -> {fields: {key: field}}  (fields this package adds)
        self.rows = {}       # alias -> {index, vid, table}
        self.pages = {}      # pageId -> index
        self.errors = []
        self.uses = {}       # op index -> [ref strings]
        self._n = 0

    def vid(self):
        self._n += 1
        return VBASE + self._n

    def table_of(self, token):
        """The plan entry a table token names: an alias, or the id of a real table."""
        if token in self.tables:
            return self.tables[token]
        tid = _real_tid(token)
        if tid is not None:
            return self.real.setdefault(tid, {"real": tid, "fields": {}})
        return None

    def add_field(self, entry, name, ftype, index, link=None, primary=False, options=None):
        f = {"vid": self.vid(), "name": str(name).strip(), "type": ftype, "index": index,
             "link": link, "primary": primary, "options": options or []}
        entry["fields"][_key(name)] = f
        return f


def _table_token(v):
    """The table a target / link names: ('alias', name) | ('real', id) | (None, None)."""
    if isinstance(v, str) and _REF.match(v):
        kind, name, _f = _parse(v)
        return ("alias", name) if kind in ("table", "tableText") else (None, None)
    tid = _real_tid(v)
    return ("real", tid) if tid is not None else (None, None)


def build_plan(ops):
    """Plan of a raw ops list. Syntax and ORDER are judged here (plan.errors):
    a name is given once, by a step that may give one, and a reference names a
    step that comes EARLIER."""
    plan = Plan()
    for i, op in enumerate(ops or []):
        if not isinstance(op, dict):
            continue
        kind, where = str(op.get("kind") or ""), "ops[%d] %s" % (i, op.get("kind"))
        target = op.get("target") if isinstance(op.get("target"), dict) else {}
        payload = op.get("payload") if isinstance(op.get("payload"), dict) else {}
        used = refs_in(op)
        plan.uses[i] = used
        if used and kind not in REF_KINDS:
            plan.errors.append("%s: this kind of step cannot point at an earlier step (%s) -- only %s can"
                               % (where, used[0], ", ".join(REF_KINDS)))
        for ref in dict.fromkeys(used):
            why = _ref_error(plan, ref)
            if why:
                plan.errors.append("%s: %s" % (where, why))
        alias = op.get("as")
        if alias not in (None, ""):
            if kind not in AS_KINDS:
                plan.errors.append("%s: only %s can be given a name with \"as\"" % (where, " and ".join(AS_KINDS)))
                alias = None
            elif not isinstance(alias, str) or not _ALIAS.match(alias):
                plan.errors.append("%s: \"as\" must be a short name (a letter, then letters, digits, _ or -)" % where)
                alias = None
            elif alias in plan.tables or alias in plan.rows:
                plan.errors.append("%s: the name %r is given twice in this proposal" % (where, alias))
                alias = None
        if kind == "table.create":
            entry = {"index": i, "vid": plan.vid(), "name": str(payload.get("name") or "").strip(), "fields": {}}
            names = payload.get("fields")
            if isinstance(names, list) and names:
                for n, nm in enumerate(names):
                    if isinstance(nm, str) and nm.strip():
                        plan.add_field(entry, nm, "text", i, primary=(n == 0))
                entry["seeded"] = 0
            else:
                for n, (nm, ft) in enumerate(_DEFAULT_FIELDS):
                    plan.add_field(entry, nm, ft, i, primary=(n == 0))
                entry["seeded"] = 2
            plan.tables[alias or "#%d" % i] = entry
        elif kind == "field.create":
            how, tok = _table_token(target.get("tableId", target.get("table_id")))
            entry = plan.table_of(str(tok)) if how else None
            name = str(payload.get("name") or "").strip()
            if entry is not None and name:
                if _key(name) in entry["fields"]:
                    plan.errors.append("%s: the field name %r is used twice in this table" % (where, name))
                else:
                    lhow, ltok = _table_token(payload.get("link_row_table_id"))
                    link = None
                    if payload.get("type") == "link_row" and lhow:
                        link = plan.tables[ltok]["vid"] if lhow == "alias" and ltok in plan.tables else \
                            (ltok if lhow == "real" else None)
                    opts = [str(o.get("value")) for o in payload.get("select_options") or []
                            if isinstance(o, dict) and o.get("value") not in (None, "")]
                    plan.add_field(entry, name, str(payload.get("type") or ""), i, link=link, options=opts)
                    # The way back: Baserow adds a link field to the other table, named
                    # after THIS table (every cross-table link is two-sided, T6).
                    if link is not None and lhow == "alias" and ltok in plan.tables \
                            and plan.tables[ltok] is not entry and entry.get("name"):
                        other = plan.tables[ltok]
                        if _key(entry["name"]) not in other["fields"]:
                            plan.add_field(other, entry["name"], "link_row", i, link=entry.get("vid"))
        elif kind == "row.create" and alias:
            plan.rows[alias] = {"index": i, "vid": plan.vid(),
                                "table": target.get("tableId", target.get("table_id"))}
        elif kind == "page.create":
            pid = str(target.get("pageId") or target.get("page_id") or "").strip()
            if pid:
                plan.pages[pid] = i
    return plan


def _ref_error(plan, ref):
    """Why `ref` cannot be followed at this point of the plan, or None."""
    kind, name, field = _parse(ref)
    if kind in ("table", "tableText"):
        return None if name in plan.tables else \
            "%s names no table an earlier step of this proposal makes (give that step \"as\": \"%s\")" % (ref, name)
    if kind == "row":
        return None if name in plan.rows else \
            "%s names no record an earlier step of this proposal makes" % ref
    if not field:
        return "%s must be written $%s:<table>.<Field name>" % (ref, kind)
    if name in plan.tables:
        return None if _key(field) in plan.tables[name]["fields"] else \
            "%s: no earlier step gives the new table %r a field named %r" % (ref, name, field)
    if _real_tid(name) is None:
        return "%s names no table an earlier step of this proposal makes" % ref
    return None      # a field of a table that exists: looked up by name in the context


# ── virtual ids ──────────────────────────────────────────────────────────────

def _virtual_of(plan, ref, lookup=None):
    """The virtual (or, for an existing field, real) value a reference stands for
    while the package is checked; None when it cannot be followed."""
    kind, name, field = _parse(ref)
    if kind in ("table", "tableText"):
        e = plan.tables.get(name)
        return (e["vid"] if kind == "table" else str(e["vid"])) if e else None
    if kind == "row":
        e = plan.rows.get(name)
        return e["vid"] if e else None
    entry = plan.tables.get(name)
    fid = None
    if entry is not None:
        f = entry["fields"].get(_key(field))
        fid = f["vid"] if f else None
    else:
        tid = _real_tid(name)
        if tid is not None:
            f = (plan.real.get(tid) or {"fields": {}})["fields"].get(_key(field))
            fid = f["vid"] if f else (lookup(tid, field) if lookup else None)
    if fid is None:
        return None
    return fid if kind == "fieldId" else "field_%d" % fid


def virtualise(ops, plan, lookup=None):
    """(ops with virtual ids in place of the names, [references nothing answers])."""
    missing = []

    def sub(s):
        if not _REF.match(s):
            return s
        v = _virtual_of(plan, s, lookup)
        if v is None:
            missing.append(s)
            return s
        return v

    out = []
    for op in ops or []:
        if not isinstance(op, dict):
            out.append(op)
            continue
        out.append(_mapped({k: v for k, v in op.items() if k != "as"}, sub))
    return out, list(dict.fromkeys(missing))


_UIDT = None


def _uidt(ftype):
    global _UIDT
    if _UIDT is None:
        from .ai_common import _TYPE_MAP
        _UIDT = dict(_TYPE_MAP)
    return _UIDT.get(str(ftype or "").replace("_", "") + "field", "SingleLineText")


def _catalog_field(f):
    return {"id": "field_%d" % f["vid"], "fid": f["vid"], "title": f["name"], "name": f["name"],
            "uidt": _uidt(f["type"]), "model": str(f["type"] or "").replace("_", "") + "field",
            "type": f["type"], "options": list(f.get("options") or []), "lookup_options": [],
            "link_table_id": f.get("link"), "link_primary_col": None}


class VirtualContext:
    """LiveContext, plus the tables and fields the package plans to make. Every
    question about something that EXISTS goes to the live context unchanged --
    same tenant boundary, same role, same files."""

    def __init__(self, live, plan):
        self.live, self.plan = live, plan
        self.current = getattr(live, "current", None)
        self._by_vid = {e["vid"]: e for e in plan.tables.values()}

    def __getattr__(self, name):          # everything not overridden: the live answer
        return getattr(self.live, name)

    def _planned(self, tid):
        try:
            return self._by_vid.get(int(tid))
        except (TypeError, ValueError):
            return None

    def visible_fields(self, tid):
        e = self._planned(tid)
        if e is not None:
            return {f["vid"]: _catalog_field(f) for f in e["fields"].values()}
        base = self.live.visible_fields(tid)
        try:
            extra = self.plan.real.get(int(tid))
        except (TypeError, ValueError):
            extra = None
        if base is None or not extra:
            return base
        out = dict(base)
        out.update({f["vid"]: _catalog_field(f) for f in extra["fields"].values()})
        return out

    def _planned_field(self, tid, fid):
        try:
            fid = int(str(fid).replace("field_", ""))
        except (TypeError, ValueError):
            return None
        if fid < VBASE:
            return None
        e = self._planned(tid)
        pools = [e] if e is not None else []
        try:
            if int(tid) in self.plan.real:
                pools.append(self.plan.real[int(tid)])
        except (TypeError, ValueError):
            pass
        for pool in pools:
            for f in pool["fields"].values():
                if f["vid"] == fid:
                    return f
        return None

    def field_def(self, tid, fid):
        f = self._planned_field(tid, fid)
        if f is not None:
            return {"id": f["vid"], "table_id": tid, "name": f["name"], "type": f["type"],
                    "primary": bool(f.get("primary")),
                    "select_options": [{"value": o} for o in f.get("options") or []]}
        return None if self._planned(tid) is not None else self.live.field_def(tid, fid)

    def field_meta_entry(self, tid, fid):
        if self._planned(tid) is not None or self._planned_field(tid, fid) is not None:
            return {}
        return self.live.field_meta_entry(tid, fid)

    def stored_table_config(self, skind, table_id):
        return None if self._planned(table_id) is not None else self.live.stored_table_config(skind, table_id)

    def structure_errors(self, skind, payload, stored=None):
        from . import builder_partial, builder_schema
        from .builder_stored_errors import drop_preexisting_kind_errors
        wanted = builder_schema.table_ids_in(skind, payload)
        real = [t for t in wanted if self._planned(t) is None]
        for t in wanted:                      # tables the planned links point at
            e = self._planned(t)
            for f in (e["fields"].values() if e else ()):
                if f.get("link") and f["link"] < VBASE:
                    real.append(str(f["link"]))
        build = getattr(self.live, "catalog", None) or (lambda ids: builder_schema.build_catalog(self.live.current, ids))
        catalog = build(list(dict.fromkeys(real)))
        tables = catalog.setdefault("tables", {})
        for e in self.plan.tables.values():
            fields = {"field_%d" % f["vid"]: _catalog_field(f) for f in e["fields"].values()}
            tables[str(e["vid"])] = {"id": str(e["vid"]), "name": e["name"], "fields": fields,
                                     "complete": True, "all_ids": set(fields)}
        for tid, extra in self.plan.real.items():
            entry = tables.get(str(tid))
            if entry:
                for f in extra["fields"].values():
                    entry["fields"]["field_%d" % f["vid"]] = _catalog_field(f)
                    entry.setdefault("all_ids", set()).add("field_%d" % f["vid"])
        builder_schema.tolerate_stale_fields(skind, catalog, stored)
        errs = builder_partial.validate_strict(skind, payload, catalog).get("errors") or []
        return drop_preexisting_kind_errors(skind, errs, catalog, stored)


# ── the whole check ──────────────────────────────────────────────────────────

def _words(text, plan):
    """Put the names back where a reason shows a virtual id."""
    for alias, e in plan.tables.items():
        text = text.replace("table %d" % e["vid"], "the new table %r" % (e["name"] or alias))
        text = text.replace(str(e["vid"]), "$table:%s" % alias)
        for f in e["fields"].values():
            text = text.replace("field_%d" % f["vid"], "%r" % f["name"]).replace(str(f["vid"]), "%r" % f["name"])
    for extra in plan.real.values():
        for f in extra["fields"].values():
            text = text.replace("field_%d" % f["vid"], "%r" % f["name"]).replace(str(f["vid"]), "%r" % f["name"])
    if "expected string, got int" in text and "tableId" in text:
        text += " (write $tableText:<name> where a table id is wanted as text)"
    if "expected integer, got str" in text and "tableId" in text:
        text += " (write $table:<name> where a table id is wanted as a number)"
    return text


def _table_name_taken(live, name):
    """The existing table with this name (case ignored), or None -- the rule
    POST /api/raw/tables refuses with, asked before anything is written."""
    from .router_rawdata import _table_name_taken as taken
    return taken((getattr(live, "current", None) or {}).get("tenant_id"), str(name))


def _record_limit_reason(live, new_rows):
    """Why `new_rows` more records do not fit the workspace's plan, or None (no limit
    recorded, no measurement yet, or it fits)."""
    if not new_rows:
        return None
    from . import plan_limits
    from .observability.swallow import swallowed
    from .pg import pg_connect
    tenant = str((getattr(live, "current", None) or {}).get("tenant_id") or "").strip().lower()
    try:
        conn = pg_connect(connect_timeout=6)
        try:
            row = plan_limits.overlay(conn.cursor()).get(tenant)
        finally:
            conn.close()
    except Exception:
        return swallowed("proposal_package.record_limit", None)
    limit = ((row or {}).get("limits") or {}).get("max_records")
    used = ((row or {}).get("usage") or {}).get("records_total")
    if limit is None or used is None or used + new_rows <= limit:
        return None
    return ("the plan of this workspace allows %d records; it has %d and this proposal adds %d"
            % (int(limit), int(used), int(new_rows)))


def _name_reasons(ops, plan, live):
    """What the single-op checks cannot see: names against each other and against
    what exists, types, and links."""
    out = []
    taken, seen = None, {}
    for i, op in enumerate(ops or []):
        if not isinstance(op, dict):
            continue
        kind, where = op.get("kind"), "ops[%d] %s" % (i, op.get("kind"))
        payload = op.get("payload") if isinstance(op.get("payload"), dict) else {}
        target = op.get("target") if isinstance(op.get("target"), dict) else {}
        if kind == "table.create":
            name = str(payload.get("name") or "").strip()
            if not name:
                continue
            if _key(name) in seen:
                out.append("%s: this proposal makes two tables named %r" % (where, name))
            seen[_key(name)] = i
            if taken is None:
                taken = getattr(live, "table_name_taken", None) or (lambda n: _table_name_taken(live, n))
            hit = taken(name)
            if hit:
                out.append("%s: a table named %r already exists -- choose another name, or use that table"
                           % (where, hit))
        elif kind == "field.create":
            ftype = str(payload.get("type") or "").strip()
            name = str(payload.get("name") or "").strip()
            if ftype == "link_row" and payload.get("link_row_table_id") in (None, ""):
                out.append("%s: a link field needs payload.link_row_table_id (a table id or $table:<name>)" % where)
            if _key(name) in ("id", "order"):
                out.append("%s: the field name %r is reserved" % (where, name))
            how, tok = _table_token(target.get("tableId", target.get("table_id")))
            if how == "real" and name:
                have = live.visible_fields(tok) or {}
                if any(_key(f.get("title") or f.get("name")) == _key(name) for f in have.values()):
                    out.append("%s: table %d already has a field named %r" % (where, tok, name))
    return out


def summary(ops):
    """{tables, fields, pages, rows, menu, cards, forms, steps} -- the one line the
    review page shows ("2 new tables, 9 fields, 1 page, 5 example rows")."""
    c = {"tables": 0, "fields": 0, "pages": 0, "rows": 0, "menu": 0, "cards": 0, "forms": 0, "settings": 0}
    for op in ops or []:
        if not isinstance(op, dict):
            continue
        k = op.get("kind")
        p = op.get("payload") if isinstance(op.get("payload"), dict) else {}
        if k == "table.create":
            c["tables"] += 1
            names = p.get("fields")
            c["fields"] += len(names) if isinstance(names, list) and names else len(_DEFAULT_FIELDS)
        elif k == "field.create":
            c["fields"] += 1
        elif k == "page.create":
            c["pages"] += 1
        elif k == "row.create":
            c["rows"] += 1
        elif k == "sidebar.save":
            c["menu"] += 1
        elif k == "record_layout.save":
            c["cards"] += 1
        elif k == "record_form.save":
            c["forms"] += 1
        elif k == "field_meta.save":
            c["settings"] += 1
    c["steps"] = len(ops or [])
    return c


def check(body, live, source=None, max_ops=50):
    """The whole package, before anything is stored: the normalised proposal WITH
    its names (what is stored and later resolved), or ONE OpError listing every
    reason. `live` is a proposal.LiveContext (or a fake in tests)."""
    from .proposal import validate_proposal, _semantic_reasons
    from .proposal_access import by_name
    ops = body.get("ops") if isinstance(body, dict) else None
    norm = validate_proposal(body, source=source, max_ops=max_ops)    # shape, allowlist, solo rule
    for op, raw in zip(norm["ops"], (body or {}).get("ops") or []):   # validate_op keeps known keys only
        if isinstance(raw, dict) and raw.get("as") not in (None, ""):
            op["as"] = raw["as"]
    plan = build_plan(ops)
    reasons = list(plan.errors) + by_name(norm["ops"])   # T2562
    if not reasons:
        def lookup(tid, field):
            for fid, f in (live.visible_fields(tid) or {}).items():
                if _key(f.get("title") or f.get("name")) == _key(field):
                    return fid
            return None
        virtual, missing = virtualise(norm["ops"], plan, lookup)
        reasons += ["%s names a field that does not exist (or that you may not see)" % m for m in missing]
        if not missing:
            ctx = VirtualContext(live, plan)
            reasons += [_words(r, plan) for r in _semantic_reasons(dict(norm, ops=virtual), ctx)]
            reasons += _name_reasons(norm["ops"], plan, live)
            limit = getattr(live, "record_limit_reason", None) or (lambda n: _record_limit_reason(live, n))
            why = limit(summary(norm["ops"])["rows"]) if limit else None
            if why:
                reasons.append(why)
    if reasons:
        raise OpError("proposal rejected (%d reason%s):\n- %s"
                      % (len(reasons), "" if len(reasons) == 1 else "s", "\n- ".join(reasons)))
    norm["package"] = summary(norm["ops"])
    return norm


# ── while applying: names -> real ids ────────────────────────────────────────

_NO_DEFAULT_ROUTE = ("automation.create", "automation.node")   # create or change: not guessable


def fill_routes(body):
    """A step that names its kind but no `endpoint` gets the route of that kind (the
    first one on the allowlist: the plain single write), and its method. Every kind but
    two has one obvious route, and a model that had to guess it lost a round per guess.
    A step that names an endpoint is left exactly as sent -- and judged as sent."""
    from .proposal import ALLOWED_OPS
    ops = body.get("ops") if isinstance(body, dict) else None
    if not isinstance(ops, list):
        return body
    out = []
    for op in ops:
        routes = ALLOWED_OPS.get(op.get("kind")) if isinstance(op, dict) else None
        if routes and not str(op.get("endpoint") or "").strip() and op.get("kind") not in _NO_DEFAULT_ROUTE:
            want = str(op.get("method") or "").upper()
            pick = next((r for r in routes if r[0] == want), None) if want else routes[0]
            if pick:
                op = dict(op, method=pick[0], endpoint=pick[1])
        out.append(op)
    return dict(body, ops=out)


def pristine(proposal):
    """The proposal as it was proposed: `template` back in `ops`. Unchanged when
    it was never resolved."""
    if not isinstance(proposal, dict) or not isinstance(proposal.get("template"), list):
        return proposal
    out = {k: v for k, v in proposal.items() if k != "template"}
    out["ops"] = copy.deepcopy(proposal["template"])
    return out


def template_of(proposal):
    return (proposal or {}).get("template") if isinstance((proposal or {}).get("template"), list) \
        else (proposal or {}).get("ops") or []


def aliases(ops):
    """{alias: {"kind": 'table'|'row', "index": i}} of a template."""
    out = {}
    for i, op in enumerate(ops or []):
        if isinstance(op, dict) and isinstance(op.get("as"), str) and op.get("kind") in AS_KINDS:
            out[op["as"]] = {"kind": "table" if op["kind"] == "table.create" else "row", "index": i}
    return out


def resolve_ops(template, bindings, field_id):
    """(ops, pending): the template with every name that can be followed NOW
    replaced by its real id. `bindings` = {alias: id} (verified by the caller);
    `field_id(table_id, name)` -> id or None, read from the database. `pending`
    = indexes of the steps that still carry a name."""
    known = aliases(template)

    def sub(s):
        if not _REF.match(s):
            return s
        kind, name, field = _parse(s)
        if kind in ("table", "tableText", "row"):
            want = "row" if kind == "row" else "table"
            if known.get(name, {}).get("kind") != want or name not in bindings:
                return s
            return str(int(bindings[name])) if kind == "tableText" else int(bindings[name])
        tid = int(bindings[name]) if known.get(name, {}).get("kind") == "table" and name in bindings \
            else (_real_tid(name) if name not in known else None)
        if tid is None:
            return s
        fid = field_id(tid, field)
        if fid is None:
            return s
        return int(fid) if kind == "fieldId" else "field_%d" % int(fid)

    ops, pending = [], []
    for i, op in enumerate(template or []):
        new = _mapped(op, sub)
        ops.append(new)
        if has_refs(new):
            pending.append(i)
    return ops, pending


# ── names for the description ────────────────────────────────────────────────

class PackageNames:
    """proposal_describe names: a planned table / field answers with the name the
    package gives it; everything else is the live answer."""

    def __init__(self, live_names, ops):
        self.live, self.plan = live_names, build_plan(ops)

    def __getattr__(self, name):
        return getattr(self.live, name)

    def _entry(self, tid):
        s = str(tid)
        if _REF.match(s):
            kind, name, _f = _parse(s)
            return self.plan.tables.get(name) if kind in ("table", "tableText") else None
        return None

    def table(self, tid):
        e = self._entry(tid)
        return (e["name"] or None) if e is not None else (None if _REF.match(str(tid)) else self.live.table(tid))

    def field(self, tid, fid):
        s = str(fid)
        s = s if _REF.match(s) else "$field:" + s if s.startswith("$") else s
        if _REF.match(s):
            kind, name, field = _parse(s)
            if kind not in ("field", "fieldId"):
                return None
            e = self.plan.tables.get(name) or self.plan.real.get(_real_tid(name) or -1)
            f = (e or {"fields": {}})["fields"].get(_key(field))
            return {"name": f["name"], "type": f["type"]} if f else {"name": field, "type": None}
        return None if self._entry(tid) is not None or _REF.match(str(tid)) else self.live.field(tid, fid)

    def options(self, tid, fid):
        return None if _REF.match(str(tid)) or _REF.match(str(fid)) else self.live.options(tid, fid)

    def option_list(self, tid, fid):
        return None if _REF.match(str(tid)) or _REF.match(str(fid)) else self.live.option_list(tid, fid)

    def field_type(self, tid, fid):
        return None if _REF.match(str(tid)) or _REF.match(str(fid)) else self.live.field_type(tid, fid)


# ── taking one part out ──────────────────────────────────────────────────────

def _label(op, i):
    p = op.get("payload") if isinstance(op.get("payload"), dict) else {}
    t = op.get("target") if isinstance(op.get("target"), dict) else {}
    k = op.get("kind")
    if k == "table.create":
        return "the table %r" % (p.get("name") or "?")
    if k == "field.create":
        return "the field %r" % (p.get("name") or "?")
    if k in ("page.create", "page.save"):
        return "the page %r" % (p.get("title") or t.get("pageId") or "?")
    if k == "sidebar.save":
        return "the menu"
    if k == "row.create":
        return "an example record"
    return "step %d (%s)" % (i + 1, k)


def dependents_of(ops, index):
    """Why step `index` cannot be taken out: the LATER steps that need it, as
    sentences. [] = it can go."""
    ops = list(ops or [])
    if not (0 <= index < len(ops)) or not isinstance(ops[index], dict):
        return ["there is no such step"]
    op = ops[index]
    kind = op.get("kind")
    payload = op.get("payload") if isinstance(op.get("payload"), dict) else {}
    target = op.get("target") if isinstance(op.get("target"), dict) else {}
    needs = []
    alias = op.get("as") if isinstance(op.get("as"), str) else None
    page = str(target.get("pageId") or "") if kind == "page.create" else ""
    fname, ftable = None, None
    if kind == "field.create":
        fname = _key(payload.get("name"))
        v = target.get("tableId", target.get("table_id"))
        if isinstance(v, str) and _REF.match(v):
            ftable = _parse(v)[1]
        else:
            ftable = str(v)
    for j in range(index + 1, len(ops)):
        later = ops[j]
        if not isinstance(later, dict):
            continue
        hit = False
        for ref in refs_in(later):
            rk, name, field = _parse(ref)
            if alias and name == alias:
                hit = True
            if fname and rk in ("field", "fieldId") and name == ftable and _key(field) == fname:
                hit = True
        if page:
            found = []
            _walk(later.get("payload"), lambda s: found.append(1) if s == page else None)
            if found or (later.get("kind") == "page.save"
                         and str((later.get("target") or {}).get("pageId") or "") == page):
                hit = True
        if hit:
            needs.append("%s needs it" % _label(later, j))
    return list(dict.fromkeys(needs))


def without(ops, index):
    return [op for i, op in enumerate(ops or []) if i != index]


def names_for(prop, live_names):
    """`live_names` (proposal_describe.LiveNames), knowing the planned tables and fields
    when `prop` is a package."""
    return PackageNames(live_names, (prop or {}).get("ops") or []) if is_package(prop) else live_names


def with_parts(out, row):
    """Add `parts` to a served row: for a WAITING package, which steps can be taken
    out and, when not, which later step needs them."""
    prop = (row or {}).get("proposal") or {}
    ops = prop.get("ops") or []
    if (row or {}).get("status") == "proposed" and len(ops) > 1 and is_package(prop):
        out["parts"] = [{"index": i, "needed": dependents_of(ops, i)} for i in range(len(ops))]
    return out


def own_new_table(current, table_id, ops):
    """True when this request writes example records of a package into a table THAT
    package created -- the one write of a signed-in session that names no widget (a
    table born a second ago is on no page yet). All of it is read from the stored row,
    nothing from the request but the proposal id in its provenance:
      * the proposal is in this workspace and the caller may edit the structure;
      * the table is one the proposal's own table.create step made (the id the server
        verified against the id floor when it was reported, id_floor.bindings);
      * while `applying`, by the very person who locked it: add and delete (roll back);
        once `applied` or `failed`: delete only (Undo).
    Anything else answers False and the ordinary refusal stands."""
    from . import ai_proposals, provenance
    from .tenant_settings import can_edit_schema
    pid = (provenance.get_provenance() or {}).get("proposalId")
    if not pid or not can_edit_schema(current):
        return False
    tenant = (current or {}).get("tenant_id")
    row, stored = ai_proposals.get(tenant, pid), ai_proposals._stored(tenant, pid)
    if not row or not stored:
        return False
    prop, floor = stored[1] or {}, stored[2] or {}
    prop, floor = (json.loads(x) if isinstance(x, str) else x for x in (prop, floor))
    names = {str(o.get("as")) for o in prop.get("template") or []
             if isinstance(o, dict) and o.get("kind") == "table.create" and o.get("as")}
    bound = floor.get("bindings") or {}
    if not any(str(bound.get(n)) == str(table_id) for n in names):
        return False
    wanted = {op for op, _fb in ops or []}
    status = row.get("status")
    if status == "applying":
        me = str(((current or {}).get("session") or {}).get("login") or "")
        return bool(me) and row.get("status_by") == me and wanted <= {"allowAddRow", "allowCreateRecord", "allowDelete"}
    return status in ("applied", "failed") and wanted <= {"allowDelete"}
