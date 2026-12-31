# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/pat_inverse_guard.py -- T2095 / T2096: a designer PAT reaches the raw
# DELETE routes and the field PATCH route ONLY because a Proposal's INVERSE needs
# them (personal_tokens._ALLOW_DESIGNER: "inverses ONLY"). But the allowlist is a
# path check; it cannot tell a legitimate inverse from a bare call, because the
# credential and the URL are identical either way. Until this guard, a designer
# token could:
#   * DELETE any table of its tenant (with force=true, skipping the snapshot gate),
#   * DELETE any field,
#   * DELETE any orphan page (which also removes the LIVE copy),
#   * PATCH a field's `type`/`primary` -- a data-rewriting change the proposal
#     contract forbids (proposal.FIELD_UPDATE_FORBIDDEN_KEYS),
# all WITHOUT a proposal, confirm, preview, or any row in panel.ai_proposals.
# proposal.NEVER_ALLOWED says these are "not shipped / inverse only"; this module
# is where the server stops trusting the client to honour that.
#
# WHO THIS GUARDS. Only a PAT principal (session.pat set). A cookie session --
# the owner or a designer clicking in Raw Data / the panel -- is untouched: they
# already hold the destructive capability directly (T1151), and the panel's own
# undo runs under that cookie. The constrained credential is the token.
#
# HOW A LEGITIMATE INVERSE IS RECOGNISED. Every inverse the connector / panel
# executor runs carries AI provenance headers (provenance.py), including
# X-Edablo-Origin-Proposal = the proposal id. This module reads the proposal id
# from the request-scoped provenance (set once by the ASGI middleware) and
# requires it to name a proposal of THIS tenant whose scope actually covers the
# object being deleted, and that THIS token created (T2098 -- token B cannot run
# the inverses of token A's proposal, nor of a panel one):
#   * page.delete  -> pageId must be in the proposal's page_ids. page_ids is
#                     derived from the proposal's VALIDATED ops (ai_proposals.
#                     page_ids_of), never from client-reported data, so this leg
#                     is robust on its own: a token can only delete a page its
#                     own proposal created.
#   * table/field  -> the proposal must be `applied` and its stored inverse_ops
#                     must carry a matching table.delete_if_seed / field.
#                     delete_if_empty descriptor. The id<->proposal link for a
#                     table/field exists ONLY in inverse_ops (the id is assigned
#                     by Baserow at create time, so it is not in the forward op),
#                     so this leg is as strong as the trust in inverse_ops --
#                     which is T2097's subject. Cross-ref: once T2097 has the
#                     server verify inverse_ops semantically, this leg inherits
#                     that strength for free.
#
# A failed APPLY's in-process rollback (status still `applying`, inverse_ops not
# yet stored) therefore cannot delete a table/field through here: the rollback
# DELETEs 403 and the created objects are left in place for the human to see,
# which is the safe failure. Pages still roll back (page_ids is known at that
# point). This asymmetry is deliberate and documented in DOCS_backend.md.
#
# T2096 (type/primary) needs none of the above: field.patch (the only inverse of
# field.update) never restores `type`/`primary` -- the forward op cannot carry
# them (proposal rejects it), so the restore payload cannot either. A PAT is
# therefore refused those keys UNCONDITIONALLY, with no provenance exception.

from fastapi import HTTPException

from .pat_inverse_menu import menu_of, page_unchanged
from .proposal import FIELD_UPDATE_FORBIDDEN_KEYS

# The proposal states during which an inverse legitimately runs. `applied` is the
# undo window (status flips to `undone` only AFTER the inverses run). `applying`
# is the apply-rollback window -- allowed for pages (page_ids is known) but it
# yields no inverse_ops match for table/field, so those are refused in it.
_INVERSE_STATES = ("applied", "applying")


def _in_window(row):
    """True while a token may run this proposal's forward or inverse writes.

    T2255 (audit 2026-11-04 K-1, connector repository #22): since T2146 a proposal that
    stopped mid-apply is `failed` WITH the inverse_ops of every step still in the
    data, and the store allows failed -> undone. A connector undoing it runs the
    same inverse writes as an undo of `applied` -- so `failed` opens the window,
    but only with stored inverse_ops: a `failed` row without them has nothing to
    take back, and re-applying it goes through `applying` first."""
    st = (row or {}).get("status")
    if st in _INVERSE_STATES:
        return True
    return st == "failed" and bool((row or {}).get("inverse_ops"))


# ── T2438 (Gemini audit part 23, point 2): bind the CONTENT, once ────────────
# Until T2438 the building guards below asked only "does the driven proposal name
# this object, and is it applying/applied". An `applied` proposal stays applied
# for ever, so after one approved change its token could send the same
# X-Edablo-Origin-Proposal again with ANY body -- rewrite the menu, a page, a role's
# field access -- with no new proposal and no human. Now every guarded write of a
# PAT must be one of exactly two things:
#   forward -- status `applying` and the body equals an op of the proposal (the
#              executors send op.payload as is; `_rev` is the write layer's own);
#   undo    -- status applied/failed and the body equals a STORED inverse
#              (`before` / `restore`, checked against the ops by proposal_inverse).
# The one exception is the in-process rollback of a failed apply (still
# `applying`, inverse not stored yet): allowed once per forward write already
# made on that object. Until T2456 (Gemini re-audit R2-24) its content was
# UNBOUND, so one approved write bought one arbitrary write on the same object:
# send the approved menu, then "roll back" to a menu with ownerOnly removed.
# Now the rollback body must be what the SERVER saw before the forward write:
#   documents (page, menu, record cards/forms) -- the copy capture_floor read
#     when the proposal took the lock (id_floor.before, T2434);
#   partial writes (field PATCH, field settings) -- the values this guard read
#     when it let the forward write through (_note_before), key by key.
# The same server-read values bound the UNDO of a partial write: the stored
# `restore` of field.patch / field_meta.restore is client-reported (only its
# KEYS are checked by proposal_inverse), so without this a token could report
# any value there and write it as "the undo".
# Each write is taken once per attempt (ai_proposals.consume_use).
import hashlib
import json

