# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/ai_proposals.py -- T2072 (AI Builder D): where a proposal LIVES between
# "the model proposed it" and "a human applied / rejected / undid it".
#
# One table, panel.ai_proposals, shared by every producer and every reviewer:
#   * the MCP connector (D) writes rows through POST /api/ai-builder/proposals
#     with the user's PAT (scope designer) and moves them through the states;
#   * the panel review (E, T2073) reads, applies through the browser and moves
#     them through the SAME states;
#   * the in-panel assistant (G, T2075) will write rows the same way.
#
# WHAT THIS MODULE IS NOT: an executor. The invariant of T1754 holds -- no op is
# ever run here. The server stores the proposal it VALIDATED (proposal.py
# validate_proposal_semantic), and the CLIENT (browser or connector process)
# runs the ops over the routes a human clicks, with that human's credential,
# then reports back the inverse it produced. A server that executed its own
# stored ops would be the private write path the invariant forbids.
#
# STATE MACHINE (the only transitions; each is a compare-and-set in SQL, so the
# panel and a connector racing on one proposal cannot both apply it):
#
#   proposed --applying--> applying --applied--> applied --undone--> undone
#      |                       |
#      +--rejected--> rejected +--failed--> failed      (something is, or MAY be, still applied)
#      |                       +--proposed--> proposed  (nothing ran; retry)
#      +--superseded--> superseded   T2247: replaced by a newer proposal (proposal_supersede.py);
#                                    terminal, from `proposed` only, carries `superseded_by`
#
#   failed --undone-->   undone     only with stored inverse_ops (T2146), or taken back by
#                        the person who applied it, in the same tab (T2576: taken_back)
#   failed --applying--> applying   only with NOTHING recorded: no inverse_ops, no backup (T2146)
#
# `applying` is the LOCK. A client that does not take it first cannot report
# `applied`, so "two clicks, two applies" ends as one apply and one 409.
#
# T2146 -- `failed` IS NOT "NOTHING HAPPENED". Until 2026-11 a failed apply stored
# only its error: the inverses the client reported with it were thrown away, and
# a timeout on the client's side was worded "nothing was changed" while the
# server had finished the write (measured: prp_9affa06a1271, 4 of 8 ops saved).
# Now `failed` carries the inverse_ops of every step that is STILL in the data
# (checked by the same check_against as `applied`), the review page offers Undo
# on it, and a second apply is refused while anything of the first is recorded:
#   * inverse_ops present -> applying again would repeat those steps;
#   * backup present      -> applying again would REPLACE the backup, and if the
#     destructive op did run, replace it with the values AFTER the damage.
#
# T2146 -- THE LOCK HAS AN AGE. A tab closed mid-apply left its row `applying`
# for ever: no client could move it, `dependents()` counted it and blocked the
# parent's undo, the page said "Being applied -- nothing to do here". A row that
# has sat in `applying` longer than APPLYING_STALE_MINUTES is STALE: reads carry
# `stale: true`, dependents() no longer counts it, and a designer may RELEASE it
# (-> failed, with an error that says some steps may have run). One that nobody uses
# for an hour ends by itself (T2676, proposal_run.end_idle).
#
# T2146 -- ONE STRUCTURE APPLY PER TENANT. The lock above is per proposal; two
# different proposals applied at once both PATCH fields, and Baserow answers
# 409 ERROR_FAILED_TO_LOCK_FIELD_DUE_TO_CONFLICT to one of them while a user's
# read times out (GlitchTip #301-#303, 2026-11-03). A proposal with a table.* or
# field.* op therefore takes `applying` only while no other such proposal of
# the tenant holds it (stale ones excepted); the refusal names the one running.
# Record-only proposals (row.*) are not serialized -- a worker's one-cell change
# must not wait for a designer's build.
#
# INVERSE OPS ARE DATA, not closures: the connector is Python, the panel is
# JavaScript, and the panel's undo has to work for a proposal a connector applied
# (the reverse is refused: a token drives only its OWN proposals, T2098). Format (DOCS_backend.md "AI Builder D"):
#   {kind:'row.delete', tableId, rowId}
#   {kind:'row.patch', tableId, rowId, restore}
#   {kind:'table.delete_if_seed', tableId, seeded, name, fields}   fields: T2102, set by the server
#   {kind:'field.delete_if_empty', tableId, fieldId, name, type}
#   {kind:'field.patch', tableId, fieldId, restore}
#   {kind:'page.delete_orphan', pageId, rev}
#   {kind:'page.restore', pageId, before, rev}
#   {kind:'sidebar.restore', before, rev}
#   {kind:'collection.restore', resource, tableId, before, rev}
#   {kind:'field.restore_type', tableId, fieldId, before, afterType, proposalId}   T2113
#   {kind:'field.restore_trashed', tableId, fieldId, name, type}                   T2113
#   {kind:'table.restore_trashed', tableId, name}                                  T2113
#   {kind:'field_meta.restore', tableId, fieldId, restore}                          T2116
#   {kind:'table_access.restore', tableId, restore: {roles}, applied: {roles}}      T2562
#   {kind:'page.restore_menu', pageId, before, rev}                                 T2228
# executed newest-first, each conditional exactly as in state/proposalApply.js.
#
# T2113 (high-risk ops): a high-risk proposal that takes `applying` also gets a
# BACKUP (ai_backup.make, attached by store_backup once the lock is held -- T2146;
# a backup that cannot be made hands the lock back) in the `backup` column -- the
# field's values / the table's rows as the server read them one moment before the
# client runs the destructive op, plus the id of the tenant snapshot taken for a
# table delete. The backup is READ by the undo (values written back after the type
# is restored) and downloadable from the review page. It lives as long as the row
# (PURGE_AFTER_MONTHS); the Baserow trash the deletes rely on lives 72 h.
#
# RETENTION: as panel.audit_log (T1146) -- rows older than PURGE_AFTER_MONTHS are
# dropped; the record of WHAT changed lives on in audit_log either way.

