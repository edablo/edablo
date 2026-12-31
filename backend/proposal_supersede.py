# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/proposal_supersede.py -- T2247: a newer AI proposal REPLACES an older one.
#
# Measured on northwind 2026-11-20: a connector proposed two changes in one proposal,
# then split them into two proposals and applied both. The first one stayed
# `proposed` for ever: the toast "an AI proposal is waiting for your review" came
# back after every reload, and applying it could only bounce (everything in it was
# already in the draft). Nothing in the state machine said "this one was replaced".
#
# `superseded` is that sentence. It is TERMINAL and reachable from `proposed` ONLY
# (ai_proposals.TRANSITIONS): a proposal somebody started applying is the business
# of T2146 (stale lock, failed, undo), never of this module, and a superseded row
# holds no inverse_ops, so it never counts for dependents().
#
# THREE WAYS IN, from the most to the least certain:
#   1. EXPLICIT -- the issuer says so: POST /api/ai-builder/proposals with
#      `supersedes: [prp_...]`. Closed in the transaction that stores the new row.
#      Only the issuer's OWN proposals: the same token, or -- with no token (panel,
#      assistant) -- the same login. Anything else is reported back in
#      `notSuperseded` with the reason and stays as it was; the new proposal is
#      stored either way (an id that went stale must not cost the user the proposal).
#   2. AUTOMATIC -- on create, for the same TOKEN only: an older `proposed` row
#      whose every op is carried by the new proposal, alone or together with later
#      proposals of that token that are `proposed` or `applied`. "Carried" is
#      deliberately narrow -- the same kind on the same target (op_key) -- and an op
#      this module cannot name (op_key -> None) makes its proposal un-coverable.
#      When in doubt nothing is closed: a row left waiting costs a click, a row
#      closed by mistake loses a change nobody reviewed.
#   3. BY HAND -- the review page shows which later proposals share changes with
#      this one (overlaps) and offers "Close as superseded"; so does a proposal
#      whose apply was refused because its changes are already in place. Another
#      token's or another person's proposal is closed ONLY this way.
#
# Like the rest of the store this executes no op (invariant T1754): it reads the
# stored proposals and moves a status.

import hashlib
import json
import re

from fastapi import HTTPException

from . import ai_proposals as ap
from . import proposal_row_many, proposal_row_move

MAX_SUPERSEDES = 20
_ID_RE = re.compile(r"^prp_[0-9a-f]{12}$")
# The states in which a proposal still CARRIES its changes: waiting, or in the data.
CARRYING = ("proposed", "applied")


def validate_ids(value, what="supersedes"):
    """A list of proposal ids (unique, order kept), or ValueError."""
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(x, str) and _ID_RE.match(x) for x in value):
        raise ValueError("%s must be a list of proposal ids (prp_...)" % what)
    if len(value) > MAX_SUPERSEDES:
        raise ValueError("%s takes at most %d proposals" % (what, MAX_SUPERSEDES))
    return list(dict.fromkeys(value))


def _partial(target):
    part = target.get("partial")
    if not isinstance(part, dict):
        return ("", "", False)
    return (str(part.get("kind") or ""), str(part.get("id") or ""), bool(part.get("remove")))