_SERVER_KEYS = ("_rev",)


def _canon(v):
    """Stable text of a JSON value, so a dict sent over the wire and one read from
    jsonb compare equal regardless of key order."""
    return json.dumps(v, sort_keys=True, separators=(",", ":"), default=str)


def _digest(v):
    return hashlib.sha256(_canon(v).encode()).hexdigest()[:24]


def _strip(body):
    if not isinstance(body, dict):
        return body
    return {k: v for k, v in body.items() if k not in _SERVER_KEYS}


def _consume(current, row, key, limit):
    from . import ai_proposals
    if not ai_proposals.consume_use((current or {}).get("tenant_id"), row.get("id"),
                                    row.get("status_at"), key, limit):
        raise HTTPException(403, "A connector token makes each approved change once; this one "
                                 "was already made. Ask for a new proposal.")


def _used(current, row, prefix):
    from . import ai_proposals
    return ai_proposals.use_count((current or {}).get("tenant_id"), row.get("id"),
                                  row.get("status_at"), prefix)


_BEFORE = "before"   # ledger "attempt" of server-read befores: they outlive the status change


def _note_before(current, row, obj, values):
    """Remember, per key, what the server read on `obj` before a forward write."""
    from . import ai_proposals
    for k, v in (values or {}).items():
        ai_proposals.consume_use((current or {}).get("tenant_id"), row.get("id"), _BEFORE,
                                 "bef:%s:%s" % (obj, _digest([k, v])), 10 ** 6)


def _noted(current, row, prefix):
    from . import ai_proposals
    return ai_proposals.use_count((current or {}).get("tenant_id"), row.get("id"), _BEFORE, prefix)


def _is_before(current, row, obj, patch):
    """Every value of `patch` is one the server read on `obj` before a forward write."""
    return all(_noted(current, row, "bef:%s:%s" % (obj, _digest([k, v]))) for k, v in patch.items())


def _doc_before(current, row, key):
    """(found, document) -- what the server read behind `key` when the proposal
    took the `applying` lock (proposal_inverse.capture_floor, T2434)."""
    from . import ai_proposals
    befores = ai_proposals.befores((current or {}).get("tenant_id"), row.get("id"))
    if not key or key not in befores:
        return False, None
    return True, befores[key]


_NOT_BEFORE = ("A connector token rolls a change back only to exactly what was there before "
               "it; this is something else.")


def _bind(current, row, obj, body, forwards, inverses, before_key=None, rb_body=None):
    """Allow `body` on `obj` only as one of `forwards` (applying) or `inverses`
    (applied/failed), each once; or as the rollback of a forward write already
    made on `obj` in this attempt -- and then only with the document the server
    read behind `before_key` at the lock (T2456; `rb_body` = the body as the
    route will store it, when that differs from what was sent). 403 otherwise."""
    h = _digest(body)
    if row.get("status") == "applying":
        n = sum(1 for f in forwards if _digest(f) == h)
        if n:
            return _consume(current, row, "fwd:%s:%s" % (obj, h), n)
        made = _used(current, row, "fwd:%s:" % obj)
        if made:
            found, before = _doc_before(current, row, before_key)
            sent = body if rb_body is None else rb_body
            if not found or before is None or (isinstance(before, dict) and before.get("_missing")) \
                    or _digest(_strip(before)) != _digest(sent):
                raise HTTPException(403, _NOT_BEFORE)
            return _consume(current, row, "rb:%s" % obj, made)
        raise HTTPException(403, "A connector token writes only what its approved proposal says; "
                                 "this does not match it.")
    n = sum(1 for i in inverses if _digest(i) == h)
    if n:
        return _consume(current, row, "undo:%s:%s" % (obj, h), n)
    raise HTTPException(403, "A connector token writes to an applied proposal's objects only to "
                             "undo it, with exactly what was there before.")


def _inverses(row, kind, **match):
    """Stored inverse descriptors of `kind` whose fields equal `match` (string-compared)."""
    out = []
    for d in row.get("inverse_ops") or []:
        if isinstance(d, dict) and d.get("kind") == kind and \
                all(str(d.get(k)) == str(v) for k, v in match.items()):
            out.append(d)
    return out