import json
import secrets
import threading
from datetime import datetime, timedelta, timezone

from .observability.swallow import swallow
from .pg import pg_connect

TABLE = "panel.ai_proposals"
STATUSES = ("proposed", "applying", "applied", "undone", "rejected", "failed", "superseded")
SOURCES = ("mcp", "panel", "assistant")
PURGE_AFTER_MONTHS = 12
# T2146: how long a row may sit in `applying` before it reads as stale. The
# slowest legitimate apply measured is ~2 min (41 field writes); one schema op
# may take 150 s on the client's own ceiling. Ten minutes without a report is a
# closed tab far more often than a slow one -- and Release is a person's call.
APPLYING_STALE_MINUTES = 10
# T2476 (R2-43): how long a person's approval of a high-risk proposal stays good for
# the connector that asked. Long enough to go back to the chat and say "go on";
# short enough that an approval nobody used is not lying around tomorrow.
APPROVAL_MINUTES = 15
# GET /proposals?status=attention -- the rows somebody has to look at.
ATTENTION = "attention"
ATTENTION_STATUSES = ("applying", "failed")

# from -> allowed targets. Anything else is a 409. The two moves out of `failed`
# carry a condition each (see _GUARD), checked inside the compare-and-set.
TRANSITIONS = {
    "proposed": ("applying", "rejected", "superseded"),   # superseded: T2247
    "applying": ("applied", "failed", "proposed"),
    "applied":  ("undone", "failed"),   # failed: T2102 cascade only (its objects were removed by another undo)
    "undone":   (),
    "rejected": (),
    "superseded": (),   # T2247: terminal
    "failed":   ("applying", "undone"),   # T2146
}

_HAS_INVERSE = "(inverse_ops IS NOT NULL AND inverse_ops <> '[]'::jsonb)"
# to -> SQL the row must also satisfy when it comes FROM `failed` (T2146).
_GUARD = {
    "applying": "(status <> 'failed' OR (backup IS NULL AND NOT %s))" % _HAS_INVERSE,
    "undone": "(status <> 'failed' OR %s)" % _HAS_INVERSE,
}

# T2576: a step with no inverse as data (template, automation) can be taken back only by the
# tab that ran it. That tab says so (taken_back), and it counts for ONE case: the row failed,
# nothing is recorded on it, and the person saying so is the one who reported the failure.
_TAKEN_BACK = "(status <> 'failed' OR %s OR (backup IS NULL AND status_by=%%s))" % _HAS_INVERSE

INVERSE_KINDS = ("row.delete", "row.patch", "row.patch_many", "row.move_back", "row.restore", "table.delete_if_seed", "field.delete_if_empty",
                 "field.patch", "page.delete_orphan", "page.restore", "sidebar.restore",
                 "collection.restore",
                 "field.restore_type", "field.restore_trashed", "table.restore_trashed",
                 "field_meta.restore", "page.restore_menu", "table_access.restore",   # T2228
                 "comment.delete", "comment.set_resolved")   # T2578
_MAX_INVERSE_BYTES = 2 * 1024 * 1024

_ddl_lock = threading.Lock()
_DDL_DONE = False


class TransitionError(Exception):
    """The proposal is not in a state that allows this move (-> 409)."""


def _ensure(cur):
    global _DDL_DONE
    if _DDL_DONE:
        return
    with _ddl_lock:
        if _DDL_DONE:
            return
        cur.execute("CREATE SCHEMA IF NOT EXISTS panel")
        cur.execute(
            f"CREATE TABLE IF NOT EXISTS {TABLE} ("
            "  id            TEXT        PRIMARY KEY,"
            "  tenant_id     TEXT        NOT NULL,"
            "  token_id      TEXT,"
            "  source        TEXT        NOT NULL,"
            "  instance      TEXT,"
            "  created_by    TEXT,"
            "  created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),"
            "  summary       TEXT,"
            "  risk          TEXT        NOT NULL DEFAULT 'low',"
            "  proposal      JSONB       NOT NULL,"
            "  dropped       JSONB       NOT NULL DEFAULT '[]'::jsonb,"
            "  page_ids      JSONB       NOT NULL DEFAULT '[]'::jsonb,"
            "  ops_count     INTEGER     NOT NULL DEFAULT 0,"
            "  prompt_hash   TEXT,"
            "  status        TEXT        NOT NULL DEFAULT 'proposed',"
            "  status_by     TEXT,"
            "  status_at     TIMESTAMPTZ NOT NULL DEFAULT now(),"
            "  inverse_ops   JSONB,"
            "  error         TEXT,"
            "  reject_reason TEXT)")
        # T2097: highest table/field/row ids at the `applying` lock (proposal_inverse).
        cur.execute(f"ALTER TABLE {TABLE} ADD COLUMN IF NOT EXISTS id_floor JSONB")
        # T2113: the server-made backup of a high-risk proposal (ai_backup.make).
        cur.execute(f"ALTER TABLE {TABLE} ADD COLUMN IF NOT EXISTS backup JSONB")
        # T2247: the proposals that replaced a `superseded` one (ids; may be empty).
        cur.execute(f"ALTER TABLE {TABLE} ADD COLUMN IF NOT EXISTS superseded_by JSONB")
        # T2248: the facts of each op gathered at propose time (proposal_describe.gather).
        cur.execute(f"ALTER TABLE {TABLE} ADD COLUMN IF NOT EXISTS description JSONB")
        # T2476 (R2-43): a PERSON's approval for the connector: {by, at, expires_at, name, used_at}.
        cur.execute(f"ALTER TABLE {TABLE} ADD COLUMN IF NOT EXISTS approval JSONB")
        cur.execute(f"ALTER TABLE {TABLE} ADD COLUMN IF NOT EXISTS made JSONB")   # T2676, proposal_run
        cur.execute(f"CREATE INDEX IF NOT EXISTS ai_proposals_tenant_idx "
                    f"ON {TABLE} (tenant_id, created_at DESC)")
        cur.execute(f"CREATE INDEX IF NOT EXISTS ai_proposals_token_idx "
                    f"ON {TABLE} (token_id, status_at DESC)")
        _DDL_DONE = True


