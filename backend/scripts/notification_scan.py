#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""
Date-based notification producer (T49 S4).

Why a scan and not a hook: "this record is due in 3 days" is not an EVENT --
nothing happens in the app at that moment, so there is no PATCH to hang a
producer off (S2's assignee producer only exists because an assignment IS a
write). The audit log cannot help either: it records what changed, and a
deadline arriving is precisely a change that never happens. The honest design is
a timed pass over the data that turns "the clock crossed a threshold" into a
notify() call.

RULES (panel.notif_rules) -- there is no UI; rows are inserted by hand:
    tenant_id      'northwind'
    table_id       865                     Baserow table to scan
    date_field_id  12345                   the date/datetime field to watch
    offsets        {3,0,-1}                days of lead time; fire when
                                           days_left <= offset (3 = "3 days
                                           before", 0 = "on the day", -1 =
                                           "one day overdue")
    kind           'due'                   notification kind (feeds the bell +
                                           the per-user mail mute list)
    recipient_mode 'role' | 'login'        who gets it
    recipient      'role3' | 'ala@example.org'
    active         true

Recipients are a ROLE (fan-out via notifications.notify_role -- set membership,
T65 opaque slots, no hierarchy) or a single LOGIN. Deliberately NOT "the row's
assignees": link_row values live in Baserow m2m relation tables, not in a column
on the row, and an assignee link only resolves to a login when it points at the
auth users table (T149). The reactive assignee producer (S2) already covers "you
were assigned"; a deadline reminder is a different, coarser addressee.

DEDUP (panel.notif_sent): one row per (rule_id, row_id, milestone), where the
milestone is "<offset>@<date>". Including the DATE in the key means moving a
deadline RE-ARMS every reminder for the new date, while a rerun of the scan (or
a cron overlap) can never send the same reminder twice. A crash before the
ledger write can at worst repeat one reminder on the next pass; a crash after it
can at worst drop one -- both far better than a loop that spams.

Run:  cd /path/to/edablo && set -a && . ./.env && set +a \
      && python3 backend/scripts/notification_scan.py [--dry-run] [--verbose]
Cron: /etc/cron.d/edablo-notification-scan (hourly; see infra/cron.d/ in the operations repository).
  --dry-run  scan + print what WOULD be sent; no notify(), no ledger writes.
"""
from contextlib import closing
import sys
import os
import argparse
from datetime import date, datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from backend.pg import pg_connect                        # noqa: E402
from backend.notifications import notify    # noqa: E402
from backend.tenant_context import filter_table_ids_in_tenant  # noqa: E402

_verbose = False


def log(*a):
    print(*a, flush=True)


def vlog(*a):
    if _verbose:
        print(*a, flush=True)


def _conn():
    """Admin connection -- never inherits a request's snapshot search_path."""
    return pg_connect(_apply_snapshot=False, connect_timeout=10)


# ---- schema ---------------------------------------------------------------
def ensure_tables(cur):
    cur.execute("CREATE SCHEMA IF NOT EXISTS panel")
    cur.execute("""
        CREATE TABLE IF NOT EXISTS panel.notif_rules (
            id             serial PRIMARY KEY,
            tenant_id      text    NOT NULL,
            table_id       integer NOT NULL,
            date_field_id  integer NOT NULL,
            offsets        integer[] NOT NULL DEFAULT '{3,0}',
            kind           text    NOT NULL DEFAULT 'due',
            recipient_mode text    NOT NULL DEFAULT 'role',   -- 'role' | 'login'
            recipient      text    NOT NULL DEFAULT '',
            active         boolean NOT NULL DEFAULT true,
            created_at     timestamptz NOT NULL DEFAULT now()
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS panel.notif_sent (
            rule_id   integer     NOT NULL,
            row_id    integer     NOT NULL,
            milestone text        NOT NULL,      -- '<offset>@<date>' -- date in the key re-arms on a moved deadline
            sent_at   timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (rule_id, row_id, milestone)
        )
    """)


def load_rules():
    with closing(_conn()) as conn, conn:
        with conn.cursor() as cur:
            ensure_tables(cur)
            cur.execute(
                "SELECT id, tenant_id, table_id, date_field_id, offsets, kind, "
                "       recipient_mode, recipient "
                "FROM panel.notif_rules WHERE active ORDER BY id")
            rules = [{
                "id": int(r[0]), "tenant_id": (r[1] or "").strip().lower(),
                "table_id": int(r[2]), "date_field_id": int(r[3]),
                "offsets": sorted({int(o) for o in (r[4] or [])}, reverse=True),
                "kind": (r[5] or "due").strip().lower(),
                "recipient_mode": (r[6] or "role").strip().lower(),
                "recipient": (r[7] or "").strip(),
            } for r in cur.fetchall()]
        conn.commit()
    return rules


