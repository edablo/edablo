# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/alert_recipients.py -- WHO gets a tenant's automation alerts (T1062 / T1063).
#
# The recipient used to be whatever owner_email() happened to find first in alphabetical
# order, which is exactly how a dead address ended up owning sandbox's alerts (T1059).
# It is an explicit setting now, and this module is the ONE place that reads or writes
# it: the Customers panel (router_customers) and the cron producer
# (scripts/automation_alert_scan) both come through here, so the panel cannot show one
# answer while the scan quietly uses another.
#
# Precedence itself lives in the producer (resolve_recipient): per-workflow override,
# then the per-tenant row kept here, then the owner fallback below.

from contextlib import closing
from .pg import pg_connect
from .observability.swallow import swallow
from .mailer import looks_like_email


def _conn():
    """Admin connection; never inherits a snapshot search_path (snapshot_manager rule)."""
    return pg_connect(_apply_snapshot=False, connect_timeout=10)


def ensure_table(cur):
    cur.execute("CREATE SCHEMA IF NOT EXISTS panel")
    cur.execute("""
        CREATE TABLE IF NOT EXISTS panel.automation_alert_tenant_prefs (
            tenant_id text PRIMARY KEY,
            email     text NOT NULL DEFAULT ''
        )
    """)


def get_all() -> dict:
    """{tenant_id: email} for every tenant with an explicit recipient. One query and no
    Baserow read, which is why the Customers roster can carry it on every load."""
    with closing(_conn()) as conn, conn:
        with conn.cursor() as cur:
            ensure_table(cur)
            cur.execute("SELECT tenant_id, email FROM panel.automation_alert_tenant_prefs")
            out = {str(r[0] or "").strip().lower(): (r[1] or "").strip()
                   for r in cur.fetchall()}
        conn.commit()
    return {k: v for k, v in out.items() if k and v}


def get(tenant_id: str) -> str:
    return get_all().get(str(tenant_id or "").strip().lower(), "")


def set_recipient(tenant_id: str, email: str) -> str:
    """Set -- or clear, with an empty email -- a tenant's alert recipient; returns what
    was stored. Raises ValueError on something that cannot be an address: the point of
    having a form at all is that a typo must not silently become the recipient of every
    alert that tenant will ever raise."""
    tid = str(tenant_id or "").strip().lower()
    if not tid:
        raise ValueError("tenant_id is required")
    addr = str(email or "").strip().lower()
    if addr and not looks_like_email(addr):
        raise ValueError("That does not look like an e-mail address")
    with closing(_conn()) as conn, conn:
        with conn.cursor() as cur:
            ensure_table(cur)
            if addr:
                cur.execute("""
                    INSERT INTO panel.automation_alert_tenant_prefs (tenant_id, email)
                    VALUES (%s, %s)
                    ON CONFLICT (tenant_id) DO UPDATE SET email = EXCLUDED.email
                """, (tid, addr))
            else:
                cur.execute("DELETE FROM panel.automation_alert_tenant_prefs"
                            " WHERE tenant_id = %s", (tid,))
        conn.commit()
    return addr


def active_owner_emails(tenant_id: str) -> list:
    """The company's active owners, in the order the product picks "the" owner:
    alphabetical by address. Raises when the user store cannot be read.
    Reads `roles` as well as `role`, so a tenant using the list shape is not
    silently treated as ownerless."""
    from .tenant_users import list_tenant_users
    owners = []
    for u in list_tenant_users(tenant_id) or []:
        if not u.get("active"):
            continue
        roles = u.get("roles") or ([u.get("role")] if u.get("role") else [])
        if not any("owner" in str(r or "").lower() for r in roles):
            continue
        em = (u.get("email") or "").strip()
        if em:
            owners.append(em)
    owners.sort(key=str.lower)   # noqa: collation -- e-mail addresses, not labels
    return owners


def owner_fallback(tenant_id: str):
    """(email, active_owner_count) -- who receives alerts when nothing is set.

    The alphabetically first active owner. That is a TIE-BREAK, not an intent, so the
    count comes back with it: it is what lets the caller say out loud that a choice was
    made for it. ("", 0) when there is no active owner, or when the user store is
    unavailable -- a scanner must never fail a tenant over a lookup.
    """
    try:
        owners = active_owner_emails(tenant_id)
    except Exception:
        # T1300: kept total on purpose (a scanner must never fail a tenant over a
        # lookup), but ("", 0) also means "this tenant has no owner" -- a silent
        # outage would look exactly like that, so the fallback is counted.
        swallow("alert_recipients.owner_fallback", tenant=tenant_id)
        return "", 0
    return (owners[0], len(owners)) if owners else ("", 0)