def _conn():
    return pg_connect(connect_timeout=6)


def new_id():
    return "prp_" + secrets.token_hex(6)


def page_ids_of(proposal):
    """pageIds a proposal writes (page.save / page.create), in op order, unique."""
    out = []
    for op in (proposal or {}).get("ops") or []:
        if op.get("kind") in ("page.save", "page.create"):
            t = op.get("target") or {}
            pid = str(t.get("pageId") or t.get("page_id") or "").strip()
            if pid and pid not in out:
                out.append(pid)
    return out


def validate_inverse_ops(inv):
    """A list of inverse descriptors in the documented shape, or ValueError.
    Checked on the way IN, because the other client has to be able to run it."""
    if not isinstance(inv, list):
        raise ValueError("inverse_ops must be a list")
    if len(json.dumps(inv, default=str)) > _MAX_INVERSE_BYTES:
        raise ValueError("inverse_ops larger than 2 MB")
    for i, d in enumerate(inv):
        if not isinstance(d, dict) or d.get("kind") not in INVERSE_KINDS:
            raise ValueError("inverse_ops[%d]: kind must be one of %s"
                             % (i, ", ".join(INVERSE_KINDS)))
    return inv


def create(*, tenant_id, proposal, source, created_by, token_id=None, instance=None,
           dropped=None, supersedes=None, description=None):
    """Store an already-VALIDATED proposal as `proposed`. Returns the row dict.
    T2247: in the same transaction, close the older proposals this one replaces --
    the ids in `supersedes` (the author's own only) and, for a token, every older
    waiting proposal it fully covers (proposal_supersede.close_on_create). The row
    then carries `superseded` and `notSuperseded`."""
    if source not in SOURCES:
        raise ValueError("source must be one of %s" % ", ".join(SOURCES))
    pid = new_id()
    origin = proposal.get("origin") or {}
    stored = dict(proposal, id=pid)
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure(cur)
            cur.execute(
                f"INSERT INTO {TABLE} (id, tenant_id, token_id, source, instance, created_by,"
                " summary, risk, proposal, dropped, page_ids, ops_count, prompt_hash, description)"
                " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s::jsonb,%s,%s,%s::jsonb)",
                (pid, tenant_id, token_id, source, (instance or origin.get("instance") or None),
                 created_by, (proposal.get("summary") or "")[:2000], proposal.get("risk") or "low",
                 json.dumps(stored, default=str), json.dumps(dropped or []),
                 json.dumps(page_ids_of(proposal)), len(proposal.get("ops") or []),
                 origin.get("promptHash"),
                 json.dumps(description, default=str) if description is not None else None))
            from . import proposal_supersede
            closed = proposal_supersede.close_on_create(
                cur, tenant_id=tenant_id, new_id=pid, proposal=stored, token_id=token_id,
                created_by=created_by, explicit=supersedes or ())
    finally:
        conn.close()
    return dict(get(tenant_id, pid) or {"id": pid}, **closed)


_LIST_COLS = ("id", "source", "token_id", "instance", "created_by", "created_at", "summary",
              "risk", "status", "status_at", "status_by", "reject_reason", "ops_count",
              "page_ids", "error", "superseded_by")
_FULL_COLS = _LIST_COLS + ("tenant_id", "proposal", "dropped", "prompt_hash", "inverse_ops", "backup",
                           "description",   # T2248: stored FACTS; the routes turn them into sentences
                           "approval")      # T2476: a person's approval for the connector


def is_stale(status, status_at, now=None):
    """T2146: has this row sat in `applying` longer than APPLYING_STALE_MINUTES?
    `status_at` is the timestamptz the driver returned (aware) or None."""
    if status != "applying" or status_at is None:
        return False
    now = now or datetime.now(timezone.utc)
    if status_at.tzinfo is None:
        status_at = status_at.replace(tzinfo=timezone.utc)
    return now - status_at > timedelta(minutes=APPLYING_STALE_MINUTES)


def schema_ops(proposal):
    """Does the proposal write Baserow STRUCTURE (a table.* or field.* op)? Those
    are the applies that must not overlap in one tenant (T2146). field_meta.* is
    the panel's own JSON and takes no Baserow field lock."""
    return any(str(op.get("kind") or "").startswith(("table.", "field."))
               for op in (proposal or {}).get("ops") or [] if isinstance(op, dict))


