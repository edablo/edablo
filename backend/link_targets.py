# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/link_targets.py
"""T2673 -- one place that says which records a write may link.

A link shows the label of the record it points at, in every later read. So every
write that ADDS a link asks the same question the link picker answered when it built
its list, whichever route the write came through:
  * the record exists and is not in the trash;
  * the caller's row rule on the related table shows it (the picker's own marker, so a
    table the role has no page for still works as a target);
  * the field's own limits offer it: the limit view and the link filter, also the one of
    the link's other side (link_scope, link_reverse).

Only ids the write adds are asked about. What is linked already stays, so saving a
record with an old link that no longer matches is never refused.

check_added()  the link routes: one field, their own status codes.
LinkCheck      the row writes: answers in validate_write's shape, {title: {code, params}},
               and remembers what it learned, so 200 rows do not ask 200 times.
SERVER         for values the server itself wrote (a stored setting, a public form's own
               values, which its author answers for): nothing is asked.
"""
import json
from contextlib import closing

from fastapi import HTTPException

from . import sql_ident as _sid
from .pg import pg_connect
from .row_scope import row_scope_id_clause
from .schema_lookup import field_catalog, link_meta_many, option_labels
from .table_reach import unrestricted
from .widget_scope import picker_current


def _picker_scope(*args, **kw):
    from .link_scope import link_candidate_scope   # lazy: link_scope reads through router_baserow, which imports the row writes
    return link_candidate_scope(*args, **kw)


def _on_card(table_id, widget_id, record_table_id):
    """The widget id to read a record card's own picker filter by, or None."""
    if record_table_id is None or str(record_table_id) != str(table_id):
        return None
    return widget_id


def _card_too(scope, cur, current, tid, fid, card, **kw):
    """`scope` narrowed by the filter the record card's widget has for this field."""
    if not card:
        return scope
    related, lf, sql, params = scope
    _t, _l, c_sql, c_params = _picker_scope(cur, current, tid, fid, recordWidgetId=card, **kw)
    return related, lf, (sql or "") + (c_sql or ""), [*params, *c_params]


def _rows(cur, related_tid, ids, clause="", params=()):
    """The ids of the related table that are alive and pass `clause`."""
    cur.execute(f'SELECT id FROM {_sid.tbl(related_tid)} WHERE id = ANY(%s) AND NOT trashed' + clause,
                [list(ids), *params])
    return {r[0] for r in cur.fetchall()}


def check_added(current, tid, row_id, fid, new_ids, pageId, widgetId, recordTableId=None):
    """T2414 p.2: the link routes. 422, one answer, for a record that is not there and
    for one the caller's row rule hides; 422 for one the picker of this column or of
    this record card would not offer. `new_ids`: only the ids this write adds."""
    new_ids = [int(i) for i in dict.fromkeys(new_ids)]
    if not new_ids:
        return
    with closing(pg_connect()) as conn:
        cur = conn.cursor()
        related_tid, _lf, scope_sql, scope_params = _picker_scope(
            cur, current, tid, fid, pageId=pageId, widgetId=widgetId, rowId=row_id, only=new_ids)
        related_tid, _lf, scope_sql, scope_params = _card_too(
            (related_tid, _lf, scope_sql, scope_params), cur, current, tid, fid, _on_card(tid, widgetId, recordTableId),
            pageId=pageId, widgetId=widgetId, rowId=row_id, only=new_ids)
        if len(_rows(cur, related_tid, new_ids)) != len(new_ids):
            raise HTTPException(status_code=422, detail="Linked record not found")
        if len(_rows(cur, related_tid, new_ids, *row_scope_id_clause(cur, related_tid, picker_current(current)))) != len(new_ids):
            raise HTTPException(status_code=422, detail="Linked record not found")
        if scope_sql and len(_rows(cur, related_tid, new_ids, scope_sql, scope_params)) != len(new_ids):
            raise HTTPException(status_code=422, detail="This record cannot be linked here")


class _Server:
    def errors(self, payload, row_id=None, only=None):
        return {}


SERVER = _Server()


