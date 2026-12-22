# SPDX-License-Identifier: AGPL-3.0-or-later
"""T1149 S3: panel.health_issues -- the ledger behind health notifications.

T694/S1 REJECTED a ledger for the live read, and that decision stands: the scan
is one indexed aggregate (0.7 ms), so materialising it would cost more than
recomputing and would buy staleness for nothing. `/api/issues` still answers
straight from health_scan.

This table answers a DIFFERENT question, which no single SELECT can: "have we
already told anyone about this one?". That needs memory across passes --
first_seen / notified_at / resolved_at -- and memory is exactly what a ledger is
for. It is a notification ledger that happens to be shaped like the issue list,
not a cache of it. Nothing reads it to render a screen.

IDENTITY (issue_key) is `domain:table_id:field_key` -- deliberately WITHOUT the
grade. A field whose broken reference flips error <-> warn (Baserow can lose the
dead target's name on a later write) is the SAME breakage, so it must not
re-notify as if it were news. Grade travels as a column that gets overwritten.

RE-ARMING: an issue that was resolved and comes back clears notified_at, so it
notifies again. It genuinely is news the second time; suppressing it would mean
a fix that silently regresses never gets reported.

SEEDING: the first pass for a tenant records everything with notified_at
already set, so switching the scan on does not blast the owner with every
historical breakage. Same rule as automation_alert_scan.py and
glitchtip_telegram_alert.py, and the same reason: an alert stream that opens
with a hundred items teaches its reader to close it. The pre-existing issues are
not hidden -- they are on the Health pill from the moment S1 shipped.

"First pass" is recorded in its OWN table (panel.health_sweep_state), NOT
inferred from "this tenant has no rows yet". The first draft inferred it, and
that is wrong in the most damaging direction: a tenant that is CLEAN when the
scan is armed never accumulates rows, so it reads as first-pass forever -- and
the day something finally breaks there, the ledger seeds it silently instead of
telling anyone. Five of the six live tenants were clean at arming time, so the
inferred version would have swallowed the first real alert on nearly all of
them, and done it invisibly.

Dependency-light like health_scan.py: stdlib + psycopg2 via pg.py.
"""
import json

from .pg import pg_connect

_DDL = """
CREATE SCHEMA IF NOT EXISTS panel;
CREATE TABLE IF NOT EXISTS panel.health_issues (
    tenant_id   text        NOT NULL,
    issue_key   text        NOT NULL,       -- domain:table_id:field_key (grade-free)
    domain      text        NOT NULL,
    code        text,
    severity    text,
    table_id    integer,
    table_name  text,
    field_key   text,
    title       text,
    detail      jsonb,
    first_seen  timestamptz NOT NULL DEFAULT now(),
    last_seen   timestamptz NOT NULL DEFAULT now(),
    resolved_at timestamptz,
    notified_at timestamptz,
    PRIMARY KEY (tenant_id, issue_key)
);
CREATE INDEX IF NOT EXISTS health_issues_open_idx
    ON panel.health_issues (tenant_id, resolved_at, notified_at);
CREATE TABLE IF NOT EXISTS panel.health_sweep_state (
    tenant_id      text        PRIMARY KEY,
    first_swept_at timestamptz NOT NULL DEFAULT now()
);
"""

_ENSURED = False


def ensure_table():
    """Idempotent create, guarded by a module flag after the first success
    (mirrors notifications.ensure_notifications_table)."""
    global _ENSURED
    if _ENSURED:
        return
    conn = pg_connect(connect_timeout=5)
    try:
        with conn, conn.cursor() as cur:
            cur.execute(_DDL)
    finally:
        conn.close()
    _ENSURED = True


def issue_key(iss):
    """Stable identity of a breakage, independent of its grade. See module docs.

    T1149 S4: domains that are not a field carry `entity_key` (a webhook id, a
    workflow id) and it wins. Falling back to the TITLE for those would key a
    webhook on its NAME, so renaming it would read as "the old one is fixed and
    a new one broke" -- two wrong notifications for one rename. The title
    fallback stays only as a last resort for a shape that supplies neither.
    """
    return "%s:%s:%s" % (iss.get("domain") or "other",
                         iss.get("table_id"),
                         iss.get("entity_key") or iss.get("field_key")
                         or iss.get("title") or "?")


