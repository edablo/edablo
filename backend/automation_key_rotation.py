# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2703 -- new keys for the "Send email" steps of somebody who may no longer build,
without mail stopping and without publishing anybody's unfinished edits.

A published automation runs as a copy that keeps the key it was published with. So
an old key ends only after every automation holding it has been published again
(or was never published). Until then panel.automation_key_pending lists who holds it.

The published copy cannot be read, so publishing records a fingerprint of the
editor's version (panel.automation_published). Same fingerprint and a newer
publication since = no unpublished edits. No record = may have edits."""
import hashlib
import json
import re
import time

from .automation_email_keys import email_key_in
from .observability.swallow import swallow
from .pg import pg_connect

_STEP_LABEL = re.compile(r"automation wf(\d+) node\d+")
_DERIVED = ("schema", "context_data", "context_data_schema", "sample_data")
_JOB_WAIT_S, _ALL_WAIT_S = 20.0, 45.0

DDL = """
CREATE TABLE IF NOT EXISTS panel.automation_key_pending (
    tenant_id text NOT NULL, wf_id bigint NOT NULL, key_sha text NOT NULL,
    PRIMARY KEY (tenant_id, wf_id, key_sha));
CREATE TABLE IF NOT EXISTS panel.automation_published (
    tenant_id text NOT NULL, wf_id bigint NOT NULL, shape text NOT NULL, before text NOT NULL,
    PRIMARY KEY (tenant_id, wf_id));
