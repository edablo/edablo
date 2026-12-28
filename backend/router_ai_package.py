# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_ai_package.py -- T2519: the routes of a proposal for a whole small app
# (steps that name what earlier steps make; rules in proposal_package.py).
#
#   POST /api/ai-builder/proposals/{pid}/resolve   while it is applied: names -> real ids
#   POST /api/ai-builder/proposals/{pid}/drop      while it waits: take one part out
#   preflight()                                    called by the status route at `applying`
#
# The invariant of the AI Builder stands: this file EXECUTES NOTHING. The client runs
# every step over the ordinary routes; here the server only verifies the ids the client
# reports and rewrites the STORED steps with them, so the inverse check, the token
# guards and the dependents all read real ids.
import copy

from fastapi import APIRouter, Depends, HTTPException

from .deps import get_current_user
from . import ai_proposals, proposal_access, proposal_package, proposal_package_store, proposal_run
from . import sse as sse_manager
from .person_keys import People   # T2617
from .proposal import LiveContext, OpError, validate_proposal_semantic
from .router_ai_builder import (_login, _preview_url_static, _require, _require_row, _tenant,
                                _token_id, _with_owner)

router = APIRouter(prefix="/api/ai-builder", tags=["ai-builder"])


def preflight(current, pid):
    """T2519: a package is checked once more when it takes the lock -- against the
    structure as it is NOW and with the rights of the person (or token) applying,
    not only of whoever proposed it. Refused whole (409), before the first write."""
    row = ai_proposals.get(_tenant(current), pid)
    prop = (row or {}).get("proposal") or {}
    if not row or row.get("status") not in ("proposed", "failed") or not proposal_package.is_package(prop):
        return
    try:
        proposal_package.check(_as_sent(proposal_package.pristine(prop)), LiveContext(current),
                               source=row.get("source"))
    except OpError as e:
        msg = str(e)
        reasons = [r[2:] for r in msg.split("\n") if r.startswith("- ")] or [msg]
        raise HTTPException(409, "Not applied, nothing was changed: " + "; ".join(reasons))
    # A token deletes a table only with a data snapshot from the last 48 hours (T2468),
    # also to take back a table it made a minute ago. So that "all or nothing" holds for
    # a connector too, the server makes sure one exists BEFORE the first write (the same
    # helper a high-risk delete uses; no snapshot, no lock: 409).
    if _token_id(current) and any(o.get("kind") == "table.create" for o in prop.get("ops") or []):
        from . import ai_backup
        ai_backup._ensure_snapshot(_tenant(current), _login(current) or "connector",
                                   "Before AI proposal %s (new tables)" % pid)


def _as_sent(prop):
    """The stored steps in the shape the contract judges. A whole-config write (menu,
    page, record card, form) is stored WITH the keys the read path had cut
    (router_ai_builder._graft_reads) -- server-set markers like a menu section's
    `system`. Judged again as stored, the proposal would be refused for keys its
    author never sent; so they are cut the same way the read path cuts them."""
    from . import builder_partial
    from .proposal import _STRUCTURE_OF
    prop = copy.deepcopy(prop)
    for op in prop.get("ops") or []:
        skind = _STRUCTURE_OF.get(op.get("kind"))
        if skind and isinstance(op.get("payload"), dict):
            op["payload"] = builder_partial.project(skind, op["payload"])["config"]
    return prop


def _table_name(table_id):
    from .pg import pg_connect
    conn = pg_connect(connect_timeout=6)
    try:
        cur = conn.cursor()
        cur.execute("SELECT name FROM database_table WHERE id=%s AND NOT trashed", (int(table_id),))
        r = cur.fetchone()
        return r[0] if r else None
    finally:
        conn.close()


def _field_id_by_name(table_id, name, above=None):
    """The id of the field of `table_id` named `name` (case ignored), or None. With
    `above`, only a field whose id is higher (one this apply created)."""
    from .pg import pg_connect
    conn = pg_connect(connect_timeout=6)
    try:
        cur = conn.cursor()
        cur.execute("SELECT id FROM database_field WHERE table_id=%s AND NOT trashed AND lower(name)=lower(%s) "
                    "ORDER BY id DESC LIMIT 1", (int(table_id), str(name).strip()))
        r = cur.fetchone()
    finally:
        conn.close()
    if not r or (above is not None and int(r[0]) <= int(above)):
        return None
    return int(r[0])