def _bind_subset(current, row, obj, patch, forwards, inverses, before=None):
    """_bind for a PARTIAL write: `patch` ({key: value}) must be contained in one
    of the forward maps (applying) or inverse maps (undo) -- a setting whose value
    was already right is not re-sent, so equality would be too strict.
    `before()` -> {key: value} the server holds NOW for the keys of `patch`; read
    when a forward write is let through, and what a rollback or an undo of this
    object must then send back (T2456)."""
    def within(m):
        return all(k in m and _canon(m[k]) == _canon(v) for k, v in patch.items())
    h = _digest(patch)
    if row.get("status") == "applying":
        n = sum(1 for f in forwards if within(f))
        if n:
            was = before() if before else {}
            _consume(current, row, "fwd:%s:%s" % (obj, h), n)
            return _note_before(current, row, obj, was)
        made = _used(current, row, "fwd:%s:" % obj)
        if made:
            if not _is_before(current, row, obj, patch):
                raise HTTPException(403, _NOT_BEFORE)
            return _consume(current, row, "rb:%s" % obj, made)
        raise HTTPException(403, "A connector token writes only what its approved proposal says; "
                                 "this does not match it.")
    n = sum(1 for i in inverses if within(i))
    if n:
        # The stored restore is the CLIENT's report. When this token made the
        # forward write the server noted what was there; anything else is not
        # an undo. (No note = applied in the panel by a person: their report.)
        if _noted(current, row, "bef:%s:" % obj) and not _is_before(current, row, obj, patch):
            raise HTTPException(403, _NOT_BEFORE)
        return _consume(current, row, "undo:%s:%s" % (obj, h), n)
    raise HTTPException(403, "A connector token writes to an applied proposal's objects only to "
                             "undo it, with exactly what was there before.")


def _pat(current):
    """The PAT id if this principal authenticated with a personal token, else
    None (a cookie session -- not guarded here)."""
    return ((current or {}).get("session") or {}).get("pat")


def _proposal_id():
    """The proposal id the executor put on this request (X-Edablo-Origin-Proposal),
    or None. Read from the request-scoped provenance, never from the body."""
    from . import provenance
    prov = provenance.get_provenance() or {}
    return prov.get("proposalId")


def _proposal_row(current):
    """The proposal named by this request's provenance, scoped to the caller's
    tenant, or raises 403. A connector that forgets the header, or names a
    proposal from another workspace, is refused BEFORE anything is deleted."""
    pid = _proposal_id()
    if not pid:
        raise HTTPException(403, "A connector token may delete this only while undoing an "
                                 "AI proposal; this request names no proposal.")
    from . import ai_proposals
    row = ai_proposals.get((current or {}).get("tenant_id"), pid)
    if not row:
        raise HTTPException(403, "The proposal this delete refers to is not in this workspace.")
    if not ai_proposals.token_may_drive(row, _pat(current)):
        # T2098: a token's undo runs the inverses BEFORE it reports `undone`, so
        # the status gate alone would refuse token B only after B had deleted A's
        # table. Same rule, checked where the first destructive write lands.
        raise HTTPException(403, ai_proposals.FOREIGN_TOKEN_MSG + str(pid))
    from . import proposal_run
    if proposal_run.ended((current or {}).get("tenant_id"), row):   # T2676
        raise HTTPException(403, "The apply of this proposal ended: nothing was reported for %d "
                                 "minutes. Check what was changed and ask for a new proposal."
                                 % proposal_run.IDLE_MINUTES)
    return row


def _inverse_has(row, kind, key, value):
    """True if the proposal's stored inverse_ops carry a descriptor of `kind`
    whose `key` equals `value` (string-compared: ids ride as int or str)."""
    if row.get("status") not in ("applied", "failed"):   # T2255: undo of a stopped apply
        return False
    for d in row.get("inverse_ops") or []:
        if isinstance(d, dict) and d.get("kind") == kind and str(d.get(key)) == str(value):
            return True
    return False


# ── T2456 (Gemini re-audit R2-25): "if seed" / "if empty" are the SERVER's ────
# table.delete_if_seed and field.delete_if_empty carry their condition in the
# name, but only the client checked it (builder.run_inverse, proposalApply.js).
# An `applied` proposal stays applied, so months later -- the table full of real
# rows -- its token could still send the DELETE with that proposal's id, with
# force=true past the 48 h snapshot gate, as often as the table came back from
# the trash. Now the server reads the table / column itself, and each delete is
# taken once.
# T2468 (the maintainer 2026-12-19): and a token NEVER sends force=true, not even to undo
# a table that holds only its seed rows -- the undo waits for a fresh snapshot
# like any delete. `gate` = the route's snapshot check, run before the one use is
# taken, so "make a snapshot first" does not spend the undo.
_NO_FORCE = ("A connector token cannot use force=true to skip the snapshot check when it deletes "
             "something. Send the same request without force; deleting a table needs a snapshot from "
             "the last 48 hours (Settings > Snapshots). A person can also undo it in the panel.")


def _probe(current):
    from . import ai_proposals, proposal_inverse
    return proposal_inverse.BaserowProbe((current or {}).get("tenant_id"), ai_proposals._conn)


def _table_beyond_seed(current, table_id, inv, own=(), own_fields=()):
    """Why the table is no longer what the proposal created (a sentence), or None.
    T2519: `own` = ids of the records the SAME proposal created in it (its stored
    row.delete inverses, verified when it was reported applied) -- they go with the
    table; a record anybody edited since still stops the delete (rows_edited)."""
    p = _probe(current)
    rows = p.row_count_except(table_id, own) if own else p.row_count(table_id)
    seeded = int(inv.get("seeded") or 0)
    if rows > seeded:
        return "it has %d row(s) added since" % (rows - seeded)
    if p.rows_edited(table_id):
        return "its rows were edited since"
    born = inv.get("fields")
    if isinstance(born, list):
        added = set(p.field_ids(table_id)) - {int(f) for f in born} - set(own_fields)
        if added:
            return "it has %d field(s) added since" % len(added)
    return None


def _field_usage(current, table_id, field_id):
    from .router_rawdata_usage import usage_of
    return usage_of(int(table_id), int(field_id), current)


