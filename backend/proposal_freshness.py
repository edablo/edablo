# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/proposal_freshness.py -- T2259: can a WAITING proposal still be applied?
#
# the maintainer 2026-11-22 on the AI proposals page: "I do not want to see anything here
# that other changes have made out of date; I cannot tell which ones I can do."
# Until now the panel learnt it only at Apply (a refusal), and then a person had to
# "Close as superseded" by hand (T2247, way 3).
#
# This module answers the question BEFORE the click, for every `proposed` row, by
# READING the current structure -- Baserow tables / fields straight from Postgres
# (no cache: a cached schema could lag), the draft configs and the field settings
# from their files. Like the rest of the store it executes NO op (invariant T1754):
# it compares what an op would produce with what is there now.
#
# Every op gets one verdict:
#   done        what the op would produce is already there
#   applicable  the op can run against what is there now
#   conflict    the op cannot run any more (its object is gone, a whole-config save
#               was overtaken by another save and the element differs, a field of
#               that name exists with another type, ...) -- with the reason
#   unknown     this module cannot tell (a kind it does not read, a reference to an
#               object the same proposal creates, a read that failed)
# and the proposal the combination:
#   every op done                                   -> done      (auto-closed)
#   any conflict, or a done op that would FAIL if
#   run again next to ops that are not done         -> conflict  (left as it is)
#   any unknown                                     -> unknown   (stays in Waiting)
#   otherwise                                       -> applicable
#
# CAUTION (T2247): only `done` closes anything, and `done` needs certainty. A read
# that fails is `unknown`, never "the object is gone"; an equality is a strict JSON
# equality, so a normalisation difference reads as "differs" -- which ends as
# `applicable` or `conflict`, never as a wrong close. A row left waiting costs a
# click; a row closed by mistake loses a change nobody reviewed.

import json

from . import ai_proposals as ap

DONE, APPLICABLE, CONFLICT, UNKNOWN = "done", "applicable", "conflict", "unknown"
SYSTEM = "system"
DONE_REASON = "The changes of this proposal are already in the data / draft"
SWEEP_LIMIT = 200

# Kinds whose second run is refused (create something that exists, remove what is
# gone): a done op of these next to ops that are NOT done makes the apply fail.
_REPEAT_FAILS = ("table.create", "field.create", "page.create", "field.delete", "table.delete",
                 "page.delete", "field.type_change")
_WHAT = {"page.save": "page", "sidebar.save": "menu", "record_layout.save": "record card",
         "record_form.save": "record form", "page.create": "page"}
# Keys a whole-config save stamps itself; never part of "the same content".
_VOLATILE = ("_rev", "_missing", "_savedAt", "_savedBy", "_updated_at", "updatedAt")


class ReadError(Exception):
    """A structure read failed: the verdict is `unknown`, never "gone"."""


def _int(v):
    s = str(v if v is not None else "").strip()
    if s.startswith("field_"):
        s = s[6:]
    return int(s) if s.isdigit() else None


def _tid(t):
    return _int(t.get("tableId", t.get("table_id")))


def _fid(t):
    return _int(t.get("fieldId", t.get("field_id")))


def _model_of(btype):
    """Baserow field type ('long_text') -> content-type model ('longtextfield')."""
    return str(btype or "").replace("_", "").strip().lower() + "field"


def _clean(cfg):
    if isinstance(cfg, dict):
        return {k: _clean(v) for k, v in cfg.items() if k not in _VOLATILE}
    if isinstance(cfg, list):
        return [_clean(v) for v in cfg]
    return cfg


def _same(a, b):
    return json.dumps(_clean(a), sort_keys=True, default=str) == json.dumps(_clean(b), sort_keys=True, default=str)