def _ops_out(current, ops):
    """The steps as every other read of a proposal gives them to this caller."""
    return People(current).proposal({"proposal": {"ops": ops}})["proposal"]["ops"]


@router.post("/proposals/{pid}/resolve")
def resolve_proposal(pid: str, body: dict, current=Depends(get_current_user)):
    """T2519: while a PACKAGE is being applied, the client reports which id a named step
    produced ({bindings: {name: id}}) and gets the steps back with real ids where the
    names stood (proposal_package, rule 2). Every reported id is VERIFIED -- new (above
    the id floor taken at the lock), in this workspace, carrying the name the step gave
    it -- and the field ids are looked up here, never reported. The stored proposal is
    rewritten with them, so the inverse check and the token guards read real ids.
    Only while `applying`; a token only for the proposal it created."""
    _require_row(current, pid)
    tid, tok = _tenant(current), _token_id(current)
    st = ai_proposals._stored(tid, pid)
    if not st:
        raise HTTPException(404, "No such proposal in this workspace")
    if tok and not ai_proposals.token_may_drive(ai_proposals.get(tid, pid), tok):
        raise HTTPException(403, ai_proposals.FOREIGN_TOKEN_MSG + _preview_url_static(pid))
    status, prop, floor = st[0], st[1] or {}, dict(st[2] or {})
    if status != "applying":
        raise HTTPException(409, "proposal %s is not being applied (it is %s)" % (pid, status))
    if not proposal_package.is_package(prop):
        return {"ops": _ops_out(current, prop.get("ops") or []), "pending": [], "bindings": {}}
    template = proposal_package.template_of(prop)
    known = proposal_package.aliases(template)
    have = {k: int(v) for k, v in (floor.get("bindings") or {}).items()}
    sent = (body or {}).get("bindings")
    if sent is not None and not isinstance(sent, dict):
        raise HTTPException(400, "bindings must be an object {name: id}")
    from .proposal_inverse import BaserowProbe
    made = proposal_run.made_of(tid, pid)
    probe = BaserowProbe(tid, ai_proposals._conn, current=current)
    fresh = {}
    for alias, raw in (sent or {}).items():
        if alias not in known:
            raise HTTPException(400, "no step of this proposal is named %r" % alias)
        try:
            oid = int(raw)
        except (TypeError, ValueError):
            raise HTTPException(400, "bindings.%s must be an id" % alias)
        if alias in have:
            if have[alias] != oid:
                raise HTTPException(409, "the name %r already stands for %d" % (alias, have[alias]))
            continue
        fresh[alias] = oid

    def refuse(alias, oid):
        raise HTTPException(400, "bindings.%s: %d is not what step %d of this proposal created"
                            % (alias, oid, known[alias]["index"] + 1))

    rows_floor = dict(floor.get("rows") or {})
    for alias, oid in fresh.items():                       # tables first: rows live in them
        if known[alias]["kind"] != "table":
            continue
        op = template[known[alias]["index"]]
        low = floor.get("table")
        taken = [v for k, v in have.items() if known.get(k, {}).get("kind") == "table"]
        want = str(((op.get("payload") or {}).get("name")) or "").strip()
        if low is None or oid <= int(low) or oid in taken or not probe.table_in_tenant(oid) \
                or proposal_run.find(made, "table", oid) is None \
                or str(_table_name(oid) or "").strip() != want:
            refuse(alias, oid)
        have[alias] = oid
        rows_floor.setdefault(str(oid), probe.max_row_id(oid))   # what it was born with is not this apply's

    def field_id(table_id, name):
        if table_id in [v for k, v in have.items() if known.get(k, {}).get("kind") == "table"]:
            return _field_id_by_name(table_id, name)
        seen = LiveContext(current).visible_fields(table_id)
        if seen is None:
            return None
        for fid, f in seen.items():
            if str(f.get("title") or f.get("name") or "").strip().casefold() == str(name).strip().casefold():
                return fid
        # a field THIS apply added to a table that existed: the schema cache may not have it yet
        return _field_id_by_name(table_id, name, above=floor.get("field")) if floor.get("field") is not None else None

    ops, _pending = proposal_package.resolve_ops(template, have, field_id)
    for alias, oid in fresh.items():                       # rows: in the table their step names
        if known[alias]["kind"] != "row":
            continue
        t = (ops[known[alias]["index"]].get("target") or {})
        try:
            table_id = int(t.get("tableId", t.get("table_id")))
        except (TypeError, ValueError):
            refuse(alias, oid)
        low = rows_floor.get(str(table_id))
        taken = [v for k, v in have.items() if known.get(k, {}).get("kind") == "row"]
        if low is None or oid <= int(low) or oid in taken or not probe.row_exists(table_id, oid):
            refuse(alias, oid)
        have[alias] = oid
    ops, pending = proposal_package.resolve_ops(template, have, field_id)
    floor["bindings"] = have
    if rows_floor:
        floor["rows"] = rows_floor
    stored = proposal_package_store.store_resolution(tid, pid, dict(prop, ops=ops, template=template), floor)
    if stored is None:
        raise HTTPException(409, "proposal %s is no longer being applied" % pid)
    return {"ops": _ops_out(current, ops), "pending": pending, "bindings": have}