def _row(cols, r):
    d = dict(zip(cols, r))
    if "status" in d and "status_at" in d:
        d["stale"] = is_stale(d.get("status"), d.get("status_at"))
    for k in ("created_at", "status_at"):
        if d.get(k) is not None:
            d[k] = d[k].isoformat()
    # T2113: the full backup can be megabytes; the row carries its SUMMARY and
    # GET .../backup serves the whole thing.
    if "backup" in d:
        from . import ai_backup
        d["backup"] = ai_backup.summary(d.get("backup"))
    return d


def backup_of(tenant_id, pid):
    """The whole stored backup of one proposal (values included), or None."""
    conn = _conn()
    try:
        with conn.cursor() as cur:
            _ensure(cur)
            cur.execute(f"SELECT backup FROM {TABLE} WHERE id=%s AND tenant_id=%s", (pid, tenant_id))
            r = cur.fetchone()
            return r[0] if r else None
    finally:
        conn.close()


def get(tenant_id, pid):
    """The full row, or None. Tenant-scoped: another tenant's id reads as absent."""
    conn = _conn()
    try:
        with conn.cursor() as cur:
            _ensure(cur)
            cur.execute(f"SELECT {', '.join(_FULL_COLS)} FROM {TABLE} "
                        "WHERE id=%s AND tenant_id=%s", (pid, tenant_id))
            r = cur.fetchone()
            return _row(_FULL_COLS, r) if r else None
    finally:
        conn.close()


def list_for(tenant_id, status=None, source=None, token_id=None, limit=50):
    where, args = ["tenant_id=%s"], [tenant_id]
    if status == ATTENTION:
        # T2146: what nobody could find before -- a lock that was never handed
        # back and an apply that ended half-way. Until now only "All" showed them.
        where.append("status = ANY(%s)")
        args.append(list(ATTENTION_STATUSES))
    elif status:
        where.append("status=%s")
        args.append(status)
    if source:
        where.append("source=%s")
        args.append(source)
    if token_id:
        where.append("token_id=%s")
        args.append(token_id)
    args.append(max(1, min(int(limit or 50), 200)))
    conn = _conn()
    try:
        with conn.cursor() as cur:
            _ensure(cur)
            cur.execute(f"SELECT {', '.join(_LIST_COLS)} FROM {TABLE} WHERE "
                        + " AND ".join(where) + " ORDER BY created_at DESC LIMIT %s", args)
            return [_row(_LIST_COLS, r) for r in cur.fetchall()]
    finally:
        conn.close()


def proposed_with_ops(tenant_id, limit=200):
    """T2259: every waiting row WITH its proposal (the ops), newest first -- what
    proposal_freshness.sweep assesses."""
    cols = ("id", "status", "proposal")
    conn = _conn()
    try:
        with conn.cursor() as cur:
            _ensure(cur)
            cur.execute(f"SELECT id, status, proposal FROM {TABLE} WHERE tenant_id=%s AND status='proposed' "
                        "ORDER BY created_at DESC LIMIT %s", (tenant_id, max(1, min(int(limit), 500))))
            return [dict(zip(cols, r)) for r in cur.fetchall()]
    finally:
        conn.close()


def last_applied(tenant_id, token_id):
    """The newest `applied` proposal this token applied -- what edablo_undo takes back."""
    conn = _conn()
    try:
        with conn.cursor() as cur:
            _ensure(cur)
            cur.execute(f"SELECT id FROM {TABLE} WHERE tenant_id=%s AND token_id=%s "
                        "AND status='applied' ORDER BY status_at DESC LIMIT 1",
                        (tenant_id, token_id))
            r = cur.fetchone()
    finally:
        conn.close()
    return get(tenant_id, r[0]) if r else None


FOREIGN_TOKEN_MSG = ("This proposal belongs to another connector (or to the panel); only the "
                     "connector that made it, or a designer in the panel, may move it: ")


def token_may_drive(row, token_id):
    """T2098: may this principal move `row` through the state machine (or run its
    inverses)? A cookie session (token_id None) is a human in the panel -- any
    designer reviews any proposal (T2073). A connector token drives ONLY the
    proposals it created: a panel/assistant row carries no token_id, so no token
    drives it. Before this, only last_applied was token-scoped and an explicit
    proposal_id let token B apply, reject or undo token A's work."""
    return not token_id or (row or {}).get("token_id") == token_id


def created_objects(inverse_ops):
    """What a proposal CREATED, read from its stored inverses: the tables, fields
    and pages whose inverse is a delete. {"tables": {ids}, "fields": {ids}, "pages": {ids}}."""
    out = {"tables": set(), "fields": set(), "pages": set()}
    for inv in inverse_ops or []:
        k = (inv or {}).get("kind")
        if k == "table.delete_if_seed" and inv.get("tableId") is not None:
            out["tables"].add(str(inv["tableId"]))
        elif k == "field.delete_if_empty" and inv.get("fieldId") is not None:
            out["fields"].add(str(inv["fieldId"]).replace("field_", ""))
        elif k == "page.delete_orphan" and inv.get("pageId"):
            out["pages"].add(str(inv["pageId"]))
    return out