class Structure:
    """The live answers for one tenant. Every method raises ReadError when it
    cannot answer; tests pass a scripted stand-in with the same methods."""

    def __init__(self, tenant_id):
        self.tenant_id = tenant_id
        self._tables, self._fields = {}, {}

    def _q(self, sql, args):
        from .pg import pg_connect
        try:
            conn = pg_connect(connect_timeout=6)
        except Exception as e:   # pg_connect raises HTTPException 503 on an exhausted pool
            raise ReadError(str(e))
        try:
            with conn.cursor() as cur:
                cur.execute(sql, args)
                return cur.fetchall()
        except Exception as e:
            raise ReadError(str(e))
        finally:
            conn.close()

    def table(self, tid):
        """'live' | 'gone' (no row, or trashed) | 'foreign' (another tenant's)."""
        if tid not in self._tables:
            from .tenant_context import tenant_app_ids
            rows = self._q("SELECT database_id, trashed FROM database_table WHERE id=%s", (int(tid),))
            if not rows:
                self._tables[tid] = "gone"
            else:
                try:
                    apps = {int(a) for a in tenant_app_ids(self.tenant_id) or ()}
                except Exception as e:
                    raise ReadError(str(e))
                if int(rows[0][0]) not in apps:
                    self._tables[tid] = "foreign"
                else:
                    self._tables[tid] = "gone" if rows[0][1] else "live"
        return self._tables[tid]

    def table_names(self):
        """Names (casefolded) of the tenant's live tables."""
        from .tenant_context import tenant_app_ids
        try:
            apps = [int(a) for a in tenant_app_ids(self.tenant_id) or ()]
        except Exception as e:
            raise ReadError(str(e))
        if not apps:
            raise ReadError("no apps for tenant")
        rows = self._q("SELECT name FROM database_table WHERE database_id = ANY(%s) AND NOT trashed", (apps,))
        return {str(r[0] or "").strip().casefold() for r in rows}

    def fields(self, tid):
        """{fid: {name, model}} of the table's LIVE (untrashed) fields."""
        if tid not in self._fields:
            rows = self._q("SELECT f.id, f.name, ct.model, f.description FROM database_field f "
                           "JOIN django_content_type ct ON ct.id = f.content_type_id "
                           "WHERE f.table_id=%s AND NOT f.trashed", (int(tid),))
            self._fields[tid] = {int(r[0]): {"name": r[1], "model": r[2], "description": r[3]} for r in rows}
        return self._fields[tid]

    def link_table(self, fid):
        rows = self._q("SELECT link_row_table_id FROM database_linkrowfield WHERE field_ptr_id=%s", (int(fid),))
        return int(rows[0][0]) if rows and rows[0][0] is not None else None

    def field_meta(self, tid, fid):
        from .router_recordform import _fm_path
        from .atomic_json import read_json_or_empty
        from .field_meta_schema import normalize_field_meta
        try:
            cfg = normalize_field_meta(read_json_or_empty(_fm_path(int(tid), self.tenant_id)), tid)
        except Exception as e:
            raise ReadError(str(e))
        return (cfg.get("fields") or {}).get("field_%d" % int(fid)) or {}

    def table_access(self, tid):   # T2562
        from .proposal_access import roles_now
        try:
            return roles_now(self.tenant_id, tid)
        except Exception as e:
            raise ReadError(str(e))

    def page_exists(self, page_id):
        from .router_pageconfig import page_missing
        try:
            return not page_missing(page_id, self.tenant_id)
        except Exception as e:
            raise ReadError(str(e))

    def page_in_draft_menu(self, page_id):
        from .unlinked_pages import _draft_menu_ids
        try:
            return str(page_id) in _draft_menu_ids(self.tenant_id)
        except Exception as e:
            raise ReadError(str(e))

    def config(self, kind, target):
        """(the DRAFT config a whole-config op writes over, its _rev) -- (None, None)
        when there is no file. The same file the apply's revision guard reads."""
        import os
        from .atomic_json import read_json_or_empty
        from .tenant_paths import NS_DRAFT, sidebar_config_dir
        try:
            if kind in ("page.save", "page.create"):
                from .router_pageconfig import _path
                path = _path(str(target.get("pageId") or target.get("page_id") or ""), self.tenant_id, NS_DRAFT)
            elif kind == "sidebar.save":
                path = os.path.join(sidebar_config_dir(self.tenant_id, NS_DRAFT), "full_config.json")
            elif kind == "record_layout.save":
                from .router_recordlayout import _path
                path = _path(int(_tid(target)), self.tenant_id, NS_DRAFT)
            elif kind == "record_form.save":
                from .router_recordform import _path
                path = _path(int(_tid(target)), self.tenant_id, NS_DRAFT)
            else:
                return None, None
            if not os.path.exists(path):
                return None, None
            cfg = read_json_or_empty(path)
        except Exception as e:
            raise ReadError(str(e))
        cfg = cfg if isinstance(cfg, dict) else {}
        return cfg, cfg.get("_rev")