def already_sent(rule_id):
    """{(row_id, milestone)} already delivered for this rule."""
    with closing(_conn()) as conn, conn:
        with conn.cursor() as cur:
            ensure_tables(cur)
            cur.execute("SELECT row_id, milestone FROM panel.notif_sent WHERE rule_id = %s",
                        (int(rule_id),))
            out = {(int(r[0]), r[1]) for r in cur.fetchall()}
        conn.commit()
    return out


def mark_sent(rule_id, row_id, milestone):
    with closing(_conn()) as conn, conn:
        with conn.cursor() as cur:
            ensure_tables(cur)
            cur.execute(
                "INSERT INTO panel.notif_sent (rule_id, row_id, milestone) "
                "VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
                (int(rule_id), int(row_id), str(milestone)))
        conn.commit()


# ---- data reads -----------------------------------------------------------
def primary_field_id(table_id):
    """Field id of the table's primary field (the row's human label), or None."""
    with closing(_conn()) as conn, conn:
        with conn.cursor() as cur:
            cur.execute(
                'SELECT id FROM database_field '
                'WHERE table_id = %s AND "primary" = true AND trashed = false LIMIT 1',
                (int(table_id),))
            r = cur.fetchone()
        conn.commit()
    return int(r[0]) if r else None


def rows_with_dates(table_id, date_field_id, prim_field_id):
    """[(row_id, date, label)] for non-trashed rows that carry a date. The date
    column is a plain Baserow column (unlike link fields, which live in m2m
    relation tables -- hence the role/login recipient model)."""
    dcol = f"field_{int(date_field_id)}"
    pcol = f"field_{int(prim_field_id)}" if prim_field_id else "NULL"
    out = []
    with closing(_conn()) as conn, conn:
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT id, {dcol}, {pcol} FROM database_table_{int(table_id)} "
                f"WHERE NOT trashed AND {dcol} IS NOT NULL")
            for rid, dt, label in cur.fetchall():
                if isinstance(dt, datetime):
                    dt = dt.date()
                if isinstance(dt, date):
                    out.append((int(rid), dt, label))
        conn.commit()
    return out


# ---- pure rules -----------------------------------------------------------
def due_milestone(days_left, offsets):
    """The MOST URGENT offset this row has already crossed (offsets sorted
    descending), or None. Crossing 3 and then 0 fires twice -- once per offset --
    because each is its own milestone; the ledger keeps each to exactly one mail."""
    return min((o for o in offsets if days_left <= o), default=None)


def title_for(days_left, label):
    what = f": {label}" if label else ""
    if days_left > 1:
        return f"Due in {days_left} days{what}"
    if days_left == 1:
        return f"Due tomorrow{what}"
    if days_left == 0:
        return f"Due today{what}"
    n = -days_left
    return f"Overdue by {n} day{'s' if n > 1 else ''}{what}"


# ---- who may see what (T2448 p1) -------------------------------------------
def _principal(pu, tenant_id):
    """A session-shaped principal for a stored user, the same shape
    router_comments._mention_principal uses for a mention."""
    return {"tenant_id": tenant_id,
            "session": {"login": (pu.get("email") or "").strip().lower(), "view_as": None},
            "role": pu.get("role"),
            "user": {"roles": list(pu.get("roles") or []), "role": pu.get("role"),
                     "designer": bool(pu.get("designer")),
                     "developer": bool(pu.get("developer"))}}


