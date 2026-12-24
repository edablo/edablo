# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/proposal_finish.py -- T2574: closing a proposal whose apply finished but was
# never reported.
#
# The client runs the steps and only then says `applied` (invariant T1754). A tab closed
# between the last step and that report left the row `applying` for ever: it read "Being
# applied", had no Undo, and for ten minutes it blocked every other structure change in
# the workspace.
#
# So the server compares the recorded steps with the data and, when EVERY step is there,
# closes the row as `applied` with the inverses the client would have sent. They go through
# proposal_inverse.check_against like any report, which puts in its own `before` values.
# Like proposal_freshness this executes no op, and it is as careful: a step that cannot be
# confirmed, or a read that fails, leaves the row as it is, for a person to release.
#
# How a step is confirmed:
#   row.*                     by the audit log: the write of THIS proposal is there and
#                             nothing of this proposal wrote the record again (a rollback)
#   comment.*                 by the comment itself: written by the person who applied it,
#                             or in the state the step gives it
#   structure and configs     by the data: the object exists with the content of the step,
#                             and a created one has an id above the id floor of the lock
#   field.type_change         never: its Undo needs the values the change left, and those
#                             are only known at the moment it ends (ai_undo_cells)
#   template / automation     never: they have no stored Undo
import json
import re

from . import ai_proposals as ap
from . import proposal_freshness as pf
from .pg import PgError
from .proposal_inverse import INVERSE_OF, _RESOURCE, _fid, _int, _page, _tid

# Younger than this the tab is most likely about to report by itself.
SETTLE_AFTER_S = 60
SETTLE_LIMIT = 20
_SEED_S = 5     # rows and fields a table is born with carry its own creation time


EDITED = {"edited since it was created": True}
_META_KEY = re.compile(r"^(id|order|_.*|created.*|updated.*|last_modified.*)$", re.I)   # as in proposalProbe.js


def written(v):
    """A value as the record route reads it -> as Undo compares it: writeShape(v, v) of
    proposalProbe.js -- an option by its id, links and people as [{id}], files by name."""
    if isinstance(v, list):
        if any(_is_file(x) for x in v):
            return [{"name": x["name"], "visible_name": x.get("visible_name") or x["name"]} for x in v if _is_file(x)]
        return [({"id": x["id"]} if "id" in x else {}) if isinstance(x, dict) else x for x in v]
    return v["id"] if isinstance(v, dict) and "id" in v else v


def _is_file(x):
    return isinstance(x, dict) and bool(x.get("name")) and ("visible_name" in x or "mime_type" in x)