def _v(state, reason=""):
    return {"state": state, "reason": reason}


# -- per kind -------------------------------------------------------------------

def _table_of(op, s):
    """(tid, None) for a live table of this tenant, or (None, verdict)."""
    t = op.get("target") if isinstance(op.get("target"), dict) else {}
    tid = _tid(t)
    if tid is None:
        return None, _v(UNKNOWN, "the table is created by this proposal or not named")
    st = s.table(tid)
    if st == "foreign":
        return None, _v(UNKNOWN, "table %d is not readable here" % tid)
    if st == "gone":
        return None, _v(CONFLICT, "table %d no longer exists" % tid)
    return tid, None


def _field_create(op, s):
    tid, bad = _table_of(op, s)
    if bad:
        return bad
    p = op.get("payload") or {}
    name = str(p.get("name") or "").strip()
    if not name:
        return _v(UNKNOWN, "the field has no name")
    fields = s.fields(tid)
    exact = [(fid, f) for fid, f in fields.items() if str(f["name"] or "").strip() == name]
    if exact:
        fid, f = exact[0]
        if f["model"] != _model_of(p.get("type")):
            return _v(CONFLICT, "a field \"%s\" already exists in this table with another type" % name)
        link = p.get("link_row_table_id")
        if link is not None and s.link_table(fid) != _int(link):
            return _v(CONFLICT, "a field \"%s\" already exists, linked to another table" % name)
        return _v(DONE, "field \"%s\" already exists" % name)
    if any(str(f["name"] or "").strip().casefold() == name.casefold() for f in fields.values()):
        return _v(CONFLICT, "a field with the name \"%s\" (other letter case) already exists" % name)
    return _v(APPLICABLE)


def _field_live(op, s):
    """(tid, fid, field) of the op's target field, or verdict."""
    tid, bad = _table_of(op, s)
    if bad:
        return None, None, None, bad
    fid = _fid(op.get("target") or {})
    if fid is None:
        return None, None, None, _v(UNKNOWN, "the field is created by this proposal or not named")
    f = s.fields(tid).get(fid)
    return tid, fid, f, None


def _field_update(op, s):
    tid, fid, f, bad = _field_live(op, s)
    if bad:
        return bad
    if f is None:
        return _v(CONFLICT, "field %d no longer exists" % fid)
    p = op.get("payload") or {}
    new_name = p.get("name")
    if isinstance(new_name, str) and new_name.strip() and new_name.strip() != str(f["name"] or "").strip():
        if any(str(o["name"] or "").strip() == new_name.strip() for k, o in s.fields(tid).items() if k != fid):
            return _v(CONFLICT, "another field is already called \"%s\"" % new_name.strip())
    if p and set(p) <= {"name", "description"}:
        same = all(str(p[k] or "").strip() == str(f.get(k) or "").strip() for k in p)
        if same:
            return _v(DONE, "field %d already has these settings" % fid)
    return _v(APPLICABLE)


def _field_type_change(op, s):
    tid, fid, f, bad = _field_live(op, s)
    if bad:
        return bad
    if f is None:
        return _v(CONFLICT, "field %d no longer exists" % fid)
    p = op.get("payload") or {}
    if f["model"] == _model_of(p.get("type")):
        if set(p) <= {"type"}:
            return _v(DONE, "field %d already has type %s" % (fid, p.get("type")))
        return _v(UNKNOWN, "the field already has this type; its other settings were not compared")
    return _v(APPLICABLE)


