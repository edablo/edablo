# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/row_batch.py -- T2728: many ordinary row edits in one write to Baserow.
#
# Row by row, 13 rows of a big table took 44 s; in one call 6 s (Baserow recalculates
# once per call). This is for callers that used to loop over update_row_core.
#
# Every row is judged as by update_row_core: field rights, values, stage moves, links. Each
# has its own history entry, its own notification of people and its own answer:
#   ok       stored
#   refused  not stored; `code` and `detail` are what the single edit would have answered
#   unknown  no answer came and the record does not show the change; never sent again
#   skipped  never sent, because the run ended before it
#
# Two rows can depend on each other only through a "unique" field (one gives a value up, the
# other takes it). When they may, the rows are written one by one, in their order.
# Baserow stores a batch whole or not at all: a REFUSED one is sent again row by row, so
# that one bad row is named and does not sink the others.
#
# A table with a switched-on automation is written row by row too: Baserow starts it once per
# write, and it would handle only the first row of a batch (automation_watch.py).
#
# The caller owns the tenant, table, widget and ROW gates, as for update_row_core.
import json
import time
from contextlib import nullcontext
from decimal import Decimal, InvalidOperation
from types import SimpleNamespace

from fastapi import HTTPException

from . import automation_watch
from .baserow_client import write_refused
from .observability.swallow import swallow, swallowed

MAX = 200                         # rows of one request (rows/patch-each)
BATCH = 50                        # rows of one write to Baserow. It sends one webhook event per write, old and new rows
                                  # in full: about 110 KB per row of a big table, and n8n refuses an event over 16 MiB
GRACE_S = 60                      # with a budget: the longest a write may still take once the budget is spent
_NAME_THE_ROW = (404, 409, 413, 422)   # refusals that can be about one row of the batch


def write_rows(tid, items, current, pageId=None, widgetId=None, *, whole=False, links=None, press=None,
               slot=True, budget=None, refused=None):
    """`items` = [(row id, {title: value})]. Returns (answers in the same order, stopped).
    `whole`: nothing is written when a row is refused beforehand, and the run ends at the
    first row that is not stored. `slot=False`: the caller holds the heavy write slot.
    `budget`: seconds after which no further row is sent (stopped == "time").
    `refused`: {row id: HTTPException} of rows the caller has turned down already."""
    from . import router_baserow_write as W
    from .link_targets import LinkCheck
    run = _Run(W, tid, current, pageId, widgetId, whole, links or LinkCheck(current, tid, pageId, widgetId), press, slot,
               time.monotonic() + budget if budget else None, refused or {})
    todo = [_Item(int(rid), dict(values or {})) for rid, values in items]
    if whole:
        for it in todo:
            run.judge(it, dict(it.asked))
        if any(it.status for it in todo):
            if run.unique({k for it in todo for k in it.asked}):
                for it in todo:
                    it.status = it.code = it.detail = None   # an earlier row may make room: judged again one by one
            else:
                run.stopped = "refused"
    for part in _parts(todo):
        run.write(part)
    return [it.answer() for it in todo], run.stopped


class _Item:
    def __init__(self, rid, values):
        self.rid, self.asked, self.status, self.code, self.detail = rid, values, None, None, None
        self.values = dict(values)      # the check of a row rewrites these into what Baserow takes

    def end(self, status, exc=None):
        self.status = status
        if exc is not None:
            http = isinstance(exc, HTTPException)
            self.code = exc.status_code if http else 502
            self.detail = exc.detail if http else "The server could not write this"

    def answer(self):
        out = {"id": self.rid, "status": self.status}
        if self.code:
            out.update(code=self.code, detail=self.detail)
        return out


def _parts(todo):
    """Pieces of at most BATCH rows in which no row stands twice: the second change of a row
    is judged after the first one is stored."""
    part, seen = [], set()
    for it in todo:
        if len(part) == BATCH or it.rid in seen:
            yield part
            part, seen = [], set()
        part.append(it)
        seen.add(it.rid)
    if part:
        yield part


