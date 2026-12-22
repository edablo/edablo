#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""
Health issue notifications -- the PRODUCER (T1149 S3).

Why a timed scan and not a hook: a broken reference is not an EVENT. Nobody
"breaks" a rollup on purpose; it breaks as a SIDE EFFECT of deleting the field
it pointed at, and Baserow gives us no callback for the consequence. The panel's
own delete path could shout, but the same breakage also arrives from n8n, from a
database token, and from Baserow's own UI -- none of which pass through us. So
the honest producer is a pass that compares the world with what we last knew.

The live signal (Topbar pill, /api/issues) does NOT go through here: it recomputes
from health_scan on every read, because that is cheaper than a cache. This script
exists only to answer "have we already said this?", which needs memory across
passes -- see backend/health_ledger.py.

Domains (T1149 S4): broken field references, failing webhooks, and automations
whose last run failed -- all three arrive in the SAME issue shape, so this
producer never learned that there is more than one kind. Only the wording did.

Recipients: notify_role('owner', kind='health') per tenant. The T49 bell is the
delivery surface, and the per-user mail mute (panel.notif_prefs) applies to the
mail copy exactly as it does for every other kind -- the in-app list always shows
everything.

FIRST PASS PER TENANT ONLY SEEDS (no notifications for pre-existing breakage);
from then on each newly broken field notifies the owner exactly once, and a
breakage that is fixed and returns notifies again. Same seeding rule as
automation_alert_scan.py -- an alert stream that opens with a hundred items
teaches its reader to close it.

Read-only against Baserow (health_scan reads PG directly); the ONLY writes are
the panel ledger rows and the notification rows.

Run:  cd /path/to/edablo && set -a && . ./.env && set +a \
      && python3 backend/scripts/health_scan_sweep.py [--dry-run] [--verbose]
Cron: /etc/cron.d/edablo-health-scan (every 15 min; mirror in infra/cron.d/ in the operations repository).
  --dry-run  scan + print what WOULD be sent; no notify(), no ledger writes.
"""
import os
import sys
import argparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from backend import health_scan          # noqa: E402
from backend import health_ledger        # noqa: E402
from backend.notifications import notify_role   # noqa: E402
from backend.tenant_manager import list_all_tenants  # noqa: E402


_LOOK = "Open the Health panel in the top bar to see where."


def _when(iso):
    """A timestamp a person can read. The scan stores ISO-8601 because that is
    what a machine should keep; pasting it straight into a notification makes
    the alert look machine-generated to the one reader who has to act on it."""
    if not iso:
        return "an unknown time"
    try:
        from datetime import datetime
        return datetime.fromisoformat(iso).strftime("%Y-%m-%d %H:%M UTC")
    except (ValueError, TypeError):
        return str(iso)


def _title(row):
    """One line, readable in a bell that shows no schema. Names the thing that
    broke and where it lives -- never the mechanism, and never an id the reader
    has no way to look up."""
    what = row.get("title") or row.get("field_key") or "an item"
    where = row.get("table_name") or ("table %s" % row.get("table_id"))
    domain = row.get("domain")
    if domain == "webhook":
        return "Webhook failing: %s (%s)" % (what, where)
    if domain == "automation":
        return "Automation failing: %s" % what
    return "Broken field: %s (%s)" % (what, where)


def _body(row):
    """The sentence under the title. Each domain says what a reader can ACT on:
    which field died, how many deliveries failed, when the run failed. A single
    shared sentence would have to be vague enough to cover all three, and a
    vague alert is one the reader learns to skip."""
    d = row.get("detail") or {}
    domain = row.get("domain")

    if domain == "webhook":
        n = d.get("failed_triggers") or 0
        plural = "y" if n == 1 else "ies"
        if d.get("active") is False:
            return ("Baserow switched it off after %d failed deliver%s, so it is no "
                    "longer firing at all. %s" % (n, plural, _LOOK))
        return "%d failed deliver%s so far. %s" % (n, plural, _LOOK)

    if domain == "automation":
        when = _when(d.get("last_run"))
        msg = (d.get("message") or "").strip()[:160]
        # Terminate the quoted message ourselves -- Baserow's text usually has no
        # full stop, and without one the next sentence runs straight into it
        # ("node 3 timed out Open the Health panel...").
        if msg and msg[-1] not in ".!?":
            msg += "."
        tail = (" Baserow reported: %s" % msg) if msg else ""
        return "Its last run failed (%s).%s %s" % (when, tail, _LOOK)

    dead = d.get("broken_of") or []
    if dead:
        return ("It still references deleted field%s %s. %s"
                % ("s" if len(dead) > 1 else "", ", ".join(dead), _LOOK))
    return ("Its reference is broken but the deleted field's name was not kept. %s" % _LOOK)


def sweep(dry_run=False, verbose=False):
    total_new = total_resolved = 0
    for t in (list_all_tenants() or []):
        tid = t.get("tenant_id")
        if not tid:
            continue
        try:
            issues = health_scan.scan_tenant(tid, force=True)
        except Exception as e:                       # one tenant must not stop the sweep
            print("[health] %s SCAN FAILED: %s" % (tid, e))
            continue

        if dry_run:
            # Read the ledger WITHOUT writing: reconcile() is one transaction and
            # has no read-only mode, so a dry run reports the scan only. Honest
            # about what it cannot tell you rather than pretending to predict.
            print("[health] %s scan=%d issue(s) (dry-run: ledger untouched)" % (tid, len(issues)))
            continue

        try:
            pending, resolved, seeded = health_ledger.reconcile(tid, issues)
        except Exception as e:
            print("[health] %s LEDGER FAILED: %s" % (tid, e))
            continue

        total_resolved += resolved
        if seeded:
            print("[health] %s seeded %d issue(s), no notifications (first pass)"
                  % (tid, len(issues)))
            continue

        sent = []
        for row in pending:
            ids = notify_role("owner", "health", _title(row), tid,
                              body=_body(row), link_table_id=row.get("table_id"),
                              source="health_scan")
            # An empty fan-out means the tenant has no active owner to tell. Do
            # NOT stamp notified_at in that case: the row stays pending so the
            # message arrives once somebody can receive it, instead of being
            # marked delivered to nobody.
            if ids:
                sent.append(row["issue_key"])
            elif verbose:
                print("[health] %s no owner recipient for %s" % (tid, row["issue_key"]))
        health_ledger.mark_notified(tid, sent)
        total_new += len(sent)
        if verbose or sent or resolved:
            print("[health] %s open=%d notified=%d resolved=%d"
                  % (tid, len(issues), len(sent), resolved))

    print("[health] sweep done: %d new notification(s), %d resolved" % (total_new, total_resolved))
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--verbose", action="store_true")
    a = ap.parse_args()
    return sweep(dry_run=a.dry_run, verbose=a.verbose)


if __name__ == "__main__":
    sys.exit(main())