def _field_delete(op, s):
    t = op.get("target") if isinstance(op.get("target"), dict) else {}
    tid, fid = _tid(t), _fid(t)
    if tid is None or fid is None:
        return _v(UNKNOWN, "the field is not named")
    st = s.table(tid)
    if st == "foreign":
        return _v(UNKNOWN, "table %d is not readable here" % tid)
    if st == "gone":
        return _v(DONE, "the table of field %d no longer exists" % fid)
    if fid not in s.fields(tid):
        return _v(DONE, "field %d no longer exists" % fid)
    return _v(APPLICABLE)


def _table_delete(op, s):
    tid = _tid(op.get("target") or {})
    if tid is None:
        return _v(UNKNOWN, "the table is not named")
    st = s.table(tid)
    if st == "foreign":
        return _v(UNKNOWN, "table %d is not readable here" % tid)
    return _v(DONE, "table %d no longer exists" % tid) if st == "gone" else _v(APPLICABLE)


def _table_create(op, s):
    name = str((op.get("payload") or {}).get("name") or "").strip()
    if not name:
        return _v(UNKNOWN, "the table has no name")
    if name.casefold() in s.table_names():
        # Its fields are not compared: "already exists" is not "the same table".
        return _v(CONFLICT, "a table \"%s\" already exists" % name)
    return _v(APPLICABLE)


def _field_meta(op, s):
    tid, fid, f, bad = _field_live(op, s)
    if bad:
        return bad
    if f is None:
        return _v(CONFLICT, "field %d no longer exists" % fid)
    p = op.get("payload")
    if not isinstance(p, dict) or not p:
        return _v(UNKNOWN, "no settings to compare")
    cur = s.field_meta(tid, fid)
    for k, v in p.items():
        if v is None:
            if k in cur:
                return _v(APPLICABLE)
        elif k not in cur or not _same(cur[k], v):
            return _v(APPLICABLE)
    return _v(DONE, "the field settings are already in place")


def _table_access(op, s):   # T2562
    tid, bad = _table_of(op, s)
    if bad:
        return bad
    from .proposal_access import canonical
    now = s.table_access(tid)
    if now == canonical((op.get("payload") or {}).get("roles")):
        return _v(DONE, "table %d already has this access" % tid)
    if now != canonical((op.get("target") or {}).get("before")):
        return _v(CONFLICT, "who may see table %d was changed after this proposal was made" % tid)
    return _v(APPLICABLE)


def _page_delete(op, s):
    pid = str((op.get("target") or {}).get("pageId") or (op.get("target") or {}).get("page_id") or "").strip()
    if not pid:
        return _v(UNKNOWN, "the page is not named")
    if not s.page_exists(pid):
        return _v(DONE, "page %s no longer exists" % pid)
    if not s.page_in_draft_menu(pid):
        return _v(DONE, "page %s is no longer in the draft menu" % pid)
    return _v(APPLICABLE)


def _page_create(op, s):
    t = op.get("target") or {}
    pid = str(t.get("pageId") or t.get("page_id") or "").strip()
    if not pid:
        return _v(UNKNOWN, "the page is not named")
    if not s.page_exists(pid):
        return _v(APPLICABLE)
    cfg, _rev = s.config("page.create", t)
    if cfg and isinstance(op.get("payload"), dict) and not str(op.get("endpoint") or "").endswith("/duplicate") \
            and _same(cfg, op["payload"]):
        return _v(DONE, "page %s already exists with this content" % pid)
    return _v(CONFLICT, "page %s already exists" % pid)


def _partial_element(kind, cfg, part):
    """The element a partial op names in `cfg`, or None when it is not there."""
    from . import builder_partial
    skind = "page" if kind == "page.save" else "record_layout"
    pk, eid = part.get("kind"), part.get("id")
    args = {"page.widget.save": "widget", "page.view.save": "view"}.get(pk, "section")
    try:
        return builder_partial.find(skind, cfg or {}, **{args: eid})[1]
    except builder_partial.PartialError:
        return None