class Live(pf.Structure):
    """The live answers of proposal_freshness, plus the few this module needs.
    `current` = the person whose request this is; records are read as them."""

    def __init__(self, tenant_id, current=None):
        super().__init__(tenant_id)
        self.current = current

    def new_table(self, name, floor):
        """(id, seeded rows, was it changed by others since) of the one table called
        `name` with an id above `floor`, or None."""
        from .tenant_context import tenant_app_ids
        apps = [int(a) for a in tenant_app_ids(self.tenant_id) or ()]
        rows = self._q("SELECT id, created_on FROM database_table WHERE database_id = ANY(%s) AND NOT trashed "
                       "AND id > %s AND name = %s", (apps, int(floor), name))
        if len(rows) != 1:
            return None
        tid, born = int(rows[0][0]), rows[0][1]
        seeded = self._q('SELECT COUNT(*) FROM "database_table_%d" WHERE NOT trashed '
                         "AND created_on <= %%s + make_interval(secs => %%s)" % tid, (born, _SEED_S))
        later = self._q("SELECT id FROM database_field WHERE table_id=%s AND NOT trashed "
                        "AND created_on > %s + make_interval(secs => %s)", (tid, born, _SEED_S))
        return tid, int(seeded[0][0]), {int(r[0]) for r in later}

    def related_field(self, fid):
        rows = self._q("SELECT link_row_related_field_id FROM database_linkrowfield WHERE field_ptr_id=%s", (int(fid),))
        return int(rows[0][0]) if rows and rows[0][0] is not None else None

    def field_def(self, fid):
        from .baserow_admin import _br_j
        try:
            return _br_j("/api/database/fields/%d/" % int(fid)) or {}
        except Exception as e:
            raise pf.ReadError(str(e))

    def row_writes(self, pid, since):
        """[(action, table id, row id)] this proposal wrote since it took the lock."""
        rows = self._q("SELECT action, table_id, row_id FROM panel.audit_log WHERE tenant_id=%s AND ts >= %s "
                       "AND source='ai' AND changes->'__origin__'->>'proposalId' = %s ORDER BY id",
                       (self.tenant_id, since, pid))
        return [(r[0], _int(r[1]), _int(r[2])) for r in rows]

    def stands(self, tid, rid):
        """T2580: {prev, next} of a record in the table's own order, as the person who asks sees it, or None."""
        if self.current is None:
            return None
        from fastapi import HTTPException
        from . import ai_row_move
        try:
            ids = ai_row_move._ordered(self.current, tid)
        except HTTPException as e:
            raise pf.ReadError(str(e.detail))
        except PgError as e:
            raise pf.ReadError(str(e))
        return ai_row_move._stands(ids, rid) if rid in ids else None

    def comments_made(self, tid, rid, body, floor, by):
        """T2578: the comments `by` wrote on the record with this body since the lock."""
        rows = self._q("SELECT id FROM panel.comments WHERE tenant_id=%s AND table_id=%s AND row_id=%s AND body=%s "
                       "AND id > %s AND author=%s", (self.tenant_id, int(tid), int(rid), body, int(floor), str(by or "").strip().lower()))
        return [int(r[0]) for r in rows]

    def comment_state(self, cid):
        rows = self._q("SELECT resolved FROM panel.comments WHERE tenant_id=%s AND id=%s", (self.tenant_id, int(cid)))
        return bool(rows[0][0]) if rows else None

    def new_record(self, target, rid, pid, since, by=None, payload=None):
        """What the Undo of a created record is compared with: the record as it reads now,
        in the shape of createdRowSnapshot (frontend/src/state/proposalProbe.js). When
        somebody wrote to it since, or it cannot be read as this person, EDITED: a value no
        record holds, so the Undo keeps the record and says so. A change made past the
        panel leaves no line in the audit log and counts as part of the new record.
        `by` applied it and is served these values: when another person's request closes the
        proposal, only the fields of the payload are kept, for that person may see more."""
        if self._q("SELECT 1 FROM panel.audit_log WHERE table_id=%s AND row_id=%s AND ts >= %s AND tenant_id=%s "
                   "AND changes->'__origin__'->>'proposalId' IS DISTINCT FROM %s LIMIT 1",
                   (_tid(target), rid, since, self.tenant_id, pid)):
            return dict(EDITED)
        if self.current is None:
            return dict(EDITED)
        from fastapi import HTTPException
        from .ai_data_tools import _json
        from .router_baserow import get_table_record
        try:
            row = _json(get_table_record(table_id=str(_tid(target)), row_id=rid, exact=1, pageId=target.get("pageId"),
                                         widgetId=target.get("widgetId"), current=self.current))
        except HTTPException as e:
            if e.status_code in (403, 404):
                return dict(EDITED)   # deny-ok: the Undo keeps the record
            raise pf.ReadError(str(e.detail))
        if by is None or (self.current.get("session") or {}).get("login") != by:
            names = {"field_%d" % fid: f["name"] for fid, f in self.fields(_tid(target)).items()}
            own = {names.get(str(k), str(k)) for k in payload or {}}
            row = {k: v for k, v in row.items() if k in own}
        return {k: written(v) for k, v in row.items() if not _META_KEY.match(k)} or dict(EDITED)