def op_key(op):
    """What an op changes, as a comparable tuple: its kind plus the identity of its
    target. None = this module cannot say what the op acts on, so it can neither
    cover nor be covered. Two ops with one key are "the same change proposed twice"
    -- the payloads may differ (that is what a revision is)."""
    if not isinstance(op, dict):
        return None
    kind = str(op.get("kind") or "")
    t = op.get("target") if isinstance(op.get("target"), dict) else {}
    p = op.get("payload")
    tid = t.get("tableId", t.get("table_id"))
    tid = str(tid) if tid not in (None, "") else ""
    fid = t.get("fieldId", t.get("field_id"))
    fid = str(fid).replace("field_", "") if fid not in (None, "") else ""
    page = str(t.get("pageId") or t.get("page_id") or "").strip()
    name = str(p.get("name") or "").strip().casefold() if isinstance(p, dict) else ""
    if kind in ("page.save", "page.create", "page.delete"):
        return (kind, page) + _partial(t) if page else None
    if kind in ("record_layout.save", "record_form.save"):
        return (kind, tid) + _partial(t) if tid else None
    if kind == "sidebar.save":
        return (kind,)
    if kind == "table.create":
        return (kind, name) if name else None
    if kind == "field.create":
        return (kind, tid, name) if tid and name else None
    if kind in ("field.update", "field.type_change", "field.delete", "field_meta.save"):
        return (kind, tid, fid) if tid and fid else None
    if kind in ("table.delete", "table_access.save"):   # T2562
        return (kind, tid) if tid else None
    if kind == "row.update":
        rid = t.get("rowId", t.get("row_id"))
        if not tid or rid in (None, "") or not isinstance(p, dict):
            return None
        return (kind, tid, str(rid), tuple(sorted(str(k) for k in p)))
    if kind in proposal_row_many.KINDS:   # T2579: the same fields of the same records; T2580
        return proposal_row_many.op_key(tid, op)
    if kind == proposal_row_move.KIND:   # T2580
        return proposal_row_move.op_key(tid, op)
    if kind == "row.trash":   # T2577; row.duplicate has no identity: two copies are two changes
        return (kind, tid, str(t.get("rowId"))) if tid and t.get("rowId") else None
    if kind == "comment.resolve":   # T2578
        return (kind, str(t.get("commentId"))) if t.get("commentId") else None
    if kind == "comment.create":   # only one that notifies: two open cards would tell the same people twice
        who = sorted(str(x.get("login")) for x in t.get("notify") or [])
        return (kind, tid, str(t.get("rowId")), str((op.get("payload") or {}).get("parent_comment_id")), ",".join(who)) if who else None
    if kind == "row.create":
        if not tid or not isinstance(p, dict):
            return None
        digest = hashlib.sha256(json.dumps(p, sort_keys=True, default=str).encode("utf-8")).hexdigest()
        return (kind, tid, digest[:16])
    return None   # template.apply, automation.*: no identity to compare


def keys_of(proposal):
    """op_key of every op, in op order (None kept: it marks "cannot be covered"). T2570:
    an op that changes several elements of one page / card gives one key per element,
    so it carries an older proposal of one of them, and is carried only by all."""
    out = []
    for op in (proposal or {}).get("ops") or []:
        t = op.get("target") if isinstance(op, dict) else None
        if isinstance(t, dict) and isinstance(t.get("partials"), list):
            out += [op_key(dict(op, target=dict(t, partial=p))) for p in t["partials"]]
        else:
            out.append(op_key(op))
    return out


def _keyset(proposal):
    return {k for k in keys_of(proposal) if k is not None}


def covering(old_keys, pool):
    """Which proposals of `pool` ([(id, keyset)]) carry EVERY op of the old one?
    The ids that contribute, in pool order -- or None when anything is left
    uncovered, when the old proposal has an op without a key, or has no ops."""
    if not old_keys or any(k is None for k in old_keys):
        return None
    need = set(old_keys)
    union = set()
    for _, ks in pool:
        union |= ks
    if not need <= union:
        return None
    return [pid for pid, ks in pool if ks & need]


def _close(cur, tenant_id, pid, by_ids, login):
    cur.execute(f"UPDATE {ap.TABLE} SET status='superseded', status_by=%s, status_at=now(), "
                "superseded_by=%s::jsonb WHERE tenant_id=%s AND id=%s AND status='proposed' RETURNING id",
                (login, json.dumps(list(by_ids)), tenant_id, pid))
    return cur.fetchone() is not None


def same_author(row_token, row_login, token_id, login):
    """May a NEW proposal of (token_id, login) close this row by naming it? The
    same token; without a token, a token-less row of the same login."""
    if token_id:
        return row_token == token_id
    return not row_token and bool(login) and row_login == login