def _whole_config(op, s):
    kind = op.get("kind")
    t = op.get("target") if isinstance(op.get("target"), dict) else {}
    what = _WHAT.get(kind, "config")
    if kind in ("record_layout.save", "record_form.save"):
        tid, bad = _table_of(op, s)
        if bad:
            return bad
    if kind == "page.save":
        pid = str(t.get("pageId") or t.get("page_id") or "").strip()
        if not pid:
            return _v(UNKNOWN, "the page is not named")
        if not s.page_exists(pid):
            return _v(CONFLICT, "page %s no longer exists" % pid)
    payload = op.get("payload")
    if not isinstance(payload, dict):
        return _v(UNKNOWN, "no content to compare")
    cur, rev = s.config(kind, t)
    base = t.get("baseRev")
    moved = base is not None and rev is not None and rev != base
    from .builder_partial import parts_of
    parts = [p for p in parts_of(t) if p.get("id")]
    if parts and kind in ("page.save", "record_layout.save"):
        # T2570: several elements in one write -- done only when every one is, and a
        # config that moved is a conflict as soon as one of them is not.
        verdicts = [_partial_verdict(kind, payload, cur, part, what, moved, base, rev) for part in parts]
        return next((v for v in verdicts if v["state"] != DONE), verdicts[0])
    if cur is not None and _same(cur, payload):
        return _v(DONE, "the %s already has this content" % what)
    if moved:
        return _v(CONFLICT, "the %s was changed after this proposal was made (revision %s, now %s)"
                  % (what, base, rev))
    return _v(APPLICABLE)


def _partial_verdict(kind, payload, cur, part, what, moved, base, rev):
    mine = _partial_element(kind, payload, part)
    now = _partial_element(kind, cur, part)
    if part.get("remove"):
        if now is None:
            return _v(DONE, "the element was already removed from the %s" % what)
    elif mine is not None and now is not None and _same(mine, now):
        return _v(DONE, "the %s already shows this content" % what)
    if moved:
        if now is None and not part.get("remove") and mine is None:
            return _v(CONFLICT, "the element this proposal changes is no longer in the %s "
                                "(revision %s, now %s)" % (what, base, rev))
        return _v(CONFLICT, "the %s was changed after this proposal was made and the element differs "
                            "(revision %s, now %s)" % (what, base, rev))
    return _v(APPLICABLE)


def _row_op(op, s):
    tid, bad = _table_of(op, s)
    return bad or _v(APPLICABLE)


_CHECKS = {
    "field.create": _field_create,
    "field.update": _field_update,
    "field.type_change": _field_type_change,
    "field.delete": _field_delete,
    "table.delete": _table_delete,
    "table.create": _table_create,
    "field_meta.save": _field_meta,
    "table_access.save": _table_access,
    "page.delete": _page_delete,
    "page.create": _page_create,
    "page.save": _whole_config,
    "sidebar.save": _whole_config,
    "record_layout.save": _whole_config,
    "record_form.save": _whole_config,
    "row.update": _row_op, "row.update_many": _row_op, "row.shift": _row_op, "row.move": _row_op,
    "row.create": _row_op, "row.duplicate": _row_op, "row.trash": _row_op,
    "comment.create": _row_op, "comment.resolve": _row_op,
}


def assess_op(op, s):
    if not isinstance(op, dict):
        return _v(UNKNOWN, "not an op")
    from .proposal_package import has_refs   # T2519
    if has_refs(op):
        # A step of a package that names what an earlier step makes: there is nothing
        # to compare it with before that step ran. The package is checked whole when
        # it takes the lock (router_ai_builder._package_preflight).
        return _v(APPLICABLE)
    check = _CHECKS.get(op.get("kind"))
    if not check:
        return _v(UNKNOWN, "%s cannot be checked before applying" % op.get("kind"))
    try:
        return check(op, s)
    except ReadError:
        return _v(UNKNOWN, "the current structure could not be read")
    except (TypeError, ValueError, KeyError, AttributeError):
        return _v(UNKNOWN, "this change could not be checked")