def guard_table_delete(current, table_id, force=False, gate=None):
    """DELETE /api/raw/tables/{id}. For a PAT: allow only as the undo of an
    applied proposal whose inverse deletes exactly this table -- and only while
    the table still holds nothing but what it was born with (T2456), once, and
    never with force (T2468). `gate()` raises when there is no fresh snapshot."""
    if not _pat(current):
        return
    if force:
        raise HTTPException(403, _NO_FORCE)
    row = _proposal_row(current)
    if _forward_high_risk(row, "table.delete", table_id):   # T2227: the locked high-risk op itself
        if gate:
            gate()
        return _consume(current, row, "hr:tabledel:%s" % table_id, 1)
    inv = _inverses(row, "table.delete_if_seed", tableId=table_id) \
        if row.get("status") in ("applied", "failed") else []
    if not inv:
        raise HTTPException(403, "A connector token deletes a table only when undoing an "
                                 "applied proposal that created it, or while applying an "
                                 "approved high-risk proposal that deletes exactly this table.")
    own = [int(d["rowId"]) for d in _inverses(row, "row.delete", tableId=table_id)
           if str(d.get("rowId") or "").isdigit()]
    # ... and the fields it added itself (their own inverses, and the way back of its links)
    own_fields = {int(d[k]) for d in _inverses(row, "field.delete_if_empty")
                  for k in ("fieldId", "relatedFieldId") if str(d.get(k) or "").isdigit()}
    why = _table_beyond_seed(current, table_id, inv[0], own, own_fields)
    if why:
        raise HTTPException(403, "This table is no longer only what the proposal created (%s), so a "
                                 "connector token cannot delete it. Delete it in Raw Data if it "
                                 "should go." % why)
    if gate:
        gate()
    _consume(current, row, "undo:table:%s" % table_id, 1)


def guard_field_delete(current, field_id, table_id=None, force=False):
    """DELETE /api/raw/tables/{t}/fields/{f}. For a PAT: allow only as the undo
    of an applied proposal whose inverse deletes exactly this field -- and only
    while the column is provably empty (T2456), once; force refused (T2468)."""
    if not _pat(current):
        return
    if force:
        raise HTTPException(403, _NO_FORCE)
    row = _proposal_row(current)
    if _forward_high_risk(row, "field.delete", None, field_id):   # T2227
        return _consume(current, row, "hr:fielddel:%s" % field_id, 1)
    inv = _inverses(row, "field.delete_if_empty", fieldId=field_id) \
        if row.get("status") in ("applied", "failed") else []
    if not inv:
        raise HTTPException(403, "A connector token deletes a field only when undoing an "
                                 "applied proposal that created it, or while applying an "
                                 "approved high-risk proposal that deletes exactly this field.")
    u = _field_usage(current, table_id if table_id is not None else inv[0].get("tableId"), field_id)
    if u.get("checkable") is not True or int(u.get("rows_with_value") or 0) > 0:
        raise HTTPException(403, "This field holds values now (or cannot be checked), so a connector "
                                 "token cannot delete it. Delete it in the field editor if it "
                                 "should go.")
    _consume(current, row, "undo:field:%s" % field_id, 1)


def guard_unlinked_page_delete(current, page_id):
    """DELETE /api/sidebar/unlinked-pages/{page}. For a PAT: allow only when the
    page belongs to the named proposal (page_ids, from validated ops) and that
    proposal is mid-apply or applied. This leg does not rely on inverse_ops."""
    if not _pat(current):
        return
    row = _proposal_row(current)
    if not _in_window(row):
        raise HTTPException(403, "A connector token deletes a page only while applying or "
                                 "undoing its proposal.")
    # T2438 (2b): page_ids also lists pages a proposal only EDITED (page.save), so
    # an ordinary edit used to let its token delete that page (draft + LIVE). Only
    # a page the proposal CREATED may go: the page.create op while applying (the
    # rollback), the stored page.delete_orphan inverse when undoing -- once each.
    pid = str(page_id)
    if row.get("status") == "applying":
        ok = any(str((op.get("target") or {}).get("pageId") or (op.get("target") or {}).get("page_id")) == pid
                 for op in _ops_of(row, "page.create"))
    else:
        ok = bool(_inverses(row, "page.delete_orphan", pageId=pid))
    if not ok:
        raise HTTPException(403, "A connector token deletes only a page its proposal created.")
    if row.get("status") != "applying":
        page_unchanged(current, pid, _inverses(row, "page.delete_orphan", pageId=pid))
    _consume(current, row, "pagedel:%s" % pid, 1)


def guard_field_update_body(current, body):
    """PATCH /api/raw/tables/{t}/fields/{f}. For a PAT: refuse the keys the
    proposal contract forbids for field.update (type rewrites every cell;
    primary re-points the table identity). Unconditional -- no legitimate PAT
    call, forward or inverse, carries them."""
    if not _pat(current):
        return
    if not isinstance(body, dict):
        return
    bad = [k for k in FIELD_UPDATE_FORBIDDEN_KEYS if k in body]
    if bad:
        raise HTTPException(422, "A connector token cannot change a field's %s; do it in Raw Data."
                                 % " or ".join(bad))


def _fm_changed_pairs(new_fields, old_fields):
    """{(field_key, setting)} that differ between two normalised envelopes'
    `fields` -- by VALUE, so an echoed-back envelope reads as unchanged."""
    changed = set()
    for fkey in set(new_fields) | set(old_fields):
        n = new_fields.get(fkey) or {}
        o = old_fields.get(fkey) or {}
        if not isinstance(n, dict) or not isinstance(o, dict):
            changed.add((fkey, "*"))
            continue
        for k in set(n) | set(o):
            if n.get(k) != o.get(k):
                changed.add((fkey, k))
    return changed


