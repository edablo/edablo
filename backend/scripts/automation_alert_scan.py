#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""
Automation failure alerts -- the PRODUCER (T21 S9).

Why a timed scan and not a hook: Baserow's automation engine owns the run loop
and gives us no failure callback. It does keep a full per-run history
(AutomationWorkflowHistory + node_histories, confirmed live 2026-06-21), so the
cheapest honest design is to poll that history and turn NEW failures into an
alert. One scan pass = every ACTIVE tenant -> its automation app -> each
workflow's /history -> runs with status 'error' newer than what we already
alerted on.

Delivery is NOT SMTP from the panel: EDABLO routes cross-app mail through n8n
(same path router_actions already uses -- X-EDABLO-Secret + host allowlist), so
this script only POSTs a JSON payload to AUTOMATION_ALERT_WEBHOOK_URL and the
n8n workflow renders + sends the mail. Keeps exactly one mail sender in the
architecture (shared with T49-S6) instead of a second one hidden in FastAPI.

Dedup: panel.automation_alert_ledger holds a per-workflow watermark
(last_seen_run_id). Run ids are monotonic, so "new failures" = error runs with
id > watermark. The watermark advances on a SETTLED attempt:
delivered, or permanently rejected by the relay (5.x.x -- bad domain, unknown
mailbox). A transient outage settles nothing and therefore retries next cycle
instead of silently eating the alert; a permanent rejection DOES settle, because
retrying a hard bounce is an endless loop that also freezes every later alert
queued behind it (T1059). The FIRST time a workflow is seen the watermark is seeded to its newest
run WITHOUT alerting, so switching this on doesn't blast every historical
failure (same seeding rule as glitchtip_telegram_alert.py). Exception (T2469): a
workflow with no runs yet, or whose whole history started within NEW_WF_WINDOW, is
new, not historical -- it is seeded at 0, so its very first failure is mailed too.

Read-only against Baserow (admin JWT via baserow_admin._br_j, like the router);
the ONLY writes are the panel ledger rows.

Run:  cd /path/to/edablo && set -a && . ./.env && set +a \
      && python3 backend/scripts/automation_alert_scan.py [--dry-run] [--verbose]
Cron: /etc/cron.d/edablo-automation-alerts (every 5 min).
  --dry-run  scan + print what WOULD be sent; no webhook, no ledger writes.