class LinkCheck:
    """The link targets of one request's row writes, for one table and one caller.

    `own`: titles whose value the server set in this request (a locked form field, the
    parent record, the signed-in person); they are not asked about.
    `form`: what for_form() read -- the picker of a form has its own filter.

    An owner, and a designer as themselves, are bound by row rules only where a row
    rule names them. The limits of a picker's list do not bind them here: they set
    those lists up, and their imports and corrections must reach older records too."""

    def __init__(self, current, table_id, page_id=None, widget_id=None, own=(), form=None, record_table_id=None):
        self.current, self.tid = current, int(table_id)
        self.page_id, self.widget_id = page_id, widget_id
        self.own, self.form = set(own or ()), form or {}
        self.card = _on_card(table_id, widget_id, record_table_id)
        self.free = unrestricted(current)
        self._catalog = None
        self._links = {}      # title -> (field id, related table, relation, twin field)
        self._rule = {}       # related table -> (sql, params)
        # Both by (field id, is it a new record): a new record is not asked about the filter of
        # the other side of the link, a stored one is (T2741: one import writes both).
        self._pick = {}       # -> (sql, params), when the record does not matter
        self._good = {}       # -> ids that passed, when the record does not matter

    @classmethod
    def for_form(cls, current, table_id, form_id, widgets, draft, own):
        """A submitted record form. `own`: titles filled with the parent record or the
        signed-in person; a LOCKED field is the form's own value too, except one set to
        the current user, which an account that is no person fills in by hand."""
        by_field, locked = {}, set()
        for wid, w in (widgets or {}).items():
            cfg = (w.get("config") or {}) if isinstance(w, dict) and w.get("type") == "field" else {}
            num = str(cfg.get("fieldId") or "").replace("field_", "")
            if not num.isdigit():
                continue
            by_field[int(num)] = wid
            if cfg.get("locked") and not (cfg.get("defaultMode") == "dynamic" and cfg.get("dynamicSource") == "currentUser"):
                locked.add(int(num))
        return cls(current, table_id, own=own, form={"formId": form_id, "draft": 1 if draft else 0,
                                                     "widgets": by_field, "locked": locked})

    # -- what the table looks like ------------------------------------------------
    def _load(self, cur):
        if self._catalog is None:
            self._catalog = {name: (fid, model) for fid, name, model in field_catalog(cur, self.tid)}
            by_fid = {fid: name for name, (fid, model) in self._catalog.items() if model == "linkrowfield"}
            meta = link_meta_many(cur, list(by_fid)) if by_fid else {}
            locked = self.form.get("locked") or ()
            self._links = {by_fid[fid]: (fid, *m[:3]) for fid, m in meta.items() if fid not in locked}

    def _asked(self, payload, only=None):
        """[(title, ids)] worth a question: a list of ids that this check covers."""
        from .validate import _ids_from
        out = []
        for title, value in (payload or {}).items():
            if title in self.own or (only is not None and title not in only) or not isinstance(value, list) or not value:
                continue
            if self._catalog is not None and title not in self._links:
                continue
            ids = list(dict.fromkeys(_ids_from(value)))
            if ids:
                out.append((title, ids))
        return out

    def _stored(self, cur, link, row_id):
        fid, related, relation, twin = link
        src, dst = _sid.link_relation_cols(self.tid, related, fid, twin)
        cur.execute(f'SELECT "{dst}" FROM "{_sid.rel(relation)}" WHERE "{src}" = %s', (int(row_id),))
        return {r[0] for r in cur.fetchall()}

    # -- the two rules ------------------------------------------------------------
    def _row_rule(self, cur, related):
        if related not in self._rule:
            self._rule[related] = row_scope_id_clause(cur, related, picker_current(self.current))
        return self._rule[related]

    def _picker(self, cur, fid, row_id, payload, ids):
        """(sql, params, True when the answer holds for every record)"""
        if self.free:
            return "", [], True
        key = (fid, row_id is None)
        if key in self._pick:
            return (*self._pick[key], True)
        told = {}
        kw = dict(pageId=self.page_id, widgetId=self.widget_id, rowId=row_id,
                  ctx=self._values(cur, payload), scope_out=told, writing=True, only=ids)
        scope = _picker_scope(
            cur, self.current, self.tid, fid, formId=self.form.get("formId"), draft=self.form.get("draft") or 0,
            recordWidgetId=(self.form.get("widgets") or {}).get(fid), **kw)
        row_scoped = told.get("row_scoped")
        _t, _l, sql, params = _card_too(scope, cur, self.current, self.tid, fid, self.card, **kw)
        told["row_scoped"] = row_scoped or told.get("row_scoped")
        if told.get("row_scoped"):
            return sql, params, False
        self._pick[key] = (sql, params)
        return sql, params, True

    def _values(self, cur, payload):
        """The record as this write leaves it, in the shapes a dynamic filter value has
        (_source_row_values): a link as a JSON list of {id}, a select as its label."""
        from .validate import _ids_from
        out = {}
        for title, value in payload.items():
            fid, model = self._catalog.get(title, (None, None))
            if fid is None:
                continue
            if model == "linkrowfield":
                value = json.dumps([{"id": i} for i in _ids_from(value)])
            elif model == "singleselectfield" and _ids_from(value):
                value = option_labels(cur, _ids_from(value)).get(_ids_from(value)[0], value)
            out[f"field_{fid}"] = value
        return out

    # -- answers ------------------------------------------------------------------
    def errors(self, payload, row_id=None, only=None):
        """{title: {code, params}} for links this caller may not add; {} when all may
        stand. Runs after validate_write, which leaves a link as a list of ids. `only`:
        judge these titles (a create: what was sent, not the table's own defaults)."""
        if not self._asked(payload, only):
            return {}
        out = {}
        with closing(pg_connect()) as conn:
            cur = conn.cursor()
            self._load(cur)
            for title, ids in self._asked(payload, only):
                fid, related = self._links[title][:2]
                fresh = [i for i in ids if i not in self._good.get((fid, row_id is None), ())]
                if fresh and row_id is not None:
                    stored = self._stored(cur, self._links[title], row_id)
                    fresh = [i for i in fresh if i not in stored]
                if not fresh:
                    continue
                rule, rule_params = self._row_rule(cur, related)
                pick, pick_params, same = self._picker(cur, fid, row_id, payload, fresh)
                good = _rows(cur, related, fresh, rule + pick, [*rule_params, *pick_params])
                if same:
                    self._good.setdefault((fid, row_id is None), set()).update(good)
                bad = [i for i in fresh if i not in good]
                if bad:   # one answer for "not there" and "not for you"
                    out[title] = {"code": "linked_not_found", "params": {"ids": ", ".join(map(str, bad))}}
        return out

    def keep_visible(self, payload):
        """T2512's rule for a copy, for links: what the caller may not see stays out.
        Returns `payload`, changed in place."""
        if not self._asked(payload):
            return payload
        with closing(pg_connect()) as conn:
            cur = conn.cursor()
            self._load(cur)
            for title, ids in self._asked(payload):
                related = self._links[title][1]
                rule, params = self._row_rule(cur, related)
                if rule:
                    seen = _rows(cur, related, ids, rule, params)
                    payload[title] = [i for i in ids if i in seen]
        return payload