def _doc_key(op):
    """The page / card / form / menu a step writes whole, or None."""
    k, t = op.get("kind"), op.get("target") or {}
    if k in ("page.create", "page.save"):
        return ("page", _page(t))
    if k in ("sidebar.save", "page.delete"):
        return ("menu",)
    return (k, _tid(t)) if k in _RESOURCE else None


def _holds(have, want):
    if isinstance(want, list) and want and all(isinstance(x, dict) for x in want):   # select options
        have = have if isinstance(have, list) else []
        return len(have) == len(want) and all(
            isinstance(h, dict) and all(h.get(k) == v for k, v in w.items()) for h, w in zip(have, want))
    return have == want


class _Rebuild:
    def __init__(self, proposal, floor, s, writes, pid=None, since=None, by=None):
        self.ops = (proposal or {}).get("ops") or []
        self.floor = floor if isinstance(floor, dict) else {}
        self.s, self.writes = s, writes
        self.pid, self.since, self.by = pid, since, by
        self.new_fields, self.later = set(), set()

    def inverses(self):
        """One inverse per step in execution order, or None: not every step is confirmed."""
        from .proposal_package import has_refs
        if not self.ops or any(not isinstance(op, dict) or has_refs(op) for op in self.ops):
            return None
        last = {_doc_key(op): i for i, op in enumerate(self.ops) if _doc_key(op)}
        out = []
        for i, op in enumerate(self.ops):
            make = _STEPS.get(op.get("kind"))
            # An earlier write of a document a later step wrote whole: the later one, made
            # on top of it, is what the data can show.
            shown = i if _doc_key(op) is None else last[_doc_key(op)]
            inv = make(self, op, self.ops[shown] if shown != i else op) if make else None
            if inv is None:
                return None
            out.append(inv)
        # A field somebody added to the new table meanwhile must not count as its seed.
        return out if self.later <= self.new_fields else None

    def done(self, op):
        return pf.assess_op(op, self.s)["state"] == pf.DONE

    # -- one method per group of kinds; None = not confirmed ----------------------------

    def row_update(self, op, _shown):
        t = op["target"]
        me = (_tid(t), _int(t.get("rowId", t.get("row_id"))))
        mine = sum(1 for o in self.ops if o["kind"] == "row.update" and
                   (_tid(o["target"]), _int(o["target"].get("rowId", o["target"].get("row_id")))) == me)
        if sum(1 for a, tid, rid in self.writes if a == "update" and (tid, rid) == me) != mine:
            return None
        return {"kind": "row.patch", "tableId": me[0], "rowId": me[1], "restore": {}, "applied": op.get("payload"),
                "pageId": t.get("pageId"), "widgetId": t.get("widgetId")}

    def row_update_many(self, op, _shown):   # T2579: one write of this proposal on every record, no more
        t = op["target"]
        if sorted((tid, rid) for a, tid, rid in self.writes if a == "update") != \
                sorted((_tid(t), _int(r["id"])) for r in t["rows"]):
            return None
        return {"kind": "row.patch_many", "tableId": _tid(t), "pageId": t.get("pageId"), "widgetId": t.get("widgetId")}

    def row_create(self, op, _shown):
        t = op["target"]
        tid = _tid(t)
        made = [rid for a, table, rid in self.writes if a == "create" and table == tid]
        gone = any(a == "delete" and table == tid for a, table, _rid in self.writes)
        mine = [o for o in self.ops if o["kind"] in ("row.create", "row.duplicate") and _tid(o["target"]) == tid]
        if gone or len(made) != len(mine):
            return None
        # `applied` = the record as it reads, like the client's own report: the payload has
        # other shapes (an option by its text), and Undo would take that for an edit.
        rid = made[[o is op for o in mine].index(True)]
        return {"kind": "row.delete", "tableId": tid, "rowId": rid,
                "applied": self.s.new_record(t, rid, self.pid, self.since, self.by, op.get("payload")),
                "pageId": t.get("pageId"), "widgetId": t.get("widgetId")}

    def row_trash(self, op, _shown):   # T2577
        me = (_tid(op["target"]), _int(op["target"].get("rowId")))
        if [a for a, tid, rid in self.writes if (tid, rid) == me] != ["delete"]:   # a rollback adds "restore"
            return None
        return {"kind": "row.restore", "tableId": me[0], "rowId": me[1]}

    def row_move(self, op, _shown):
        """T2580: the order leaves no line in the audit log. The lock refuses a record that stands
        at its place already, so between the two it was sent between = the step ran."""
        t = op["target"]
        if self.s.stands(_tid(t), _int(t.get("rowId"))) != t["to"]:
            return None
        return {"kind": "row.move_back", "tableId": _tid(t), "rowId": _int(t["rowId"]), "pageId": t.get("pageId"), "widgetId": t.get("widgetId")}

    def comment_create(self, op, _shown):   # T2578
        t = op["target"]
        if self.floor.get("comment") is None:
            return None
        made = self.s.comments_made(t["tableId"], t["rowId"], op["payload"]["body"], self.floor["comment"], self.by)
        return {"kind": "comment.delete", "tableId": t["tableId"], "rowId": t["rowId"], "commentId": made[0]} \
            if len(made) == 1 else None

    def comment_resolve(self, op, _shown):
        t = op["target"]
        if self.s.comment_state(t["commentId"]) is not op["payload"]["resolved"]:
            return None
        return {"kind": "comment.set_resolved", "tableId": t["tableId"], "rowId": t["rowId"], "commentId": t["commentId"]}

    def table_create(self, op, _shown):
        p = op.get("payload") or {}
        if self.floor.get("table") is None:
            return None
        hit = self.s.new_table(str(p.get("name") or "").strip(), self.floor["table"])
        if not hit:
            return None
        tid, seeded, later = hit
        self.later |= later
        return {"kind": "table.delete_if_seed", "tableId": tid, "seeded": seeded, "name": p.get("name"), "fields": []}

    def field_create(self, op, _shown):
        tid, p = _tid(op["target"]), op.get("payload") or {}
        if self.floor.get("field") is None or not self.done(op):
            return None
        name = str(p.get("name") or "").strip()
        fid = next((f for f, d in self.s.fields(tid).items() if str(d["name"] or "").strip() == name), None)
        if fid is None or fid <= int(self.floor["field"]):
            return None
        inv = {"kind": "field.delete_if_empty", "tableId": tid, "fieldId": fid, "name": name, "type": p.get("type")}
        self.new_fields.add(fid)
        rel = self.s.related_field(fid)
        if rel is not None:
            inv["relatedFieldId"] = rel
            self.new_fields.add(rel)
        return inv

    def field_update(self, op, _shown):
        tid, fid, p = _tid(op["target"]), _fid(op["target"].get("fieldId", op["target"].get("field_id"))), op.get("payload")
        if not isinstance(p, dict) or not p or fid not in self.s.fields(tid):
            return None
        now = self.s.field_def(fid)
        if not all(_holds(now.get(k), v) for k, v in p.items()):
            return None
        return {"kind": "field.patch", "tableId": tid, "fieldId": fid, "restore": {}}

    def field_setting(self, op, _shown):
        if not self.done(op):
            return None
        inv = {"kind": INVERSE_OF[op["kind"]], "tableId": _tid(op["target"]), "restore": {}, "applied": op.get("payload")}
        if op["kind"] == "field_meta.save":
            inv["fieldId"] = _fid(op["target"].get("fieldId", op["target"].get("field_id")))
        return inv

    def document(self, op, shown):
        if not self.done(shown):
            return None
        kind, t = op["kind"], op.get("target") or {}
        _cfg, rev = self.s.config("sidebar.save" if kind == "page.delete" else kind, t)
        inv = {"kind": INVERSE_OF[kind], "rev": rev}
        if kind in ("page.create", "page.save", "page.delete"):
            inv["pageId"] = _page(t)
        elif kind in _RESOURCE:
            inv.update(resource=_RESOURCE[kind], tableId=_tid(t))
        return inv

    def trashed(self, op, _shown):
        if not self.done(op):
            return None
        inv = {"kind": INVERSE_OF[op["kind"]], "tableId": _tid(op["target"])}
        if op["kind"] == "field.delete":
            inv["fieldId"] = _fid(op["target"].get("fieldId", op["target"].get("field_id")))
        return inv