def targets_of(proposal):
    """The tables, fields and pages a proposal's ops TOUCH (target.tableId /
    fieldId / pageId), same shape as created_objects."""
    out = {"tables": set(), "fields": set(), "pages": set()}
    for op in (proposal or {}).get("ops") or []:
        t = op.get("target") or {}
        tid = t.get("tableId", t.get("table_id"))
        fid = t.get("fieldId", t.get("field_id"))
        pid = t.get("pageId", t.get("page_id"))
        if tid is not None:
            out["tables"].add(str(tid))
        if fid is not None:
            out["fields"].add(str(fid).replace("field_", ""))
        if pid:
            out["pages"].add(str(pid))
    return out


def depends_on(created, later_proposal):
    """Does `later_proposal` touch anything in `created`? (T2102)"""
    t = targets_of(later_proposal)
    return bool(created["tables"] & t["tables"] or created["fields"] & t["fields"]
                or created["pages"] & t["pages"])


def counts_as_dependent(status, status_at, has_inverse, now=None):
    """Is a later proposal in this state still holding work in the data? (T2146)"""
    if status == "applied":
        return True
    if status == "applying":
        return not is_stale(status, status_at, now)
    return status == "failed" and bool(has_inverse)


def dependents(tenant_id, pid, *, cur=None):
    """Proposals applied AFTER `pid` whose ops touch a table, field or page `pid`
    created -- undoing `pid` first would delete their work and leave their row
    saying `applied` (T2102, measured on the T2074 pilot: p1 table.create undone
    under p2's three fields). Newest first.
    Each entry: {id, summary, status, status_at, created_by, instance}.

    Which rows count (T2146, counts_as_dependent): `applied`; `applying` while
    the lock is FRESH -- a stale one is a closed tab, and it used to block the
    parent's undo for ever; `failed` that still has steps recorded in the data."""
    def run(c):
        _ensure(c)
        c.execute(f"SELECT inverse_ops, status_at FROM {TABLE} WHERE id=%s AND tenant_id=%s",
                  (pid, tenant_id))
        row = c.fetchone()
        if not row:
            return []
        created = created_objects(row[0] or [])
        if not (created["tables"] or created["fields"] or created["pages"]):
            return []
        c.execute(f"SELECT id, summary, status, status_at, created_by, instance, proposal, "
                  f"{_HAS_INVERSE} FROM {TABLE} "
                  "WHERE tenant_id=%s AND id<>%s AND status IN ('applied', 'applying', 'failed') "
                  "AND status_at > %s ORDER BY status_at DESC", (tenant_id, pid, row[1]))
        out = []
        for r in c.fetchall():
            if counts_as_dependent(r[2], r[3], r[7]) and depends_on(created, r[6]):
                out.append(_row(("id", "summary", "status", "status_at", "created_by", "instance"), r[:6]))
        return out
    if cur is not None:
        return run(cur)
    conn = _conn()
    try:
        with conn.cursor() as c:
            return run(c)
    finally:
        conn.close()


def _stored(tenant_id, pid):
    """(status, proposal, id_floor) of one row, or None."""
    conn = _conn()
    try:
        with conn.cursor() as cur:
            _ensure(cur)
            cur.execute(f"SELECT status, proposal, id_floor FROM {TABLE} WHERE id=%s AND tenant_id=%s",
                        (pid, tenant_id))
            return cur.fetchone()
    finally:
        conn.close()


def befores(tenant_id, pid):
    """T2456: {key: document} the server read when `pid` took the `applying` lock
    (proposal_inverse.capture_floor -> id_floor.before, T2434); {} when it has
    none. pat_inverse_guard holds a token's apply-rollback to these."""
    row = _stored(tenant_id, pid)
    floor = row[2] if row else None
    if isinstance(floor, str):
        floor = json.loads(floor)
    b = floor.get("before") if isinstance(floor, dict) else None
    return b if isinstance(b, dict) else {}


def _hhmm(ts):
    try:
        return ts.astimezone(timezone.utc).strftime("%H:%M UTC")
    except (AttributeError, ValueError):
        return "?"


def _refusal(pid, to, allowed_from, state, release):
    """Why the compare-and-set moved nothing, in the reader's terms (T2146). The
    generic "X is allowed only from Y" stays for everything it already answered."""
    status, status_at, status_by, has_backup, n_inv = state
    if release:
        if status == "applying":
            return ("proposal %s has been applying since %s (by %s) -- less than %d min. It can be "
                    "released only after %d min without a report: the tab or connector applying it "
                    "may still be working." % (pid, _hhmm(status_at), status_by or "?",
                                               APPLYING_STALE_MINUTES, APPLYING_STALE_MINUTES))
        return "proposal %s is %s; only a proposal stuck in applying can be released" % (pid, status)
    if to == "applying" and status == "applying":
        return ("proposal %s is already being applied (since %s, by %s) -- your earlier click, another "
                "tab or a connector holds it. A high-risk apply first makes a backup, which can take "
                "minutes. If nothing is running any more, it can be released after %d min."
                % (pid, _hhmm(status_at), status_by or "?", APPLYING_STALE_MINUTES))
    if to == "applying" and status == "failed" and has_backup:
        return ("proposal %s failed AFTER its backup was made; applying it again would replace that "
                "backup -- with the values after the change, if the change did run. Download the backup "
                "on the review page, check the data, and ask for a new proposal." % pid)
    if to == "applying" and status == "failed" and n_inv:
        return ("proposal %s failed with %d step(s) still applied; undo it first -- applying it again "
                "would repeat them." % (pid, n_inv))
    if to == "undone" and status == "failed":
        return "proposal %s failed and has no recorded undo; there is nothing stored to take back" % pid
    return "proposal %s is %s; %s is allowed only from %s" % (pid, status, to, " or ".join(allowed_from))


