# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2391 -- the row rule on the live update stream.

A row-change event names the rows that changed (T1984), and it went to everyone
subscribed to the table. No content, but a list of ids and the moment each one
changed, for rows the row rule hides. One RowCut per open stream cuts every
event to the rows THIS subscriber may see; an event with nothing left is not
sent at all.

A ROW THAT LEAVES THE RULE (its driver is changed to somebody else) is the case
a plain "visible now?" gets wrong: the id would be dropped and the row would
stay on the screen until a reload. So the cut remembers which rows this stream
could see, names such a row one last time -- the browser re-reads it, gets
nothing back and removes it -- and forgets it.

A DELETED row is judged as it was: Baserow moves it to the trash with its values
in place, so the rule still answers.

Edge, accepted: a row that came into view through a change in ANOTHER table,
and then leaves the rule, is not named; it goes away at the next reload.
"""
import asyncio
import weakref

from .observability.swallow import swallow
from .permissions_common import gate_roles
from .pg import pg_connect
from .row_scope import DENY_SQL, row_scope_ids, row_scope_where
from . import sql_ident as _sid

# One event wakes every open stream of the table, and each cut takes a pooled
# connection: without a cap one change could take the whole pool (T218).
_gate = asyncio.Semaphore(4)

# T2696: streams that start with the same rows share one copy of them.
_bases = weakref.WeakValueDictionary()      # hash of a row set -> the set


def _shared(ids):
    ids = frozenset(ids)
    held = _bases.get(hash(ids))
    if held == ids:
        return held
    _bases[hash(ids)] = ids
    return ids


class _Known:
    """The rows one stream may hear about: a shared start, and its own changes."""

    def __init__(self, ids=()):
        self.base, self.added, self.gone = _shared(ids), set(), set()

    def __contains__(self, i):
        return i in self.added or (i in self.base and i not in self.gone)

    def forget(self, ids):
        for i in ids:
            self.added.discard(i)
            if i in self.base:
                self.gone.add(i)

    def add(self, ids):
        for i in ids:
            self.gone.discard(i)
            if i not in self.base:
                self.added.add(i)


def _visible(current, tid, ids):
    """The ones of `ids` the caller may see, trashed rows included; None = no rule."""
    conn = pg_connect()
    try:
        cur = conn.cursor()
        frag, params = row_scope_where(cur, tid, current)
        if not frag:
            return None
        if frag == DENY_SQL:
            return set()
        cur.execute(f'SELECT t.id FROM "{_sid.tbl(tid)}" t WHERE t.id = ANY(%s){frag}', [list(ids), *params])
        return {r[0] for r in cur.fetchall()}
    finally:
        conn.close()


def _cut_fields(current, tid, event):
    """T2441 p.3: an aifill cue names field ids -- only the ones THIS subscriber
    may see. A cue left with no field is not sent."""
    from .ai_fill_guard import cut_error, unreadable_cols
    try:
        hide = unreadable_cols(current, tid)
    except Exception:   # rules unreadable: a job cue is only dropped, like a row it cannot judge
        swallow("sse_row_scope._cut_fields", table=tid)
        return None
    if not hide:
        return event
    out = {**event, "fields": [f for f in event.get("fields") or [] if f not in hide],
           "written": [f for f in event.get("written") or [] if f not in hide],
           "error": cut_error(event.get("error"), event.get("fields"), hide)}   # T2461
    return out if out["fields"] else None


class RowCut:
    def __init__(self, current, table_ids):
        """Blocking (one id scan per table a rule restricts). Raises when the
        rules will not read, and the route then refuses the stream."""
        self.current = current
        self.owner = "owner" in gate_roles(current)      # no rule applies to an owner
        self.known = {} if self.owner else {
            t: _Known(row_scope_ids(t, current) or ()) for t in {int(t) for t in table_ids}}

    def cut(self, event):
        """The event this subscriber gets, or None for no event. Blocking."""
        named = "row" in event                           # `aifill` names one row (T1963)
        changed = [event["row"]] if named else event.get("changed") or []
        deleted = event.get("deleted") or []
        if self.owner or not (changed or deleted):
            return event
        try:
            tid = int(event["table"])
            now = _visible(self.current, tid, {*changed, *deleted})
        except Exception:
            # The change is real and the rows cannot be judged: say THAT the
            # table changed and not which rows. The browser reloads it through
            # the guarded route. A job cue is only dropped.
            swallow("sse_row_scope.cut", table=event.get("table"))
            return None if named else {k: v for k, v in event.items() if k not in ("changed", "deleted")}
        if now is None:
            return _cut_fields(self.current, tid, event) if named else event
        known = self.known.get(tid)
        if known is None:
            known = self.known[tid] = _Known()
        mine = now | {i for i in (*changed, *deleted) if i in known}
        if named:
            return _cut_fields(self.current, tid, event) if event["row"] in mine else None
        out = {**event, "changed": [i for i in changed if i in mine], "deleted": [i for i in deleted if i in mine]}
        known.forget((*changed, *deleted))
        known.add(i for i in changed if i in now)
        return out if out["changed"] or out["deleted"] else None

    async def __call__(self, event):
        async with _gate:
            return await asyncio.to_thread(self.cut, event)