def refuse_human_only_keys(new_fields, old_fields):
    """T2473 (R2-41): whatever the proposal says and whoever owns the token, these
    settings change only from a person's session -- field meta has no draft."""
    from .field_meta_schema import HUMAN_ONLY_KEYS
    from .proposal_field_access import KEYS   # T2562: the role lists go through guard_field_meta_put
    held = sorted("%s.%s" % p for p in _fm_changed_pairs(new_fields, old_fields)
                  if p[1] in HUMAN_ONLY_KEYS and p[1] not in KEYS)
    if held:
        raise HTTPException(403, "A connector token may not change " + ", ".join(held)
                            + ". A person sets this in the panel.")


def guard_field_meta_put(current, table_id, new_fields, old_fields):
    """PUT /api/field-meta/{t} (T2116). For a PAT: allowed only while applying or
    undoing a proposal of this tenant that THIS token drives, and only for the
    settings that proposal's field_meta.save ops name on this table. The route is
    on a designer token's allowlist for field_meta.save alone; without this a
    token could rewrite any field's roleAccess / editRoles with a bare PUT --
    no proposal, no review, no row in ai_proposals.

    The allowed set comes from the STORED, validated ops (forward) -- the undo
    restores the same keys (proposal_inverse refuses any other), so one set
    covers both directions."""
    if not _pat(current):
        return
    row = _proposal_row(current)
    if not _in_window(row):
        raise HTTPException(403, "A connector token writes field settings only while applying or "
                                 "undoing its proposal.")
    from .proposal import _fid
    allowed = set()
    for op in ((row.get("proposal") or {}).get("ops") or []):
        t = op.get("target") or {}
        if op.get("kind") != "field_meta.save" or str(_target_table(op)) != str(table_id):
            continue
        fid = _fid(t.get("fieldId", t.get("field_id")))
        for k in (op.get("payload") or {}):
            allowed.add(("field_%s" % fid, k))
    changed = _fm_changed_pairs(new_fields, old_fields)
    extra = sorted("%s.%s" % p for p in changed - allowed)
    if extra:
        raise HTTPException(403, "A connector token may change only the field settings its proposal "
                                 "names; not: " + ", ".join(extra))
    if not changed:
        return
    # T2438 (2a): and only to the VALUES the proposal approved (forward) or the
    # values it stored to restore (undo); None = "the key is absent".
    patch = {"%s.%s" % (fk, k): (new_fields.get(fk) or {}).get(k) for fk, k in changed}
    fwd = []
    for op in _ops_of(row, "field_meta.save"):
        t = op.get("target") or {}
        if str(_target_table(op)) == str(table_id):
            fid = _fid(t.get("fieldId", t.get("field_id")))
            fwd.append({"field_%s.%s" % (fid, k): v for k, v in (op.get("payload") or {}).items()})
    inv = [{"field_%s.%s" % (_fid(d.get("fieldId")), k): v for k, v in (d.get("restore") or {}).items()}
           for d in _inverses(row, "field_meta.restore", tableId=table_id)]
    was = {"%s.%s" % (fk, k): (old_fields.get(fk) or {}).get(k) for fk, k in changed}
    from . import proposal_access as pa, proposal_field_access as pfa   # T2562
    if row.get("status") == "applying":
        pfa.before_values(current, row, table_id, patch, was)
    pfa.guard(current, row, table_id, patch, was, pa.page_link(row.get("id")))
    _bind_subset(current, row, "fm:%s" % table_id, patch, fwd, inv, before=lambda: was)
    if row.get("status") == "applying":
        pfa.way_back(row, table_id, patch, was)


def guard_table_access(current, table_id, roles):
    """PUT /api/table-access/{t} (T2562). For a PAT: only the list its driven proposal's
    table_access.save op names (applying, and only while the access is still what the
    person was shown), or a way back that opens nothing. Opening a table again is a
    person's click on the proposal's page."""
    if not _pat(current):
        return
    from . import proposal_access as pa
    row = _driven(current, "changes who sees a table")
    now = pa.roles_now((current or {}).get("tenant_id"), table_id)
    sent = {"roles": pa.canonical(roles)}
    ops = [op for op in _ops_of(row, pa.KIND) if str(_target_table(op)) == str(table_id)]
    fwd = [{"roles": pa.canonical((op.get("payload") or {}).get("roles"))} for op in ops]
    if row.get("status") == "applying":
        if sent in fwd:
            pa.refuse_switched_off(current, row)
        if sent in fwd and not _used(current, row, "fwd:access:%s:" % table_id) and \
                now != pa.canonical((ops[0].get("target") or {}).get("before")):
            raise HTTPException(409, "Who may see this table was changed after the proposal was made.")
    elif pa.opens(now, sent["roles"]):
        raise HTTPException(403, "Undoing this opens the table again, and that is done by a person on "
                                 "the proposal's page: " + pa.page_link(row.get("id")))
    inv = [{"roles": pa.canonical((d.get("restore") or {}).get("roles"))}
           for d in _inverses(row, pa.INVERSE, tableId=table_id)]
    _bind_subset(current, row, "access:%s" % table_id, sent, fwd, inv, before=lambda: {"roles": now})
    if sent not in fwd and {"roles": now} not in fwd and pa.opens(now, sent["roles"]):
        raise HTTPException(409, "Who may see this table was changed since; it is not put back.")