def rule_recipients(rule):
    """[{login, principal, rows, label_ok}] -- the people a rule addresses, each
    with what THEY may see of the table. A person gets a label only for a row
    they may open (row scope) and only when the primary field is not hidden
    from them; a recipient we cannot judge is dropped, never trusted (T2404,
    T2448 p1). `rows` is None (every row) or the set of visible row ids."""
    from backend.tenant_users import list_tenant_users
    from backend.table_reach import require_table_reachable
    from backend.row_scope import row_scope_ids
    from backend.permissions import blocked_cols_for_request
    tid, table_id = rule["tenant_id"], rule["table_id"]
    users = list_tenant_users(tid) or []
    if rule["recipient_mode"] == "role":
        want = rule["recipient"].strip().lower()
        picked = []
        for u in users:
            roles = {str(r).strip().lower() for r in (u.get("roles") or [])}
            if u.get("role"):
                roles.add(str(u["role"]).strip().lower())
            if u.get("active") and want in roles:
                picked.append(u)
    else:
        want = rule["recipient"].strip().lower()
        picked = [u for u in users if u.get("active") and (u.get("email") or "") == want]
    out = []
    prim = rule.get("prim")
    for u in picked:
        pr = _principal(u, tid)
        try:
            require_table_reachable(pr, table_id)
            rows = row_scope_ids(table_id, pr)
            blocked = blocked_cols_for_request(pr, table_id)
        except Exception as exc:                  # noqa: BLE001 -- unknown = not delivered
            log(f"  ! rule {rule['id']}: {u.get('email')} dropped ({type(exc).__name__})")
            continue
        date_col = f"field_{rule.get('date_field_id')}"
        out.append({"login": u["email"], "principal": pr,
                    "date_ok": date_col not in (blocked or set()),
                    "rows": None if rows is None else {int(i) for i in rows},
                    "label_ok": not (prim and f"field_{int(prim)}" in (blocked or set()))})
    return out


# ---- scan -----------------------------------------------------------------
def scan(dry_run=False):
    today = date.today()
    rules = load_rules()
    if not rules:
        log("notification_scan: no active rules -- nothing to do")
        return 0
    total = 0

    for rule in rules:
        tid, table_id = rule["tenant_id"], rule["table_id"]
        # A rule may not reach outside its own tenant, whatever the row says.
        if not filter_table_ids_in_tenant([str(table_id)], tid):
            log(f"  ! rule {rule['id']}: table {table_id} is not in tenant {tid!r} -- skipping")
            continue
        if not rule["recipient"]:
            log(f"  ! rule {rule['id']}: no recipient -- skipping")
            continue

        prim = primary_field_id(table_id)
        rule["prim"] = prim
        try:
            rows = rows_with_dates(table_id, rule["date_field_id"], prim)
        except Exception as exc:
            log(f"  ! rule {rule['id']}: read failed ({exc}) -- skipping")
            continue
        sent = already_sent(rule["id"])
        recipients = None
        vlog(f"  rule {rule['id']} ({tid}/{table_id}): {len(rows)} dated row(s)")

        for row_id, when, label in rows:
            days_left = (when - today).days
            off = due_milestone(days_left, rule["offsets"])
            if off is None:
                continue
            milestone = f"{off}@{when.isoformat()}"
            if (row_id, milestone) in sent:
                continue
            body = f"{when.isoformat()} · {rule['recipient_mode']} {rule['recipient']}"
            log(f"    -> {tid} row {row_id}: [{milestone}] -> {rule['recipient']}")
            if dry_run:
                total += 1
                continue
            if recipients is None:
                recipients = rule_recipients(rule)
            delivered = False
            for rc in recipients:
                if rc["rows"] is not None and row_id not in rc["rows"]:
                    continue                      # a row this person may not open: nothing at all
                shown = label if (rc["label_ok"] and isinstance(label, str)) else None
                title, text = title_for(days_left, shown), body
                if not rc["date_ok"]:             # the reminder, without the date or the day count
                    title = f"Date reminder · {shown}" if shown else "Date reminder"
                    text = f"{rule['recipient_mode']} {rule['recipient']}"
                if notify(rc["login"], rule["kind"], title, body=text,
                          link_table_id=table_id, link_row_id=row_id,
                          tenant_id=tid, source="scan"):
                    delivered = True
            # Mark the milestone either way: a role with no members (or a stale
            # login) is a CONFIGURATION problem, and retrying it every hour would
            # only reprint the same line forever. The log above is the signal.
            mark_sent(rule["id"], row_id, milestone)
            if delivered:
                total += 1
            else:
                log(f"    ! nothing delivered for rule {rule['id']} row {row_id} "
                    f"(recipient {rule['recipient']!r} resolved to nobody)")

    log(f"notification_scan: {total} notification(s) sent"
        + (" [DRY-RUN]" if dry_run else ""))
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true",
                    help="scan and print; send nothing, write nothing")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()
    _verbose = args.verbose
    try:
        sys.exit(scan(dry_run=args.dry_run))
    except Exception as exc:
        log(f"notification_scan FAILED: {exc}")
        sys.exit(1)