_STEPS = {
    "row.update": _Rebuild.row_update, "row.create": _Rebuild.row_create,
    "row.update_many": _Rebuild.row_update_many, "row.shift": _Rebuild.row_update_many,
    "row.duplicate": _Rebuild.row_create, "row.trash": _Rebuild.row_trash,
    "row.move": _Rebuild.row_move,
    "comment.create": _Rebuild.comment_create, "comment.resolve": _Rebuild.comment_resolve,
    "table.create": _Rebuild.table_create, "field.create": _Rebuild.field_create,
    "field.update": _Rebuild.field_update,
    "field_meta.save": _Rebuild.field_setting, "table_access.save": _Rebuild.field_setting,
    "page.create": _Rebuild.document, "page.save": _Rebuild.document, "page.delete": _Rebuild.document,
    "sidebar.save": _Rebuild.document, "record_layout.save": _Rebuild.document, "record_form.save": _Rebuild.document,
    "field.delete": _Rebuild.trashed, "table.delete": _Rebuild.trashed,
}


def inverses_if_finished(proposal, floor, structure, writes, pid=None, since=None, by=None):
    """The inverses of a proposal whose every step is in the data, or None."""
    try:
        return _Rebuild(proposal, floor, structure, writes, pid, since, by).inverses()
    except (pf.ReadError, KeyError, TypeError, ValueError, AttributeError):
        return None   # deny-ok: not confirmed = not closed; the row stays for a person


