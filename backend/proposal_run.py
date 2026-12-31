# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/proposal_run.py -- T2676: what the SERVER itself notes while a proposal is
# being applied (panel.ai_proposals.made), and when a lock nobody uses ends.
#
# made = [{kind: 'table', id, name, seeded, fields} |
#         {kind: 'field', id, tableId, name, type, relatedFieldId?}]
# One entry per table / field the create routes made for the proposal the request
# names, written in the same request, with the rows and fields the object was born
# with. The Undo of a create is built from the entry: the id has to be in it, and
# the numbers in it say what "only seed data" means. A new apply starts with none.
#
# The client keeps running the steps and keeps reporting them (invariant T1754); it
# sends nothing new for this.
import json
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException

from . import ai_proposals as ap

CREATES = {"table.create": "table", "field.create": "field"}

# A lock without a report is offered for release after APPLYING_STALE_MINUTES and ends
# by itself after this long without a write by a connector. The longest apply measured
# took about two minutes, one step may take 150 seconds.
IDLE_MINUTES = 60
IDLE_ERROR = ("Closed by the server after %d min in 'applying' without a report: whoever was applying "
              "it is gone. Some steps may have completed -- check before applying again." % IDLE_MINUTES)


def creates(proposal):
    """How many tables and fields the steps of `proposal` create: {'table': n, 'field': n}."""
    out = {"table": 0, "field": 0}
    for op in (proposal or {}).get("ops") or []:
        k = CREATES.get(op.get("kind")) if isinstance(op, dict) else None
        if k:
            out[k] += 1
    return out


def made_of(tenant_id, pid):
    """The entries noted for the apply that holds (or held) the lock of `pid`."""
    conn = ap._conn()
    try:
        with conn.cursor() as cur:
            ap._ensure(cur)
            cur.execute(f"SELECT made FROM {ap.TABLE} WHERE id=%s AND tenant_id=%s", (pid, tenant_id))
            r = cur.fetchone()
    finally:
        conn.close()
    v = r[0] if r else None
    v = json.loads(v) if isinstance(v, str) else v
    return v if isinstance(v, list) else []


def find(made, kind, oid):
    return next((m for m in made or () if m.get("kind") == kind and str(m.get("id")) == str(oid)), None)


def missing(proposal, made):
    """A sentence when a create step of `proposal` has no entry, else None."""
    for kind, n in creates(proposal).items():
        have = sum(1 for m in made or () if m.get("kind") == kind)
        if have < n:
            return "%d of the %d new %ss of this proposal were created" % (have, n, kind)
    return None


def record_for(tenant_id, pid, proposal, to):
    """The record a report (`applied` / `failed`) is checked against. `applied` needs an
    entry for every create step (ValueError)."""
    if not any(creates(proposal).values()):
        return []
    made = made_of(tenant_id, pid)
    why = missing(proposal, made) if to == "applied" else None
    if why:
        raise ValueError("not applied: only %s" % why)
    return made


def _note(current, pid, entry):
    conn = ap._conn()
    try:
        with conn, conn.cursor() as cur:
            ap._ensure(cur)
            cur.execute(f"UPDATE {ap.TABLE} SET made = COALESCE(made, '[]'::jsonb) || %s::jsonb "
                        "WHERE id=%s AND tenant_id=%s AND status='applying'",
                        (json.dumps([entry], default=str), pid, current["tenant_id"]))
    finally:
        conn.close()


def _noted(current, make_entry, drop):
    """Note what this request created, when it names a proposal. An object that cannot be
    noted is taken back and the request refused, so none is left without its entry."""
    from . import provenance
    pid = (provenance.get_provenance() or {}).get("proposalId")
    if not pid:
        return
    try:
        _note(current, pid, make_entry())
    except Exception as e:
        drop()
        raise HTTPException(503, "The change could not be recorded with its proposal, so it was "
                                 "not made: %s" % type(e).__name__) from e