"""


def _sql(statement, args, fetch=False):
    from .router_automation_keys import _ensure_table
    _ensure_table()
    conn = pg_connect(connect_timeout=5)
    try:
        with conn, conn.cursor() as cur:
            cur.execute(statement, args)
            return cur.fetchall() if fetch else None
    finally:
        conn.close()


def _sha(key):
    from .router_automation_keys import _key_sha
    return _key_sha(key)


# -- what is stored ----------------------------------------------------------
def keys_of(tenant, login):
    """[(digest, label)] of the live mail keys made by `login`."""
    return _sql("SELECT token_sha256, label FROM panel.automation_keys WHERE tenant_id=%s "
                "AND created_by=%s AND scope='email' AND revoked_at IS NULL", (tenant, login), fetch=True)


def move_keys(tenant, old, new):
    _sql("UPDATE panel.automation_keys SET created_by=%s WHERE tenant_id=%s AND created_by=%s", (new, tenant, old))


def hold(tenant, wf_id, sha):
    _sql("INSERT INTO panel.automation_key_pending (tenant_id, wf_id, key_sha) VALUES (%s,%s,%s) "
         "ON CONFLICT DO NOTHING", (tenant, wf_id, sha))


def held_by(tenant, wf_id):
    return {r[0] for r in _sql("SELECT key_sha FROM panel.automation_key_pending WHERE tenant_id=%s "
                               "AND wf_id=%s", (tenant, wf_id), fetch=True)}


def holders(tenant, sha):
    return {r[0] for r in _sql("SELECT wf_id FROM panel.automation_key_pending WHERE tenant_id=%s "
                               "AND key_sha=%s", (tenant, sha), fetch=True)}


def end_key(tenant, sha):
    _sql("UPDATE panel.automation_keys SET revoked_at=CURRENT_TIMESTAMP WHERE tenant_id=%s "
         "AND token_sha256=%s AND revoked_at IS NULL", (tenant, sha))


def release(tenant, wf_id):
    """`wf_id` no longer runs with its old keys: end those nobody else holds."""
    shas = held_by(tenant, wf_id)
    _sql("DELETE FROM panel.automation_key_pending WHERE tenant_id=%s AND wf_id=%s", (tenant, wf_id))
    for sha in shas:
        if not holders(tenant, sha):
            end_key(tenant, sha)


def record(tenant, wf_id, shape, before):
    _sql("INSERT INTO panel.automation_published (tenant_id, wf_id, shape, before) VALUES (%s,%s,%s,%s) "
         "ON CONFLICT (tenant_id, wf_id) DO UPDATE SET shape=excluded.shape, before=excluded.before",
         (tenant, wf_id, shape, before))


def recorded(tenant, wf_id):
    rows = _sql("SELECT shape, before FROM panel.automation_published WHERE tenant_id=%s AND wf_id=%s",
                (tenant, wf_id), fetch=True)
    return rows[0] if rows else None


def forget(tenant, wf_id):
    """The automation is deleted. Never raises: the delete has happened."""
    try:
        release(tenant, wf_id)
        _sql("DELETE FROM panel.automation_published WHERE tenant_id=%s AND wf_id=%s", (tenant, wf_id))
    except Exception:
        swallow("automation_key_rotation.forget", tenant=tenant, wf_id=wf_id)


# -- the automation in the editor --------------------------------------------
def _read(br, wf_id):
    wf = br(f"/api/automation/workflows/{wf_id}/")
    return wf, br(f"/api/automation/workflow/{wf_id}/nodes/") or []


def fingerprint(wf, nodes):
    steps = [[n.get("id"), n.get("type"), n.get("label"),
              {k: v for k, v in (n.get("service") or {}).items() if k not in _DERIVED}]
             for n in sorted(nodes, key=lambda n: n.get("id") or 0)]
    return hashlib.sha256(json.dumps([wf.get("graph"), steps], sort_keys=True).encode()).hexdigest()


def is_clean(wf, nodes, seen):
    """No unpublished edits: nothing changed since a publish that went through."""
    on = wf.get("published_on")
    return bool(on and seen and seen[0] == fingerprint(wf, nodes) and str(on) != seen[1])


def swap_key(br, tenant, wf_id, node, login):
    """Give the step a new key. False when it was not said to be saved. The new key is
    not taken back then: an answer lost on the way may still have saved it."""
    from .router_automation_email import _f
    from .router_automation_keys import mint_key
    try:
        key = mint_key(tenant, login, scope="email", label=f"automation wf{wf_id} node{node.get('id')}")[0]
        svc = node.get("service") or {}
        headers = [{"key": h.get("key"), "value": _f(f"'{key}'") if h.get("key") == "X-Automation-Key" else h.get("value")}
                   for h in svc.get("headers") or []]
        service = {"type": "http_request", "headers": headers}
        if svc.get("integration_id"):
            service["integration_id"] = svc["integration_id"]
        br(f"/api/automation/node/{node.get('id')}/", "PATCH", {"service": service})
        return True
    except Exception:
        swallow("automation_key_rotation.swap", tenant=tenant, wf_id=wf_id)
        return False


def _finished(br, job, sleep, wait):
    """True only when Baserow says the publish went through."""
    job_id = (job or {}).get("id")
    end = time.monotonic() + wait
    while job_id:
        state = (br(f"/api/jobs/{job_id}/") or {}).get("state")
        if state in ("finished", "failed"):
            return state == "finished"
        if time.monotonic() >= end:
            break
        sleep(0.5)
    return False


def publish(br, tenant, wf_id, login, sleep=time.sleep, wait=_JOB_WAIT_S):
    """Publish, as before; then the old keys this automation held can end.
    Nothing of the key work makes a publish fail."""
    from .automation_publish_race import publish as start
    held, swapped, seen = set(), True, None
    try:
        held = held_by(tenant, wf_id)
        wf, nodes = _read(br, wf_id)
        stale = [n for n in nodes if held and email_key_in(n) and _sha(email_key_in(n)) in held]
        if stale:
            swapped = all([swap_key(br, tenant, wf_id, n, login) for n in stale])
            wf, nodes = _read(br, wf_id)
        seen = (fingerprint(wf, nodes), str(wf.get("published_on")))
    except Exception:
        swapped = False
        swallow("automation_key_rotation.before_publish", tenant=tenant, wf_id=wf_id)
    out = start(br, wf_id)
    try:
        if seen:
            record(tenant, wf_id, *seen)
        if held and swapped and _finished(br, out, sleep, wait):
            release(tenant, wf_id)
    except Exception:
        swallow("automation_key_rotation.after_publish", tenant=tenant, wf_id=wf_id)
    return out


# -- somebody may no longer build --------------------------------------------
def rotate(br, tenant, app_id, login, actor, may_publish, sleep=time.sleep):
    """Names of the automations the owner has to publish. Raises when the
    automations cannot be read: then no key is touched."""
    mine = keys_of(tenant, login)
    if not mine:
        return []
    app = br(f"/api/applications/{app_id}/") or {}
    flows = {w["id"]: _read(br, w["id"]) for w in app.get("workflows") or []}
    clean = {i: is_clean(wf, nodes, recorded(tenant, i)) for i, (wf, nodes) in flows.items()}
    old = {sha for sha, _label in mine}
    steps = {i: [n for n in nodes if email_key_in(n) and _sha(email_key_in(n)) in old]
             for i, (wf, nodes) in flows.items()}
    todo = {i for i in flows if steps[i]}
    # every holder is written down before the first key can end
    for i in todo:
        for n in steps[i]:
            hold(tenant, i, _sha(email_key_in(n)))
    for sha, label in mine:
        made_for = _STEP_LABEL.fullmatch(label or "")
        i = int(made_for[1]) if made_for else None
        # removed from the editor, perhaps still in the running version
        if i in flows and flows[i][0].get("published_on") and not clean[i]:
            hold(tenant, i, sha)
        kept = holders(tenant, sha) & set(flows)
        todo |= kept
        if not kept and made_for:
            end_key(tenant, sha)   # no step carries it any more
    listed, end = [], time.monotonic() + _ALL_WAIT_S
    for i in sorted(todo):
        wf = flows[i][0]
        ok = all([swap_key(br, tenant, i, n, actor) for n in steps[i]])
        if ok and not wf.get("published_on"):
            release(tenant, i)
        elif ok and clean[i] and wf.get("state") == "live" and time.monotonic() < end:
            try:
                may_publish(tenant, i)
                publish(br, tenant, i, actor, sleep=sleep, wait=max(1.0, min(_JOB_WAIT_S, end - time.monotonic())))
            except Exception:
                swallow("automation_key_rotation.republish", tenant=tenant, wf_id=i)
        if held_by(tenant, i):
            listed.append(wf.get("name") or f"#{i}")
    return listed