def _applying(tenant_id, pid=None):
    """[(id, status_by, status_at, proposal, id_floor)] old enough to look at."""
    conn = ap._conn()
    try:
        with conn.cursor() as cur:
            ap._ensure(cur)
            cur.execute(f"SELECT id, status_by, status_at, proposal, id_floor FROM {ap.TABLE} WHERE tenant_id=%s "
                        "AND status='applying' AND status_at < now() - make_interval(secs => %s)"
                        + (" AND id=%s" if pid else "") + " ORDER BY status_at LIMIT %s",
                        (tenant_id, SETTLE_AFTER_S) + ((pid,) if pid else ()) + (SETTLE_LIMIT,))
            return cur.fetchall()
    finally:
        conn.close()


def settle(tenant_id, pid=None, current=None):
    """Close as `applied` every finished-but-unreported proposal of the tenant (or only
    `pid`). Returns the closed rows. `status_by` stays the person who applied it. Never
    raises: this runs inside reads."""
    from .observability.swallow import swallowed
    closed = []
    try:
        for rid, by, at, proposal, floor in _applying(tenant_id, pid):
            floor = json.loads(floor) if isinstance(floor, str) else floor
            s = Live(tenant_id, current)
            try:
                writes = s.row_writes(rid, at)
            except pf.ReadError:   # T2584: this one waits, the others are still closed
                swallowed("proposal_finish.row_writes", None, tenant=tenant_id)
                continue
            inv = inverses_if_finished(proposal, floor, s, writes, rid, at, by)
            if inv is None:
                continue
            try:
                closed.append(ap.transition(tenant_id, rid, "applied", by=by, inverse_ops=inv))
            except (ap.TransitionError, KeyError, ValueError):
                continue   # reported or released meanwhile, or an inverse the check refuses
        return closed
    except Exception:
        return swallowed("proposal_finish.settle", closed, tenant=tenant_id)