"""
from contextlib import closing
import os
import re
import sys
import json
import argparse
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from backend.pg import pg_connect  # noqa: E402
from backend.mailer import (  # noqa: E402
    DELIVERED, PERMANENT, deliver_payload,
)
from backend.alert_recipients import (  # noqa: E402
    get_all as tenant_recipients, owner_fallback,
)
from backend.baserow_admin import _br_j  # noqa: E402
from backend.tenant_manager import (  # noqa: E402
    list_all_tenants,
)
from backend.tenant_context import tenant_app_id  # noqa: E402
from backend.router_automations import AUTOMATION_APP_NAME  # noqa: E402

# Self-hosted with this unset (T2360): "" leaves the choice to backend.mailer, which sends
# the alert like every other mail (SMTP, or the mail webhook).
WEBHOOK_URL = os.getenv("AUTOMATION_ALERT_WEBHOOK_URL", "").strip()
WEBHOOK_SECRET = os.getenv("N8N_WEBHOOK_SECRET", "")
# The host allowlist (N8N_WEBHOOK_HOSTS) is enforced inside backend.mailer -- one
# place decides where EDABLO may POST, and one place decides what a refusal means.
TIMEOUT = 20
# T2469: three passes of the 5-minute cron, so one missed pass loses no first failure.
NEW_WF_WINDOW = timedelta(minutes=15)

_verbose = False


def log(*a):
    print(*a, flush=True)


def vlog(*a):
    if _verbose:
        print(*a, flush=True)


# ---- ledger ---------------------------------------------------------------
def _conn():
    """Admin connection; never inherits a snapshot search_path (snapshot_manager rule)."""
    return pg_connect(_apply_snapshot=False, connect_timeout=10)


def _ensure_ledger(cur):
    cur.execute("CREATE SCHEMA IF NOT EXISTS panel")
    cur.execute("""
        CREATE TABLE IF NOT EXISTS panel.automation_alert_ledger (
            workflow_id      integer     PRIMARY KEY,
            tenant_id        text        NOT NULL DEFAULT '',
            last_seen_run_id bigint      NOT NULL DEFAULT 0,
            updated_at       timestamptz NOT NULL DEFAULT now()
        )
    """)
    # T1059: why a workflow went quiet must be readable from the ledger itself.
    # last_status is 'seeded' | 'delivered' | 'undeliverable' | 'transient';
    # fail_count counts CONSECUTIVE transient failures and resets on any settled attempt.
    for _ddl in (
        "ADD COLUMN IF NOT EXISTS fail_count integer NOT NULL DEFAULT 0",
        "ADD COLUMN IF NOT EXISTS last_status text NOT NULL DEFAULT ''",
        "ADD COLUMN IF NOT EXISTS last_reason text NOT NULL DEFAULT ''",
        "ADD COLUMN IF NOT EXISTS last_attempt_at timestamptz",
    ):
        cur.execute("ALTER TABLE panel.automation_alert_ledger " + _ddl)
    # Optional per-workflow recipient override (the maintainer: "notyfikacja ktora ustawi
    # inny adres"). No UI yet -- a row here simply wins over the owner's login email.
    cur.execute("""
        CREATE TABLE IF NOT EXISTS panel.automation_alert_prefs (
            workflow_id integer PRIMARY KEY,
            email       text    NOT NULL DEFAULT ''
        )
    """)
    # The per-tenant recipient (panel.automation_alert_tenant_prefs) is owned by
    # backend.alert_recipients: the Customers panel writes it, so its schema cannot
    # live in a cron script that the panel would have to import (T1063).


def load_state():
    """-> ({workflow_id: last_seen_run_id}, {workflow_id: email}, {tenant_id: email})"""
    with closing(_conn()) as conn, conn:
        with conn.cursor() as cur:
            _ensure_ledger(cur)
            cur.execute("SELECT workflow_id, last_seen_run_id FROM panel.automation_alert_ledger")
            seen = {int(r[0]): int(r[1]) for r in cur.fetchall()}
            cur.execute("SELECT workflow_id, email FROM panel.automation_alert_prefs")
            prefs = {int(r[0]): (r[1] or "").strip() for r in cur.fetchall()}
        conn.commit()
    return seen, prefs, tenant_recipients()


def save_watermark(workflow_id, tenant_id, run_id, status="delivered", reason=""):
    """Advance past a SETTLED run -- one that was delivered, or that can never be
    delivered (T1059). Either way the transient failure streak resets."""
    with closing(_conn()) as conn, conn:
        with conn.cursor() as cur:
            _ensure_ledger(cur)
            cur.execute("""
                INSERT INTO panel.automation_alert_ledger
                       (workflow_id, tenant_id, last_seen_run_id, updated_at,
                        fail_count, last_status, last_reason, last_attempt_at)
                VALUES (%s, %s, %s, now(), 0, %s, %s, now())
                ON CONFLICT (workflow_id) DO UPDATE
                   SET last_seen_run_id = GREATEST(panel.automation_alert_ledger.last_seen_run_id,
                                                   EXCLUDED.last_seen_run_id),
                       tenant_id  = EXCLUDED.tenant_id,
                       updated_at = now(),
                       fail_count = 0,
                       last_status = EXCLUDED.last_status,
                       last_reason = EXCLUDED.last_reason,
                       last_attempt_at = now()
            """, (int(workflow_id), str(tenant_id or ""), int(run_id),
                  str(status or ""), str(reason or "")[:300]))
        conn.commit()


def record_failure(workflow_id, tenant_id, reason):
    """A transient failure settles nothing: remember WHY and for how long it has been
    going, but leave the watermark where it is so the next cycle replays the run."""
    with closing(_conn()) as conn, conn:
        with conn.cursor() as cur:
            _ensure_ledger(cur)
            cur.execute("""
                INSERT INTO panel.automation_alert_ledger
                       (workflow_id, tenant_id, last_seen_run_id, updated_at,
                        fail_count, last_status, last_reason, last_attempt_at)
                VALUES (%s, %s, 0, now(), 1, 'transient', %s, now())
                ON CONFLICT (workflow_id) DO UPDATE
                   SET fail_count = panel.automation_alert_ledger.fail_count + 1,
                       last_status = 'transient',
                       last_reason = EXCLUDED.last_reason,
                       last_attempt_at = now()
            """, (int(workflow_id), str(tenant_id or ""), str(reason or "")[:300]))
        conn.commit()


# ---- Baserow reads --------------------------------------------------------
def all_applications():
    """T2407: every application, fetched ONCE per scan (it was fetched once per
    tenant in the loop). [] when Baserow does not answer -- then nothing is scanned."""
    try:
        apps = _br_j("/api/applications/")
    except Exception as exc:
        log(f"  ! application list unavailable: {exc}")
        return []
    return apps if isinstance(apps, list) else []


def automation_app_id(tenant_id, apps=None):
    """The tenant's automation app, READ-ONLY. Mirrors router_automations._resolve
    but deliberately does NOT create the app/integration -- a scanner must never
    provision anything into a tenant. None when the tenant has no automations yet."""
    prim = tenant_app_id(tenant_id)
    if not prim:
        return None
    try:
        app = _br_j(f"/api/applications/{prim}/")
        ws_id = ((app.get("workspace") or {}).get("id")) if isinstance(app, dict) else None
        if not ws_id:
            return None
        for a in (apps if apps is not None else all_applications()):
            if (a.get("type") == "automation"
                    and (a.get("workspace") or {}).get("id") == ws_id
                    and a.get("name") == AUTOMATION_APP_NAME):
                return int(a["id"])
    except Exception as exc:
        vlog(f"    ! app lookup failed for {tenant_id}: {exc}")
    return None


def workflows_of(app_id):
    try:
        app = _br_j(f"/api/applications/{app_id}/")
    except Exception as exc:
        vlog(f"    ! workflows fetch failed for app {app_id}: {exc}")
        return []
    wfs = app.get("workflows") if isinstance(app, dict) else None
    return [w for w in (wfs if isinstance(wfs, list) else []) if w.get("id") is not None]


def history_of(wf_id):
    """(runs on the first page, number of runs in total), or None when Baserow did not
    answer -- which is not the same as "no runs yet" (T2469)."""
    try:
        h = _br_j(f"/api/automation/workflows/{wf_id}/history/")
    except Exception as exc:
        vlog(f"    ! history fetch failed for wf {wf_id}: {exc}")
        return None
    runs = h.get("results") if isinstance(h, dict) else h
    if not isinstance(runs, list):
        return None
    runs = [r for r in runs if isinstance(r, dict)]
    return runs, int((h.get("count") if isinstance(h, dict) else None) or len(runs))


def first_watermark(runs, total, now):
    """Where to start on a workflow seen for the first time. 0 = every run still counts
    (a new automation); the newest run = everything so far is history. Pure. Anything
    unclear (more runs than we were given, a start time we cannot read) is history."""
    if not runs:
        return 0
    newest = max(int(r.get("id") or 0) for r in runs)
    if total > len(runs):
        return newest
    try:
        oldest = min(datetime.fromisoformat(str(r.get("started_on"))) for r in runs)
        return 0 if now - oldest <= NEW_WF_WINDOW else newest
    except (TypeError, ValueError):
        return newest


def is_error(run):
    return "error" in str(run.get("status") or "").lower()


_SECRETISH = re.compile(r"(?i)((?:key|token|secret|password|passwd|auth|signature|sig)[^=&\s:]{0,20}[=:]\s*)[^&\s'\"]+")
_LONG_TOKEN = re.compile(r"[A-Za-z0-9_\-]{24,}")


def redact_message(text):
    """An error message as it may go into an e-mail: values after key=/token=/...
    and anything key-shaped (24+ letters/digits in a row) become ***."""
    text = _SECRETISH.sub(lambda m: m.group(1) + "***", str(text or ""))
    return _LONG_TOKEN.sub("***", text)


def failed_node(run):
    """The node that actually blew up -- the first node_history with an error status.
    Its message/result is what makes the alert actionable ('which step, and why')."""
    for h in (run.get("node_histories") or []):
        if isinstance(h, dict) and "error" in str(h.get("status") or "").lower():
            return {
                "id": h.get("node"),
                "label": h.get("node_label") or "",
                "type": h.get("node_type") or "",
                # T2407: the step's raw `result` (response bodies, row data, echoed
                # headers) no longer travels in the alert; the message is masked.
                "message": redact_message(h.get("message") or "")[:500],
            }
    return None


def new_error_runs(runs, watermark):
    """Failed runs strictly newer than the watermark, oldest first. Pure -- the whole
    dedup rule lives here (run ids are monotonic, so id > watermark == 'not yet
    alerted'), which is what test_automation_alerts.py pins down."""
    fresh = [r for r in runs
             if isinstance(r, dict) and int(r.get("id") or 0) > int(watermark or 0) and is_error(r)]
    return sorted(fresh, key=lambda r: int(r.get("id") or 0))


def resolve_recipient(wf_id, tenant_id, prefs, tenant_prefs, owner):
    """Most specific wins: per-workflow override, then per-tenant, then the owner.
    Pure, so the ORDER is pinned by the test instead of by whatever the ledger happens
    to contain the day someone reads it (T1062)."""
    for cand in (prefs.get(int(wf_id)),
                 tenant_prefs.get(str(tenant_id or "").strip().lower()),
                 owner):
        c = str(cand or "").strip()
        if c:
            return c
    return ""


def owner_email(tenant_id):
    """Default recipient = the tenant's ACTIVE owner. Multiple owners -> first by
    email so the choice is stable across runs. None when the tenant has none."""
    email, count = owner_fallback(tenant_id)
    if not email:
        return None
    if count > 1:
        # Alphabetical order is a tie-break, not an intent. Say so, loudly, every time
        # it actually decides something -- this is how a dead address ended up owning
        # sandbox's alerts (T1059/T1062).
        log(f"    ! tenant {tenant_id} has {count} active owners and no alert recipient"
            f" set -- falling back to {email} (alphabetical); set one in Customers")
    return email


# ---- delivery -------------------------------------------------------------
def send(payload, dry_run):
    """-> (outcome, reason). The permanence verdict is deliberately NOT made here:
    backend.mailer owns it, so every alert producer on the platform reads a bounce
    the same way (T1059)."""
    if dry_run:
        log("    DRY-RUN would POST: " + json.dumps(payload, ensure_ascii=False)[:600])
        return DELIVERED, ""
    return deliver_payload(payload, url=WEBHOOK_URL, secret=WEBHOOK_SECRET,
                           timeout=TIMEOUT)


# ---- scan -----------------------------------------------------------------
def scan(dry_run=False):
    seen, prefs, tprefs = load_state()
    sent = seeded = dropped = 0

    apps = all_applications()
    for t in list_all_tenants():
        tid = t["tenant_id"]
        app_id = automation_app_id(tid, apps)
        if not app_id:
            vlog(f"  {tid}: no automation app -- skip")
            continue
        wfs = workflows_of(app_id)
        vlog(f"  {tid}: app {app_id}, {len(wfs)} workflow(s)")
        recipient_default = None   # resolved lazily, only when a workflow actually failed

        for wf in wfs:
            wf_id = int(wf["id"])
            history = history_of(wf_id)
            if history is None:
                continue
            runs, total = history

            # First sighting: seed the watermark, alert on nothing historical.
            if wf_id not in seen:
                start = first_watermark(runs, total, datetime.now(timezone.utc))
                if not dry_run:
                    save_watermark(wf_id, tid, start, status="seeded")
                seen[wf_id] = start
                seeded += 1
                vlog(f"    wf {wf_id} ({wf.get('name')}): seeded watermark at run {start}")

            fresh = new_error_runs(runs, seen[wf_id])
            if not fresh:
                continue

            if recipient_default is None:
                recipient_default = owner_email(tid) or ""
            recipient = resolve_recipient(wf_id, tid, prefs, tprefs, recipient_default)
            if not recipient:
                log(f"    ! wf {wf_id} failed but tenant {tid} has no owner email -- skipping")
                continue

            for run in fresh:
                run_id = int(run["id"])
                node = failed_node(run)
                payload = {
                    "kind": "automation_failed",
                    "tenant": tid,
                    "tenant_name": t.get("name") or tid,
                    "workflow_id": wf_id,
                    "workflow_name": wf.get("name") or f"Workflow {wf_id}",
                    "run_id": run_id,
                    "status": run.get("status"),
                    "started_on": run.get("started_on"),
                    "message": (run.get("message") or "")[:500],
                    "is_test_run": bool(run.get("is_test_run")),
                    "failed_node": node,
                    "recipient": recipient,
                }
                log(f"    -> alert: {tid}/{payload['workflow_name']} run {run_id} -> {recipient}")
                outcome, reason = send(payload, dry_run)
                if outcome == DELIVERED:
                    sent += 1
                    if not dry_run:
                        save_watermark(wf_id, tid, run_id)
                    seen[wf_id] = run_id
                elif outcome == PERMANENT:
                    # The address will never take it (dead domain, unknown mailbox).
                    # Retrying is an endless loop that ALSO freezes every later alert
                    # for this workflow, so settle the run, say why, and keep draining.
                    dropped += 1
                    log(f"    ! undeliverable to {recipient}: {reason}"
                        f" -- alert dropped, watermark advanced")
                    if not dry_run:
                        save_watermark(wf_id, tid, run_id,
                                       status="undeliverable", reason=reason)
                    seen[wf_id] = run_id
                else:
                    # Nothing settled -- stop this workflow's queue and replay next pass.
                    log(f"    ! delivery failed ({reason}) -- retrying next cycle")
                    if not dry_run:
                        record_failure(wf_id, tid, reason)
                    break

    log(f"automation_alert_scan: {sent} alert(s) sent, {dropped} undeliverable, "
        f"{seeded} workflow(s) seeded" + (" [DRY-RUN]" if dry_run else ""))
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true",
                    help="scan and print alerts; send nothing, write nothing")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()
    _verbose = args.verbose
    try:
        sys.exit(scan(dry_run=args.dry_run))
    except Exception as exc:
        log(f"automation_alert_scan FAILED: {exc}")
        sys.exit(1)