def transition(tenant_id, pid, to, *, by, inverse_ops=None, error=None, reason=None, probe=None,
               release=False, superseded_by=None, proposal=None, taken_back=False):
    """Move one proposal from its current state to `to`, atomically.
    Raises KeyError (absent), TransitionError (wrong state), ValueError (bad body).

    T2097: `applying` records the id floor; `applied` accepts only inverses that
    the stored proposal's own ops account for (proposal_inverse.check_against) --
    the client's list is checked, never trusted, because the owner runs it later.
    T2146: `failed` takes inverse_ops too, under the SAME check -- the steps a
    failed apply left in the data (an op whose outcome is unknown after a client
    timeout stops the run; the ones before it are kept, not rolled back over a
    connection that just failed). Stored only when the row was `applying`: a
    `failed` reported on an `applied` row (T2102 cascade) keeps what it has.
    T2146: `applying` of a proposal that writes structure is refused while
    another such proposal of the tenant holds a fresh lock (module header).
    T2146: release=True (with to='failed') hands back a STALE lock; the error is
    written here, so the row always says who released it and what that means.
    The backup of a high-risk proposal is attached AFTER this lock (store_backup).
    T2247: `superseded` (from `proposed` only) stores `superseded_by` -- the ids of the
    proposals that replaced this one, already checked by the caller; [] when a person
    closed it because its changes are in place by other means.
    T2575: `proposal` (with `applying`) = the ops made anew from the records of now
    (ai_file_ops.refresh); stored with the lock, so the Undo is checked against them."""
    if to not in STATUSES:
        raise ValueError("status must be one of %s" % ", ".join(STATUSES))
    if release and to != "failed":
        raise ValueError("release goes with to=failed")
    allowed_from = [s for s, tos in TRANSITIONS.items() if to in tos]
    if to == "applied" and inverse_ops is None:
        raise ValueError("applied needs inverse_ops (use [] when nothing can be undone)")
    if to not in ("applied", "failed") or release:
        inverse_ops = None
    if inverse_ops is not None:
        validate_inverse_ops(inverse_ops)
    floor, reset, where_from, serialize = None, None, allowed_from, False
    if to == "applying" or inverse_ops is not None:
        from . import proposal_inverse
        probe = probe or proposal_inverse.BaserowProbe(tenant_id, _conn)
        row = _stored(tenant_id, pid)
        # Absent or in the wrong state: the compare-and-set below answers 404/409 (T2693:
        # it matches only the state read HERE, the one the list is checked for).
        where_from = [row[0]] if row and row[0] in allowed_from else []
        if where_from:
            if to == "applying":
                reset = proposal
                floor = proposal_inverse.capture_floor(proposal or row[1], probe)
                serialize = schema_ops(row[1])
            elif row[0] == "applying":
                from . import proposal_run
                made = proposal_run.record_for(tenant_id, pid, row[1], to)   # T2676
                inverse_ops = proposal_inverse.check_against(
                    inverse_ops, row[1], probe, row[2], proposal_id=pid, made=made,
                    backup_field=_backup_field(tenant_id, pid, row[1]))   # T2434
            else:
                inverse_ops = None   # failed on an `applied` row: its stored inverses stay
    # T2519: a package that was (partly) resolved gets the ops as proposed back when it
    # returns to `proposed` or is applied again -- names, not the ids of a run that is gone.
    if to in ("applying", "proposed"):
        from . import proposal_package
        cur_row = row if to == "applying" else _stored(tenant_id, pid)
        if cur_row and isinstance(cur_row[1], dict) and isinstance(cur_row[1].get("template"), list):
            reset = proposal_package.pristine(cur_row[1])
            if to == "applying" and cur_row[0] in allowed_from:
                floor = proposal_inverse.capture_floor(reset, probe)
    if to == "rejected" and not str(reason or "").strip():
        reason = "rejected"
    if release:
        error = ("Released by %s after more than %d min in 'applying': whoever was applying it never "
                 "reported back. Some steps may have completed on the server -- check before applying "
                 "again." % (by or "?", APPLYING_STALE_MINUTES))
    sets = ["status=%s", "status_by=%s", "status_at=now()"] + (["made=NULL"] if to == "applying" else [])
    args = [to, by]
    if floor is not None:
        sets.append("id_floor=%s::jsonb")
        args.append(json.dumps(floor))
    if reset is not None:
        sets.append("proposal=%s::jsonb")
        args.append(json.dumps(reset, default=str))
    if to == "applied":
        sets.append("inverse_ops=%s::jsonb")
        args.append(json.dumps(inverse_ops, default=str))
        sets.append("error=NULL")
    if to == "failed" and inverse_ops is not None:
        # `status` on the right-hand side is the OLD value: only the client that
        # held the lock writes the inverses of what it left behind.
        sets.append("inverse_ops = CASE WHEN status='applying' THEN %s::jsonb ELSE inverse_ops END")
        args.append(json.dumps(inverse_ops, default=str))
    if to in ("failed", "proposed"):
        sets.append("error=%s")
        args.append((str(error) if error else None) and str(error)[:2000])
    if to == "rejected":
        sets.append("reject_reason=%s")
        args.append(str(reason)[:2000])
    if to == "superseded":
        sets.append("superseded_by=%s::jsonb")
        args.append(json.dumps(list(superseded_by or [])))
        if str(reason or "").strip():
            # T2259: a system close says why ("the changes are already in place").
            sets.append("reject_reason=%s")
            args.append(str(reason)[:2000])
    if to == "undone" and error:
        sets.append("error=%s")
        args.append(str(error)[:2000])
    where = ["id=%s", "tenant_id=%s", "status = ANY(%s)"]
    wargs = [pid, tenant_id, where_from]
    if to == "undone" and taken_back:
        where.append(_TAKEN_BACK)
        wargs.append(by)
    elif to in _GUARD:
        where.append(_GUARD[to])
    if release:
        where.append("status='applying' AND status_at < now() - make_interval(mins => %s)")
        wargs.append(APPLYING_STALE_MINUTES)
    cascaded = []
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure(cur)
            if serialize:
                # One at a time per tenant: the advisory lock makes "look, then
                # take" atomic against a second proposal doing the same.
                cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))",
                            ("ai_proposals.apply:%s" % tenant_id,))
                cur.execute(f"SELECT id, summary, status_by, status_at, proposal FROM {TABLE} "
                            "WHERE tenant_id=%s AND id<>%s AND status='applying' ORDER BY status_at",
                            (tenant_id, pid))
                for r in cur.fetchall():
                    if schema_ops(r[4]) and not is_stale("applying", r[3]):
                        raise TransitionError(
                            "another structure change is being applied in this workspace right now: "
                            "%s \"%s\" (since %s, by %s). Apply this one when it has finished -- two at "
                            "once make the database refuse field locks."
                            % (r[0], (r[1] or "")[:120], _hhmm(r[3]), r[2] or "?"))
            # T2102 (3): a proposal whose objects this undo is about to remove must
            # not go on saying `applied`. Both clients refuse the undo while such a
            # proposal exists (GET .../dependents); this is the net under them --
            # an older client, or a race, still leaves the truth in the table.
            deps = dependents(tenant_id, pid, cur=cur) if to == "undone" else []
            from . import ai_undo_cells
            tab_did = to == "undone" and taken_back and ai_undo_cells.tab_took_back(cur, TABLE, tenant_id, pid, by)
            cur.execute(f"UPDATE {TABLE} SET " + ", ".join(sets)
                        + " WHERE " + " AND ".join(where) + " RETURNING id", args + wargs)
            hit = cur.fetchone()
            if hit and deps:
                ids = [d["id"] for d in deps]
                cur.execute(f"UPDATE {TABLE} SET status='failed', status_by=%s, status_at=now(), error=%s "
                            "WHERE tenant_id=%s AND id = ANY(%s) AND status='applied' RETURNING id",
                            (by, ("objects this proposal built were removed by the undo of %s; "
                                  "its own undo can no longer run" % pid)[:2000], tenant_id, ids))
                cascaded = [r[0] for r in cur.fetchall()]
            if not hit:
                cur.execute(f"SELECT status, status_at, status_by, backup IS NOT NULL, "
                            f"jsonb_array_length(COALESCE(inverse_ops, '[]'::jsonb)) FROM {TABLE} "
                            "WHERE id=%s AND tenant_id=%s", (pid, tenant_id))
                cur_state = cur.fetchone()
                if not cur_state:
                    raise KeyError(pid)
                raise TransitionError(_refusal(pid, to, allowed_from, cur_state, release))
    finally:
        conn.close()
    row = get(tenant_id, pid)
    if cascaded:
        row["cascaded"] = cascaded
    if tab_did:
        row["taken_back"] = True   # T2578: what the audit line says, never the request alone
    return row