def reconcile(tenant_id, issues, conn=None):
    """Fold one fresh scan into the ledger and report what deserves telling.

    Returns ``(pending, resolved_count, seeded)``:
      pending        rows that are open and never notified -- what the caller
                     should announce, then hand back to mark_notified()
      resolved_count how many open rows disappeared in this pass
      seeded         True when this was the tenant's FIRST pass, in which case
                     pending is EMPTY by design (see SEEDING in module docs)

    One transaction: a crash mid-pass leaves the ledger exactly as it was, so
    the next pass reruns cleanly rather than half-announcing.
    """
    ensure_table()
    own = conn is None
    conn = conn or pg_connect(connect_timeout=10)
    try:
        with conn, conn.cursor() as cur:
            # Have we EVER swept this tenant? Not "does it have rows" -- see
            # SEEDING in the module docs. The INSERT ... DO NOTHING both answers
            # the question and records it, in one statement and one round trip.
            cur.execute("""
                INSERT INTO panel.health_sweep_state (tenant_id) VALUES (%s)
                ON CONFLICT (tenant_id) DO NOTHING
            """, (tenant_id,))
            seeded = (cur.rowcount == 1)

            keys = []
            for iss in issues:
                k = issue_key(iss)
                keys.append(k)
                cur.execute("""
                    INSERT INTO panel.health_issues
                        (tenant_id, issue_key, domain, code, severity, table_id,
                         table_name, field_key, title, detail, notified_at)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,
                            CASE WHEN %s THEN now() ELSE NULL END)
                    ON CONFLICT (tenant_id, issue_key) DO UPDATE SET
                        last_seen   = now(),
                        code        = EXCLUDED.code,
                        severity    = EXCLUDED.severity,
                        table_name  = EXCLUDED.table_name,
                        title       = EXCLUDED.title,
                        detail      = EXCLUDED.detail,
                        -- a breakage that had been resolved and is back is news
                        -- again: clear the resolution AND the notification mark
                        notified_at = CASE WHEN panel.health_issues.resolved_at IS NOT NULL
                                           THEN NULL ELSE panel.health_issues.notified_at END,
                        resolved_at = NULL
                """, (tenant_id, k, iss.get("domain"), iss.get("code"),
                      iss.get("severity"), iss.get("table_id"), iss.get("table_name"),
                      iss.get("field_key"), iss.get("title"),
                      json.dumps(iss.get("detail") or {}), seeded))

            cur.execute("""
                UPDATE panel.health_issues
                   SET resolved_at = now()
                 WHERE tenant_id = %s
                   AND resolved_at IS NULL
                   AND NOT (issue_key = ANY(%s))
            """, (tenant_id, keys))
            resolved_count = cur.rowcount

            cur.execute("""
                SELECT issue_key, domain, code, severity, table_id, table_name,
                       field_key, title, detail
                  FROM panel.health_issues
                 WHERE tenant_id = %s AND resolved_at IS NULL AND notified_at IS NULL
                 ORDER BY first_seen
            """, (tenant_id,))
            cols = ("issue_key", "domain", "code", "severity", "table_id",
                    "table_name", "field_key", "title", "detail")
            pending = [dict(zip(cols, r)) for r in cur.fetchall()]
        return pending, resolved_count, seeded
    finally:
        if own:
            conn.close()


def mark_notified(tenant_id, keys, conn=None):
    """Stamp notified_at on the rows we actually announced. Called AFTER the
    notification lands, never before: a crash in between repeats one message on
    the next pass, which is strictly better than losing it silently."""
    if not keys:
        return 0
    own = conn is None
    conn = conn or pg_connect(connect_timeout=10)
    try:
        with conn, conn.cursor() as cur:
            cur.execute("""
                UPDATE panel.health_issues SET notified_at = now()
                 WHERE tenant_id = %s AND issue_key = ANY(%s) AND notified_at IS NULL
            """, (tenant_id, list(keys)))
            return cur.rowcount
    finally:
        if own:
            conn.close()