def close_on_create(cur, *, tenant_id, new_id, proposal, token_id, created_by, explicit=()):
    """Run inside the transaction that inserted `new_id`. Closes what the new
    proposal replaces (module header, ways 1 and 2).
    Returns {"superseded": [ids], "notSuperseded": [{id, reason}]}."""
    out = {"superseded": [], "notSuperseded": []}
    # One at a time per tenant: two proposals created at once must not each count
    # the other as the carrier of a third.
    cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", ("ai_proposals.supersede:%s" % tenant_id,))
    explicit = [x for x in explicit or () if x != new_id]
    if explicit:
        cur.execute(f"SELECT id, status, token_id, created_by FROM {ap.TABLE} "
                    "WHERE tenant_id=%s AND id = ANY(%s)", (tenant_id, explicit))
        found = {r[0]: r for r in cur.fetchall()}
        for pid in explicit:
            r = found.get(pid)
            if not r:
                why = "no such proposal in this workspace"
            elif not same_author(r[2], r[3], token_id, created_by):
                why = ("made by another connector or person -- a new proposal closes only its author's "
                       "own; a designer can close it on the review page")
            elif r[1] != "proposed":
                why = "it is %s, not waiting for review" % r[1]
            elif _close(cur, tenant_id, pid, [new_id], created_by):
                out["superseded"].append(pid)
                continue
            else:
                why = "it changed state meanwhile"
            out["notSuperseded"].append({"id": pid, "reason": why})
    new_keys = _keyset(proposal)
    if not token_id or not new_keys:
        return out
    cur.execute(f"SELECT id, status, proposal FROM {ap.TABLE} WHERE tenant_id=%s AND token_id=%s "
                "AND id<>%s AND status = ANY(%s) ORDER BY created_at, id",
                (tenant_id, token_id, new_id, list(CARRYING)))
    rows = [r for r in cur.fetchall() if r[0] not in out["superseded"]]
    closed = set()
    # Newest first, so a row closed here is no longer counted as the carrier of an
    # older one: three revisions of one change end as "superseded by the newest".
    for i in range(len(rows) - 1, -1, -1):
        pid, status, prop = rows[i]
        if status != "proposed":
            continue
        pool = [(r[0], _keyset(r[2])) for r in rows[i + 1:] if r[0] not in closed]
        pool.append((new_id, new_keys))
        by = covering(keys_of(prop), pool)
        # The new proposal has to be part of the answer: otherwise nothing changed
        # for this row just now, and closing it here would be a surprise.
        if by and new_id in by and _close(cur, tenant_id, pid, by, created_by):
            closed.add(pid)
            out["superseded"].append(pid)
    return out


def overlaps(tenant_id, pid, may_see=None):
    """For the review page of a WAITING proposal: the later proposals -- anybody's --
    that still carry one of its changes. None when the row does not exist.
    {total, covered, overlaps: [{id, summary, status, status_at, created_by, instance,
    shared}]}, newest first; with may_see(created_by, proposal) only those it lets through. `covered` = every op of this one is in the others."""
    conn = ap._conn()
    try:
        with conn.cursor() as cur:
            ap._ensure(cur)
            cur.execute(f"SELECT proposal, created_at, status FROM {ap.TABLE} WHERE id=%s AND tenant_id=%s",
                        (pid, tenant_id))
            row = cur.fetchone()
            if not row:
                return None
            keys = keys_of(row[0])
            mine = {k for k in keys if k is not None}
            out = {"total": len(keys), "covered": False, "overlaps": []}
            if row[2] != "proposed" or not mine:
                return out
            cur.execute(f"SELECT id, summary, status, status_at, created_by, instance, proposal FROM {ap.TABLE} "
                        "WHERE tenant_id=%s AND id<>%s AND status = ANY(%s) AND created_at >= %s "
                        "ORDER BY created_at DESC, id DESC LIMIT 200",
                        (tenant_id, pid, list(CARRYING), row[1]))
            pool = []
            for r in cur.fetchall():
                if may_see is not None and not may_see(r[4], r[6]):
                    continue
                ks = _keyset(r[6])
                shared = len(mine & ks)
                if not shared:
                    continue
                pool.append((r[0], ks))
                out["overlaps"].append(dict(ap._row(("id", "summary", "status", "status_at", "created_by",
                                                     "instance"), r[:6]), shared=shared))
            out["covered"] = covering(keys, pool) is not None
            return out
    finally:
        conn.close()


def superseding(tid, pid, value):
    """T2247: the `superseded_by` of a hand-made close -- ids of proposals of THIS
    workspace, never the proposal itself (moved from router_ai_builder, T2450). May be empty: "the changes are already in
    place" is a reason too, and then there is no proposal to name."""
    try:
        ids = validate_ids(value, "superseded_by")
    except ValueError as e:
        raise HTTPException(400, str(e))
    for other in ids:
        if other == pid:
            raise HTTPException(400, "a proposal cannot supersede itself")
        if not ap.get(tid, other):
            raise HTTPException(400, "superseded_by: no proposal %s in this workspace" % other)
    return ids