def note_table(current, created, drop):
    from .proposal_inverse import BaserowProbe

    def entry():
        tid = int(created["id"])
        probe = BaserowProbe(current["tenant_id"], ap._conn)
        return {"kind": "table", "id": tid, "name": created.get("name"),
                "seeded": probe.row_count(tid), "fields": sorted(probe.field_ids(tid))}
    _noted(current, entry, drop)


def note_field(current, table_id, created, drop):
    def entry():
        out = {"kind": "field", "id": int(created["id"]), "tableId": int(table_id),
               "name": created.get("name"), "type": created.get("type")}
        if created.get("link_row_related_field_id") is not None:
            out["relatedFieldId"] = int(created["link_row_related_field_id"])
        return out
    _noted(current, entry, drop)


def refusal(pid, to, allowed_from, state, release):
    """Why the compare-and-set moved nothing, in the reader's terms (T2146). The
    generic "X is allowed only from Y" stays for everything it already answered."""
    status, status_at, status_by, has_backup, n_inv = state
    if release:
        if status == "applying":
            return ("proposal %s has been applying since %s (by %s) -- less than %d min. It can be "
                    "released only after %d min without a report: the tab or connector applying it "
                    "may still be working." % (pid, ap._hhmm(status_at), status_by or "?",
                                               ap.APPLYING_STALE_MINUTES, ap.APPLYING_STALE_MINUTES))
        return "proposal %s is %s; only a proposal stuck in applying can be released" % (pid, status)
    if to == "applying" and status == "applying":
        return ("proposal %s is already being applied (since %s, by %s) -- your earlier click, another "
                "tab or a connector holds it. A high-risk apply first makes a backup, which can take "
                "minutes. If nothing is running any more, it can be released after %d min."
                % (pid, ap._hhmm(status_at), status_by or "?", ap.APPLYING_STALE_MINUTES))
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


# ── a lock nobody uses ───────────────────────────────────────────────────────

def end_idle(tenant_id, pid=None):
    """Close as `failed` every apply of the tenant (or only `pid`) that took its lock more
    than IDLE_MINUTES ago and in which no connector wrote since. Returns their ids."""
    conn = ap._conn()
    try:
        with conn, conn.cursor() as cur:
            ap._ensure(cur)
            ap._ensure_uses(cur)
            cur.execute(f"UPDATE {ap.TABLE} p SET status='failed', status_at=now(), error=%s "
                        "WHERE p.tenant_id=%s AND p.status='applying' "
                        "AND p.status_at < now() - make_interval(mins => %s) "
                        f"AND NOT EXISTS (SELECT 1 FROM {ap.USES_TABLE} u WHERE u.tenant_id=p.tenant_id "
                        "AND u.proposal_id=p.id AND u.created_at > now() - make_interval(mins => %s))"
                        + (" AND p.id=%s" if pid else "") + " RETURNING p.id",
                        (IDLE_ERROR, tenant_id, IDLE_MINUTES, IDLE_MINUTES) + ((pid,) if pid else ()))
            return [r[0] for r in cur.fetchall()]
    finally:
        conn.close()


def close_idle(tenant_id, pid, audit):
    """end_idle for a route that reads proposals: every closed one goes to `audit(id, row)`,
    and a failure is reported, never raised."""
    from .observability.swallow import swallowed
    try:
        ids = end_idle(tenant_id, pid)
    except Exception:
        return swallowed("proposal_run.end_idle", [], tenant=tenant_id)
    for i in ids:
        audit(i, {"status": "failed", "closed_by_server": True})
    return ids


def ended(tenant_id, row, now=None):
    """Is the lock of `row` over? Asks (and closes) only when it is old enough."""
    if (row or {}).get("status") != "applying":
        return False
    try:
        at = datetime.fromisoformat(str(row.get("status_at")))
    except ValueError:
        return False
    at = at if at.tzinfo else at.replace(tzinfo=timezone.utc)
    if (now or datetime.now(timezone.utc)) - at <= timedelta(minutes=IDLE_MINUTES):
        return False
    return bool(end_idle(tenant_id, row["id"]))