def _backup_field(tenant_id, pid, proposal):
    """T2434: the field definition the SERVER exported under the lock, for the
    `before` of field.restore_type; None when the proposal changes no type."""
    if not any(isinstance(op, dict) and op.get("kind") == "field.type_change"
               for op in (proposal or {}).get("ops") or []):
        return None
    b = backup_of(tenant_id, pid)
    return (b or {}).get("field") if isinstance(b, dict) else None


def approve(tenant_id, pid, *, by, name, minutes=APPROVAL_MINUTES):
    """T2476 (R2-43): record that the person `by` approved this proposal for the
    connector that made it, for `minutes`. `name` is the object's name as THEY typed
    it (None for a proposal without a destructive op). Only while the proposal still
    waits (`proposed`, or `failed` -- the compare-and-set of `applying` decides whether
    a failed one may run again). A new approval replaces an older one. Returns the row,
    or None when the proposal is not waiting. Raises KeyError when it does not exist."""
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure(cur)
            cur.execute(
                f"UPDATE {TABLE} SET approval = jsonb_build_object("
                "'by', %s::text, 'name', %s::text, 'at', now(), "
                "'expires_at', now() + make_interval(mins => %s), 'used_at', NULL) "
                "WHERE id=%s AND tenant_id=%s AND status IN ('proposed', 'failed') "
                f"RETURNING {', '.join(_FULL_COLS)}",
                (by, name, int(minutes), pid, tenant_id))
            r = cur.fetchone()
            if r:
                return _row(_FULL_COLS, r)
            cur.execute(f"SELECT 1 FROM {TABLE} WHERE id=%s AND tenant_id=%s", (pid, tenant_id))
            if not cur.fetchone():
                raise KeyError(pid)
            return None
    finally:
        conn.close()