def _same_value_twice(part, unique):
    """May two of these rows be about to write one value? Compared loosely: a false yes
    only costs time."""
    def form(v):
        try:
            return str(Decimal(str(v)).normalize())
        except InvalidOperation:
            return " ".join(str(v).split()).casefold()
    for k in unique:
        vals = [form(it.values[k]) for it in part if it.values.get(k) not in (None, "")]
        if len(set(vals)) != len(vals):
            return True
    return False


class _Run:
    def __init__(self, W, tid, current, pageId, widgetId, whole, links, press, slot, deadline, refused):
        self.W, self.tid, self.current, self.page, self.widget = W, tid, current, pageId, widgetId
        self.whole, self.links, self.press, self.slot = whole, links, press, slot
        self.deadline, self.refused = deadline, refused
        self.stopped, self.written = None, False
        self.watched = None    # does an automation start from this table? asked once, before the first batch
        self.cols = W._field_title_to_col(tid)
        self.field_gate = {}   # titles -> None or the refusal: the right depends on the fields, not on the row

    # ── the judgement of one row, as in update_row_core ──
    def judge(self, it, values):
        W = self.W
        try:
            if it.rid in self.refused:
                raise self.refused[it.rid]
            W._refuse_unknown_keys(self.tid, values.keys(), self.cols)
            self._fields(it.rid, values)
            err = W.validate_write(self.tid, values, self.current["tenant_id"], it.rid,
                                   roles=W._write_roles(self.current, self.press), current=self.current) \
                or self.links.errors(values, it.rid)
            if err:
                raise HTTPException(status_code=422, detail=err)
        except HTTPException as e:
            it.end("refused", e)
        except Exception as e:   # noqa: BLE001 -- nothing of this row was sent
            swallow("row_batch.judge", table_id=self.tid, row_id=it.rid)
            it.end("refused", e)

    def _fields(self, rid, values):
        if self.press:
            return self.press.require(self.tid, rid, values)
        key = frozenset(values)
        if key not in self.field_gate:
            try:
                self.W._reject_hidden_write(self.current, self.page, self.widget, self.tid, list(values))
                self.field_gate[key] = None
            except HTTPException as e:
                self.field_gate[key] = e
        if self.field_gate[key]:
            raise self.field_gate[key]

    # ── one piece ──
    def write(self, part):
        if self._out_of_time():
            self.stopped = "time"
        if self.stopped:
            return self._skip(part)
        titles = {k for it in part for k in it.asked}
        if len(part) == 1 or titles & self.W._ROW_META_KEYS & set(self.cols):
            return self._one_by_one(part)   # (a field really called "id": a batch could not tell it from the row id)
        if self.watched is None:
            self.watched = automation_watch.starts_from_rows(self.tid)
        if self.watched:
            return self._one_by_one(part)
        for it in part:
            self.judge(it, it.values)
        unique = self.unique(titles)
        if unique and (any(it.status for it in part) or _same_value_twice(part, unique)):
            for it in part:
                it.status = it.code = it.detail = None
            return self._one_by_one(part)
        if self.whole and any(it.status for it in part):
            self.stopped = "refused"
            return self._skip(part)
        send = []
        for it in part:
            if it.status:
                continue
            it.values = {k: v for k, v in it.values.items() if k in self.cols}   # "id" and "order" are no fields
            if it.values:
                send.append(it)
            else:
                it.end("ok")
        if send:
            self._batch(send)

    def _out_of_time(self):
        return self.deadline is not None and time.monotonic() > self.deadline

    def _timeout(self):
        most = self.W._BR_WRITE_TIMEOUT
        return most if self.deadline is None else min(most, self.deadline + GRACE_S - time.monotonic())

    @staticmethod
    def _skip(part):
        for it in part:
            if not it.status:
                it.end("skipped")

    def unique(self, titles):
        """Those of `titles` whose value may stand in one record only."""
        from .button_write import unique_titles
        return unique_titles(self.tid, titles, self.current)

    def _one_by_one(self, part):
        for it in part:
            if it.status:
                continue
            if self.stopped or self._out_of_time():
                self.stopped = self.stopped or "time"
                it.end("skipped")
                continue
            try:
                if it.rid in self.refused:
                    raise self.refused[it.rid]
                self.W.update_row_core(self.tid, it.rid, dict(it.asked), self.current, self.page, self.widget,
                                       links=self.links, press=self.press)
                it.end("ok")
                self.written = True
            except Exception as e:   # noqa: BLE001 -- told to the caller, per row
                self._failed([it], e, write_refused(e))

    def _failed(self, part, e, refused):
        if not isinstance(e, HTTPException):
            swallow("row_batch.write", table_id=self.tid, rows=len(part))
        for it in part:
            it.end("refused" if refused else "unknown", e)
        if not refused or self.whole:
            self.stopped = "refused" if refused else "unknown"

    def _batch(self, part):
        W, tid, sent = self.W, self.tid, False
        norm = [(it.rid, it.values) for it in part]
        try:
            shown = self._shown([it.rid for it in part])
            held = W._exact.with_junctions(tid, norm, W._pg_rows_raw(tid, [r for r, _v in norm]) or {}, self.cols, self.current)
            with (W.heavy_write_slot(self.current["tenant_id"], "row-batch") if self.slot else nullcontext()):
                if self._out_of_time():     # the wait for the slot took it
                    self.stopped = "time"
                    return self._skip(part)
                sent = True
                res = W._br_as_user(self.current, f"/api/database/rows/table/{tid}/batch/?user_field_names=true", "PATCH",
                                    {"items": [{**values, "id": rid} for rid, values in norm]}, timeout=self._timeout())
        except Exception as e:   # noqa: BLE001 -- told to the caller, per row
            if sent and not write_refused(e):
                return self._no_answer(part, norm, held, e)
            if sent and getattr(e, "status_code", None) in _NAME_THE_ROW:
                return self._one_by_one(part)
            return self._failed(part, e, True)
        self.written = True
        rows = {int(r["id"]): r for r in (res.get("items") or [] if isinstance(res, dict) else [])}
        for it in part:
            it.end("ok")
            self._record(it, shown.get(it.rid) or {}, rows.get(it.rid) or {})
        W._bulk_patch_after_hooks(tid, norm, self.cols, self.current)

    def _shown(self, ids):
        """The rows before the write, in the form the history of a single edit keeps."""
        try:
            from .router_baserow import get_table_data
            r = get_table_data(table_id=str(self.tid), limit=len(ids), row_ids=",".join(map(str, ids)),
                               pageId=self.page, widgetId=self.widget, current={**self.current, "for_storage": True})
            return {int(x.get("id") or x["Id"]): x for x in json.loads(r.body).get("list") or []}
        except Exception:   # as for one row: the change goes on, its history lacks the old value
            return swallowed("row_batch.shown", {}, table_id=self.tid, rows=len(ids))

    def _record(self, it, old, new):
        W = self.W
        try:
            W.log_change("update", self.tid, it.rid,
                         {**{self.cols[k]: {"old": old.get(k), "new": W._audit_new_value(k, v, new)} for k, v in it.values.items()},
                          **(self.press.via if self.press else {})}, self.current)
            from .notify_assignee import notify_assignment_changes
            notify_assignment_changes(self.tid, it.rid, old, new, self.current)
        except Exception:   # the change stands
            swallow("row_batch.record", table_id=self.tid, row_id=it.rid)

    def _no_answer(self, part, norm, held, e):
        """The rows may be stored all the same: the database is asked, nothing is sent again."""
        from .button_write import _landed, _tell
        via = SimpleNamespace(via=self.press.via if self.press else {})
        try:
            hit = _landed(self.W, self.tid, norm, held, self.cols, self.current, via, self.written)
        except Exception:   # noqa: BLE001 -- then nobody knows, and that is the answer
            hit = swallowed("row_batch.landed", set(), table_id=self.tid, rows=len(norm))
        there = [(r, v) for r, v in norm if r in hit]
        for it in part:
            if it.rid in hit:
                it.end("ok")
        if there:
            self.written = True
            self.W._bulk_patch_after_hooks(self.tid, there, self.cols, self.current)
            _tell(self.tid, there, held, self.cols, [], self.current)
        lost = [it for it in part if it.rid not in hit]
        if lost:
            self._failed(lost, e, False)