def assess(proposal, s):
    """{state, reasons: [str], ops: [{state, reason}]} -- module header."""
    ops = (proposal or {}).get("ops") or []
    per = [assess_op(op, s) for op in ops]
    states = [v["state"] for v in per]
    out = {"ops": per}
    if not per:
        out.update(state=UNKNOWN, reasons=["the proposal has no changes"])
    elif all(x == DONE for x in states):
        out.update(state=DONE, reasons=[DONE_REASON])
    elif CONFLICT in states:
        out.update(state=CONFLICT, reasons=[v["reason"] for v in per if v["state"] == CONFLICT])
    elif any(v["state"] == DONE and (op or {}).get("kind") in _REPEAT_FAILS for v, op in zip(per, ops)):
        out.update(state=CONFLICT, reasons=["part of it is already in place, so applying would stop half-way: "
                                            + "; ".join(v["reason"] for v, op in zip(per, ops)
                                                        if v["state"] == DONE)])
    elif UNKNOWN in states:
        out.update(state=UNKNOWN, reasons=[v["reason"] for v in per if v["state"] == UNKNOWN])
    else:
        out.update(state=APPLICABLE, reasons=[])
    return out


def public(verdict):
    """What a row carries to the client: no per-op detail beyond the reasons."""
    return {"state": verdict["state"], "reasons": verdict.get("reasons") or []}


def sweep(tenant_id, rows=None, structure=None, transition=None, on_closed=None):
    """Assess every `proposed` row of the tenant (or `rows`, as list_for returns
    them with `proposal`), close the DONE ones as superseded by `system`, and
    return ({id: public verdict} for the rows still waiting, [closed ids])."""
    s = structure or Structure(tenant_id)
    move = transition or ap.transition
    if rows is None:
        rows = ap.proposed_with_ops(tenant_id, SWEEP_LIMIT)
    verdicts, closed = {}, []
    for r in rows:
        v = assess(r.get("proposal") or {}, s)
        if v["state"] == DONE:
            try:
                move(tenant_id, r["id"], "superseded", by=SYSTEM, superseded_by=[], reason=DONE_REASON)
                closed.append(r["id"])
                continue
            except (ap.TransitionError, KeyError):
                continue   # it moved meanwhile (applied, rejected, closed by another sweep)
        verdicts[r["id"]] = public(v)
    if closed and on_closed:
        on_closed(closed)
    return verdicts, closed


def safe_sweep(tenant_id, rows=None, on_closed=None):
    """sweep() for a READ: a check that fails hides nothing and closes nothing."""
    from .observability.swallow import swallowed
    try:
        return sweep(tenant_id, rows=rows, on_closed=on_closed)
    except Exception:
        return swallowed("proposal_freshness.sweep", ({}, []), tenant=tenant_id)


def listing(tenant_id, status, source, token_id, limit, on_closed=None):
    """GET /api/ai-builder/proposals with the check (T2259):
      proposed   -> the waiting rows that are NOT in conflict, each with `freshness`
      attention  -> applying + failed, plus the waiting rows in conflict
      '' (all)   -> every row; waiting ones carry `freshness`
      otherwise  -> as stored (history is not checked)."""
    status = status or ""
    cap = max(1, min(int(limit or 50), 200))
    fresh = {}
    if status in ("", "proposed", ap.ATTENTION):
        fresh, _closed = safe_sweep(tenant_id, on_closed=on_closed)
    rows = ap.list_for(tenant_id, status=status or None, source=source, token_id=token_id,
                       limit=200 if status == "proposed" else cap)
    for r in rows:
        if r.get("status") == "proposed" and r.get("id") in fresh:
            r["freshness"] = fresh[r["id"]]
    if status == "proposed":
        return [r for r in rows if (r.get("freshness") or {}).get("state") != CONFLICT][:cap]
    if status == ap.ATTENTION:
        stuck = [dict(r, freshness=fresh[r["id"]])
                 for r in ap.list_for(tenant_id, status="proposed", source=source, token_id=token_id, limit=200)
                 if (fresh.get(r["id"]) or {}).get("state") == CONFLICT]
        rows = sorted(rows + stuck, key=lambda r: r.get("created_at") or "", reverse=True)
    return rows


def one(tenant_id, row, on_closed=None):
    """GET /api/ai-builder/proposals/{id} of a waiting row: the row with `freshness`,
    or -- when its changes are all in place -- the row as it reads after the close."""
    fresh, closed = safe_sweep(tenant_id, rows=[row], on_closed=on_closed)
    if closed:
        return ap.get(tenant_id, row["id"]) or row
    return dict(row, freshness=fresh[row["id"]]) if row.get("id") in fresh else row