def consume_approval(tenant_id, pid):
    """T2476 (R2-43): take the approval of `pid` -- ONE compare-and-set, so two applies
    racing on one approval end as one apply and one refusal. Returns the approval
    ({by, name, ...}) when it existed, was not used and has not expired; else None."""
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure(cur)
            cur.execute(
                f"UPDATE {TABLE} SET approval = approval || jsonb_build_object('used_at', now()) "
                "WHERE id=%s AND tenant_id=%s AND approval IS NOT NULL "
                "AND approval->>'used_at' IS NULL "
                "AND (approval->>'expires_at')::timestamptz > now() "
                "RETURNING approval", (pid, tenant_id))
            r = cur.fetchone()
            return r[0] if r else None
    finally:
        conn.close()


def store_backup(tenant_id, pid, backup):
    """T2146: attach the backup of a high-risk proposal to the row that HOLDS the
    lock. The lock comes first now -- until 2026-11 the export (up to 20k rows,
    24 MB) ran BEFORE the compare-and-set, so two clicks made two exports before
    the second met its 409, and a client that timed out and retried made a third.
    Returns the row, or None when the row is no longer `applying` (released or
    handed back meanwhile -- the backup is then nobody's and is dropped)."""
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure(cur)
            cur.execute(f"UPDATE {TABLE} SET backup=%s::jsonb WHERE id=%s AND tenant_id=%s "
                        "AND status='applying' RETURNING id",
                        (json.dumps(backup, default=str), pid, tenant_id))
            hit = cur.fetchone()
    finally:
        conn.close()
    return get(tenant_id, pid) if hit else None


# ── T2438 (Gemini audit part 23, point 2a): one write per approved op ─────────
# pat_inverse_guard binds a token's write to the CONTENT of an op of the proposal
# it drives (forward, while `applying`) or of a stored inverse (undo). Without a
# count, the same approved body could be sent again and again for as long as the
# proposal sat in that state. A use is keyed by the proposal, the ATTEMPT (its
# status_at: every transition starts a new one, so a re-apply after `failed` is a
# fresh budget) and what was written; `limit` = how many ops/inverses carry that
# exact content. Consumed BEFORE the write: a write that then fails is not
# retried by the token -- the human undo in the panel (cookie session) stays.
USES_TABLE = "panel.ai_proposal_uses"
_USES_DDL_DONE = False


def _ensure_uses(cur):
    global _USES_DDL_DONE
    if _USES_DDL_DONE:
        return
    with _ddl_lock:
        if _USES_DDL_DONE:
            return
        cur.execute("CREATE SCHEMA IF NOT EXISTS panel")
        cur.execute(
            f"CREATE TABLE IF NOT EXISTS {USES_TABLE} ("
            "  tenant_id   TEXT        NOT NULL,"
            "  proposal_id TEXT        NOT NULL,"
            "  attempt     TEXT        NOT NULL,"
            "  use_key     TEXT        NOT NULL,"
            "  n           INTEGER     NOT NULL,"
            "  created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),"
            "  PRIMARY KEY (tenant_id, proposal_id, attempt, use_key, n))")
        _USES_DDL_DONE = True


def use_count(tenant_id, pid, attempt, prefix):
    """How many uses of this attempt have a key starting with `prefix`."""
    conn = _conn()
    try:
        with conn.cursor() as cur:
            _ensure_uses(cur)
            cur.execute(f"SELECT count(*) FROM {USES_TABLE} WHERE tenant_id=%s AND proposal_id=%s "
                        "AND attempt=%s AND left(use_key, length(%s)) = %s",
                        (tenant_id, pid, str(attempt), prefix, prefix))
            return int(cur.fetchone()[0])
    finally:
        conn.close()


def consume_use(tenant_id, pid, attempt, key, limit):
    """Take one use of `key` in this attempt; False when `limit` are already taken."""
    if limit <= 0:
        return False
    conn = _conn()
    try:
        with conn, conn.cursor() as cur:
            _ensure_uses(cur)
            cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))",
                        ("ai_proposals.use:%s:%s" % (tenant_id, pid),))
            cur.execute(f"SELECT count(*) FROM {USES_TABLE} WHERE tenant_id=%s AND proposal_id=%s "
                        "AND attempt=%s AND use_key=%s", (tenant_id, pid, str(attempt), key))
            n = int(cur.fetchone()[0])
            if n >= limit:
                return False
            cur.execute(f"INSERT INTO {USES_TABLE} (tenant_id, proposal_id, attempt, use_key, n) "
                        "VALUES (%s, %s, %s, %s, %s)", (tenant_id, pid, str(attempt), key, n))
            return True
    finally:
        conn.close()


def purge_old():
    """Retention like audit_log (T1146). Returns rows dropped; never raises."""
    try:
        conn = _conn()
        try:
            with conn, conn.cursor() as cur:
                _ensure(cur)
                cur.execute(f"DELETE FROM {TABLE} WHERE created_at < now() - "
                            "make_interval(months => %s)", (PURGE_AFTER_MONTHS,))
                dropped = cur.rowcount
                _ensure_uses(cur)   # T2438: the use ledger ages with the proposals
                cur.execute(f"DELETE FROM {USES_TABLE} WHERE created_at < now() - "
                            "make_interval(months => %s)", (PURGE_AFTER_MONTHS,))
                return dropped
        finally:
            conn.close()
    except Exception:
        swallow("ai_proposals.purge_old")
        return 0