# ── T2147 (audit 2026-11-04, S-20): the BUILDING routes ──────────────────────
# Everything above guards what a token may DELETE and the two keys it may never
# PATCH. The routes that BUILD were on the allowlist with nothing behind them:
# POST /api/raw/tables, POST .../fields, PATCH a field outside type/primary
# (select_options included -- renaming or dropping an option rewrites what every
# row shows), POST /api/page-config/{id}, POST /api/sidebar/config/full and PUT
# record-layouts / record-forms. A designer token could rewrite the whole draft
# with bare calls -- no proposal, no review, no row in panel.ai_proposals -- and
# personal_tokens says each of those routes is there because "a Proposal op
# names" it.
#
# Same recognition as the inverses: the request must name a proposal of this
# tenant that THIS token drives (_proposal_row), the proposal must be mid-apply
# or applied, and its STORED, validated ops must carry an op of the matching
# kind on the object being written. Forward and inverse write the same object,
# so one set of ops covers both directions -- except the two CREATES, whose
# inverse is a guarded DELETE: a create is allowed only while `applying`.
#
# Until T2456 (Gemini re-audit R2-26) the two creates were neither counted nor
# bound: a proposal with one table.create let its token call POST /api/raw/tables
# any number of times while it was `applying`, with any name, any base, any
# fields -- and one field.create on a table let it add any field there. Now a
# create passes only with exactly the payload of a table.create / field.create
# op of the proposal (the executors send op.payload as is), once per such op.

def _driven(current, what):
    """The proposal a PAT's building write must belong to, or 403."""
    row = _proposal_row(current)
    if not _in_window(row):
        raise HTTPException(403, "A connector token %s only while applying or undoing its "
                                 "proposal." % what)
    return row


def _ops_of(row, *kinds):
    return [op for op in ((row.get("proposal") or {}).get("ops") or [])
            if isinstance(op, dict) and op.get("kind") in kinds]


def _target_table(op):
    from .proposal import _tid
    return _tid(op.get("target") or {})


def _bind_create(current, row, obj, body, payloads):
    """A create: `body` is exactly one of `payloads`, as often as it is listed."""
    h = _digest(body)
    n = sum(1 for p in payloads if _digest(p) == h)
    if not n:
        raise HTTPException(403, "A connector token creates only what its approved proposal "
                                 "says; this does not match it.")
    _consume(current, row, "fwd:%s:%s" % (obj, h), n)


def guard_table_create(current, body=None):
    """POST /api/raw/tables. For a PAT: only while APPLYING a proposal that
    carries a table.create op (the undo of a create is a DELETE, guarded above),
    with exactly that op's payload, once per op (T2456). A caller that hands in
    no body (the template route) has nothing an op could equal: refused."""
    if not _pat(current):
        return
    row = _driven(current, "creates a table")
    ops = _ops_of(row, "table.create")
    if row.get("status") != "applying" or not ops:
        raise HTTPException(403, "A connector token creates a table only while applying a "
                                 "proposal that says so.")
    _bind_create(current, row, "tablecreate", body, [op.get("payload") for op in ops])


def guard_field_create(current, table_id, body=None):
    """POST /api/raw/tables/{t}/fields. For a PAT: only while APPLYING a
    proposal with a field.create op on this table, with exactly that op's
    payload, once per op (T2456)."""
    if not _pat(current):
        return
    row = _driven(current, "creates a field")
    ops = [op for op in _ops_of(row, "field.create") if str(_target_table(op)) == str(table_id)]
    if row.get("status") != "applying" or not ops:
        raise HTTPException(403, "A connector token creates a field only while applying a "
                                 "proposal that names this table.")
    _bind_create(current, row, "fieldcreate:%s" % table_id, body, [op.get("payload") for op in ops])


def guard_field_update(current, table_id, field_id, body, before=None):
    """PATCH /api/raw/tables/{t}/fields/{f}. For a PAT: the forbidden keys first
    (guard_field_update_body, unconditional), then the binding -- a field.update
    op of the driven proposal on this field, and no key that op does not name.
    The undo restores the same keys, so the one set covers both directions.
    `before()` -> the field as Baserow holds it now (T2456: what a rollback or an
    undo may write back)."""
    if _pat(current) and isinstance(body, dict) and "type" in body and _proposal_id():
        # T2227: the one PAT call that may carry `type` -- the field.type_change op of
        # a locked, approved high-risk proposal on THIS field, with nothing in the
        # body that op does not carry (the executor sends the op's payload as is).
        row = _proposal_row(current)
        op = _forward_high_risk(row, "field.type_change", table_id, field_id)
        pl = (op or {}).get("payload") or {}
        # T2438 (2c): the VALUES too -- an approved text->number must not travel
        # as {"type": "boolean"}; and once.
        if op and set(body) <= set(pl) and all(_canon(body[k]) == _canon(pl[k]) for k in body):
            _consume(current, row, "hr:field:%s" % field_id, 1)
            return
    guard_field_update_body(current, body)
    if not _pat(current):
        return
    from .proposal import _fid
    row = _driven(current, "changes a field")
    allowed = None
    for op in _ops_of(row, "field.update"):
        t = op.get("target") or {}
        if str(_target_table(op)) == str(table_id) and \
                str(_fid(t.get("fieldId", t.get("field_id")))) == str(field_id):
            allowed = (allowed or set()) | set((op.get("payload") or {}))
    if allowed is None:
        raise HTTPException(403, "A connector token changes a field only through a proposal "
                                 "that names it.")
    extra = sorted(k for k in (body or {}) if k not in allowed) if isinstance(body, dict) else []
    if extra:
        raise HTTPException(403, "A connector token may change only what its proposal names "
                                 "on this field; not: " + ", ".join(extra))
    # T2438 (2a/2c): and only to the approved VALUES (forward) or the stored
    # restore (undo), once. select_options is bound by the NAMES of the options: the
    # connector re-resolves ids and colours against the live field at apply and undo
    # time (builder.select_plan), so those cannot be known in advance.
    def vals(m):
        return {k: _option_names(v) if k == "select_options" else v for k, v in (m or {}).items()}
    fwd = []
    for op in _ops_of(row, "field.update"):
        t = op.get("target") or {}
        if str(_target_table(op)) == str(table_id) and \
                str(_fid(t.get("fieldId", t.get("field_id")))) == str(field_id):
            fwd.append(vals(op.get("payload")))
    inv = [vals(d.get("restore")) for d in _inverses(row, "field.patch", tableId=table_id)
           if str(_fid(d.get("fieldId"))) == str(field_id)]
    sent = vals(body if isinstance(body, dict) else {})

    def was():
        cur = before() if before else {}
        return vals({k: cur[k] for k in sent if isinstance(cur, dict) and k in cur})
    _bind_subset(current, row, "field:%s:%s" % (table_id, field_id), sent, fwd, inv, before=was)