@router.post("/proposals/{pid}/drop")
def drop_part(pid: str, body: dict, current=Depends(get_current_user)):
    """T2519: take ONE part out of a package that still waits ({index}). Only in the
    panel, only when no later step needs it (409 with the reasons otherwise), and the
    smaller package is checked whole again before it replaces the stored one."""
    _require(current)
    if _token_id(current):
        raise HTTPException(403, "Parts are taken out of a proposal on its page in the panel: "
                            + _preview_url_static(pid))
    tid = _tenant(current)
    row = ai_proposals.get(tid, pid)
    if not row:
        raise HTTPException(404, "No such proposal in this workspace")
    prop = row.get("proposal") or {}
    ops = prop.get("ops") or []
    if row.get("status") != "proposed" or not proposal_package.is_package(prop):
        raise HTTPException(409, "Parts can be taken out only of a proposal with several linked steps "
                                 "that still waits for review.")
    try:
        index = int((body or {}).get("index"))
    except (TypeError, ValueError):
        raise HTTPException(400, "index is required")
    if not 0 <= index < len(ops):
        raise HTTPException(400, "there is no such step")
    if len(ops) < 2:
        raise HTTPException(409, "This is the only step -- reject the proposal instead.")
    needed = proposal_package.dependents_of(ops, index)
    if needed:
        raise HTTPException(409, "This part cannot be taken out: " + "; ".join(needed) + ".")
    smaller = dict(prop, ops=proposal_package.without(ops, index))
    smaller.pop("package", None)
    try:
        if proposal_package.is_package(smaller):
            norm = proposal_package.check(smaller, LiveContext(current), source=row.get("source"))
        else:
            norm = validate_proposal_semantic(smaller, LiveContext(current), source=row.get("source"))
            norm["package"] = proposal_package.summary(norm["ops"])
    except OpError as e:
        msg = str(e)
        reasons = [r[2:] for r in msg.split("\n") if r.startswith("- ")] or [msg]
        raise HTTPException(409, "This part cannot be taken out: " + "; ".join(reasons))
    proposal_access.after_drop(norm, prop)   # T2565: without its only opening step it is no longer `high`
    desc = row.get("description")
    if isinstance(desc, list):
        desc = [d for i, d in enumerate(desc) if i != index]
    stored = proposal_package_store.replace_waiting(tid, pid, norm, desc)
    if stored is None:
        raise HTTPException(409, "proposal %s no longer waits for review" % pid)
    from . import audit
    audit.log_change("ai_proposal.part_removed", None, None,
                     {"proposal": pid, "step": index + 1, "kind": ops[index].get("kind")},
                     current=current, source="panel")
    sse_manager.push_tenant_event(tid, "proposal")
    return _with_owner(stored, current)