def _option_names(options):
    """The names in a select_options list, sorted; what is not a list stays as it is."""
    if not isinstance(options, list):
        return options
    return sorted(str((o.get("value") if isinstance(o, dict) else o) or "").strip() for o in options)


def _as_stored_page(body):
    """The page body as save_page_config will store it: the GET stamps file
    tokens and `_missing` onto what a client then sends back, the save drops
    both -- and the server's `before` (draft_for_restore) never had them."""
    if not isinstance(body, dict):
        return body
    import copy
    out = copy.deepcopy(_strip(body))
    from .file_tokens import strip_config_tokens
    strip_config_tokens(out)
    out.pop("_missing", None)
    return out


def guard_page_save(current, page_id, body=None):
    """POST /api/page-config/{page}. For a PAT: the page must be one the driven
    proposal writes (page_ids, from the validated ops), and the body exactly the
    op's payload (applying) or the stored page.restore `before` (undo) -- T2438."""
    if not _pat(current):
        return
    row = _driven(current, "saves a page")
    pid = str(page_id)
    if pid not in [str(p) for p in (row.get("page_ids") or [])]:
        raise HTTPException(403, "This page is not part of that proposal.")
    fwd = [op.get("payload") for op in _ops_of(row, "page.save", "page.create")
           if str((op.get("target") or {}).get("pageId") or (op.get("target") or {}).get("page_id")) == pid]
    inv = [_strip(d.get("before")) for d in _inverses(row, "page.restore", pageId=pid)]
    _bind(current, row, "page:%s" % pid, _strip(body), fwd, inv,
          before_key="page:%s" % pid, rb_body=_as_stored_page(body))


def guard_sidebar_save(current, queue=None, body=None, stored=None):
    """POST /api/sidebar/config/full. For a PAT: the driven proposal must carry
    a sidebar.save op -- or a page.delete (T2228), whose executor saves the menu
    without the page. `queue` = the body's deletePagesOnPublish: from a token only
    the pages that proposal's page.delete ops name (a sidebar.save cannot queue
    any), so no token can schedule another page for the owner's next Publish.
    `stored()` = the draft menu as it is now."""
    if not _pat(current):
        return
    row = _driven(current, "saves the menu")
    if not _ops_of(row, "sidebar.save", "page.delete"):
        raise HTTPException(403, "A connector token saves the menu only through a proposal "
                                 "that changes it.")
    allowed = {str((op.get("target") or {}).get("pageId") or (op.get("target") or {}).get("page_id") or "")
               for op in _ops_of(row, "page.delete")}
    extra = sorted(str(p) for p in (queue or []) if str(p) not in allowed)
    if extra:
        raise HTTPException(403, "A connector token queues for deletion only the pages its proposal "
                                 "deletes; not: " + ", ".join(extra))
    # T2438 (2a): the menu itself -- the sidebar.save payload (applying) or a
    # stored menu restore (undo). A page.delete's menu is the live draft minus
    # that page, so it cannot be known in advance: bound by its queue above and
    # taken once per page.delete op. T2681: that menu is computed here.
    if row.get("status") == "applying" and queue and set(map(str, queue)) <= allowed:
        was = stored() if stored else None
        if not isinstance(was, dict) or not isinstance(body, dict) or \
                _canon(menu_of(body)) != _canon(menu_of(was, set(map(str, queue)))):
            raise HTTPException(403, "A connector token that deletes a page saves the menu as it is, "
                                     "without that page and with no other change.")
        _consume(current, row, "fwd:sidebar:del:%s" % ",".join(sorted(map(str, queue))),
                 sum(1 for p in allowed if p in set(map(str, queue))))
        return
    fwd = [op.get("payload") for op in _ops_of(row, "sidebar.save")]
    inv = [_strip(d.get("before")) for d in
           _inverses(row, "sidebar.restore") + _inverses(row, "page.restore_menu")]
    _bind(current, row, "sidebar", _strip(body), fwd, inv, before_key="sidebar")


def _guard_table_config(current, table_id, kind, what, resource, body):
    if not _pat(current):
        return
    row = _driven(current, "saves %s" % what)
    ops = [op for op in _ops_of(row, kind) if str(_target_table(op)) == str(table_id)]
    if not ops:
        raise HTTPException(403, "A connector token saves %s only through a proposal that "
                                 "names this table." % what)
    # T2438 (2a): exactly the op's payload (applying) or the stored before (undo).
    inv = [_strip(d.get("before")) for d in
           _inverses(row, "collection.restore", resource=resource, tableId=table_id)]
    _bind(current, row, "%s:%s" % (resource, table_id), _strip(body),
          [op.get("payload") for op in ops], inv,
          before_key="coll:%s:%s" % (resource, _target_table(ops[0])))


def guard_record_layout_put(current, table_id, body=None):
    """PUT /api/record-layouts/{t}."""
    _guard_table_config(current, table_id, "record_layout.save", "record cards",
                        "record-layouts", body)


def guard_record_form_put(current, table_id, body=None):
    """PUT /api/record-forms/{t}."""
    _guard_table_config(current, table_id, "record_form.save", "record forms",
                        "record-forms", body)


# ── T2227 (the maintainer 2026-11-14): the HIGH-RISK routes of an owner's connector ────
# router_ai_builder lets a token take `applying` of a high-risk proposal only for
# a workspace OWNER with both tenant switches on (high_risk_ops +
# high_risk_connector), after confirm_destructive and the typed name, and the
# backup is stored under that lock before the client runs anything. The routes
# the op runs (DELETE a field / table, PATCH a type, the relational converter)
# and the routes its undo runs (Baserow trash restore of a field / table) are on
# a designer token's allowlist for that and nothing else, so each is bound HERE:
#   forward -- the request names the proposal, it is `applying`, risk `high`,
#              and its (single, validated) op of that kind acts on exactly this
#              object. A high-risk op travels alone (proposal rule 1), so "the
#              lock" and "this object" are the same statement.
#   undo    -- the proposal is `applied` and its stored inverse_ops (checked
#              against the forward op by proposal_inverse, T2097) restore exactly
#              this object; or it is still `applying` and the forward op names it
#              (the rollback of a delete that has just run).
# NOT bound here, because NOT reachable: the undo of a type change writes the
# backed-up values through bulk-patch, a data route no token reaches -- the
# connector refuses that undo and points at the review page.

def _forward_high_risk(row, kind, table_id, field_id=None):
    """The `kind` op of a LOCKED high-risk proposal acting on this table (None =
    any) and field (None = table-level), or None."""
    if row.get("status") != "applying" or row.get("risk") != "high":
        return None
    from .proposal import _fid
    for op in _ops_of(row, kind):
        t = op.get("target") or {}
        if table_id is not None and str(_target_table(op)) != str(table_id):
            continue
        if field_id is not None and str(_fid(t.get("fieldId", t.get("field_id")))) != str(field_id):
            continue
        # T2434: `applying` is set BEFORE _backup_under_lock has exported the
        # data (router_ai_builder), so the status alone let a parallel DELETE
        # drop the table/field in the seconds before its backup existed. The
        # destructive call waits for the stored backup; until then: retry.
        if not row.get("backup"):
            raise HTTPException(409, "The backup of this proposal is still being made; "
                                     "nothing was changed. Try again in a moment.")
        return op
    return None


def guard_field_convert(current, table_id, field_id, body=None):
    """POST /api/raw/tables/{t}/fields/{f}/convert-relational-to-select. For a PAT:
    only as the field.type_change op of a locked high-risk proposal on this field
    (router_ai_builder._route_type_change re-points it here for link/lookup),
    with exactly that op's body -- target_type included (T2438 2c) -- once."""
    if not _pat(current):
        return
    row = _proposal_row(current)
    op = _forward_high_risk(row, "field.type_change", table_id, field_id)
    if not op:
        raise HTTPException(403, "A connector token converts a field only while applying an "
                                 "approved high-risk proposal that changes exactly this field.")
    pl = op.get("payload") or {}
    b = body if isinstance(body, dict) else {}
    if "target_type" not in b or not set(b) <= set(pl) or \
            any(_canon(b[k]) != _canon(pl[k]) for k in b):
        raise HTTPException(403, "A connector token converts a field only to exactly what the "
                                 "approved proposal says.")
    _consume(current, row, "hr:field:%s" % field_id, 1)


def guard_field_restore(current, table_id, field_id):
    """POST /api/raw/tables/{t}/fields/{f}/restore. For a PAT: only as the undo
    (field.restore_trashed) of its proposal's field delete, or its rollback."""
    if not _pat(current):
        return
    row = _proposal_row(current)
    if _inverse_has(row, "field.restore_trashed", "fieldId", field_id):
        return
    if _forward_high_risk(row, "field.delete", None, field_id):
        return
    raise HTTPException(403, "A connector token restores a field only when undoing the "
                             "proposal that deleted it.")


def guard_table_restore(current, table_id):
    """POST /api/raw/tables/{t}/restore. For a PAT: only as the undo
    (table.restore_trashed) of its proposal's table delete, or its rollback."""
    if not _pat(current):
        return
    row = _proposal_row(current)
    if _inverse_has(row, "table.restore_trashed", "tableId", table_id):
        return
    if _forward_high_risk(row, "table.delete", table_id):
        return
    raise HTTPException(403, "A connector token restores a table only when undoing the "
                             "proposal that deleted it.")
