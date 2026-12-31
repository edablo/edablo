# SPDX-License-Identifier: AGPL-3.0-or-later
"""T2434 -- an "All tables" Baserow key takes in a new table by itself.

Since T2438 "All tables" is written as an explicit list of the tenant's tables
(Baserow has no "workspace minus the users table" row). That list is frozen at
the moment of the save, so a table created afterwards -- in the panel, in
Baserow's own UI, by a template or by n8n -- was out of reach for the n8n key
until somebody re-saved it. Measured on northwind: eight new tables in sixty days,
three of them used by an n8n workflow (T2434 part A).

What this does, every _INTERVAL_S seconds:
  * only REGISTERED tokens (panel.api_tokens) whose owner chose "All tables"
    (all_tables = true) are touched; a narrowed key never grows, an unknown
    intent (NULL, rows older than T2434) is left alone;
  * the target is router_tokens._safe_scopes(tenant, perms, None): every table
    of the tenant's bases MINUS platform_tables.hidden_table_ids() -- the users
    table and control-plane tables are never added, and are removed if found;
  * only the enabled operations are rewritten, and only when the set differs;
  * one row in the audit log per changed key.

LIVE and beta share one Postgres, so both processes run the loop and a
transaction-level advisory lock lets one of them do a given round.
"""
import asyncio

from fastapi import HTTPException

from .pg import pg_connect
from .observability.swallow import swallow

_INTERVAL_S = 120
_LOCK_KEY = 2434_0001


def _registered_all_tables():
    """[(tenant_id, baserow_token_id, workspace_id, name)] of "All tables" keys."""
    from .router_tokens import _ensure_tokens_table, _TOKENS_TBL
    _ensure_tokens_table()
    conn = pg_connect(connect_timeout=5)
    try:
        with conn.cursor() as cur:
            cur.execute(f"SELECT tenant_id, baserow_token_id, workspace_id, name "
                        f"FROM {_TOKENS_TBL} WHERE all_tables IS TRUE ORDER BY id")
            return cur.fetchall()
    finally:
        conn.close()


def _still_all_tables(btid):
    """Re-read just before the write: the owner may have narrowed it meanwhile."""
    from .router_tokens import _TOKENS_TBL
    conn = pg_connect(connect_timeout=5)
    try:
        with conn.cursor() as cur:
            cur.execute(f"SELECT bool_and(all_tables IS TRUE) FROM {_TOKENS_TBL} "
                        f"WHERE baserow_token_id=%s", (btid,))
            return bool((cur.fetchone() or [False])[0])
    finally:
        conn.close()


def plan(tenant_id, perms, scopes, target):
    """{op: (added, removed)} for the enabled ops whose live table set differs
    from `target` ({op: [table ids]}). A whole-workspace row (None) is reported
    as a change too: it reaches the hidden tables."""
    out = {}
    for op, want in target.items():
        if not (perms or {}).get(op):
            continue
        live = (scopes or {}).get(op)
        live_set = None if live is None else {int(t) for t in live}
        want_set = set(want)
        if live_set != want_set:
            out[op] = (sorted(want_set - (live_set or set())), sorted((live_set or set()) - want_set))
    return out


def sync_once():
    """One round. Returns [(tenant, token id, {op: (added, removed)})] changed."""
    from . import baserow_identity, audit
    from .router_tokens import _safe_scopes
    from .platform_tables import hidden_table_ids
    changed = []
    lock = pg_connect(connect_timeout=5)
    try:
        with lock.cursor() as cur:
            cur.execute("SELECT pg_try_advisory_lock(%s)", (_LOCK_KEY,))
            if not cur.fetchone()[0]:
                return changed
        try:
            perms_by_ws, scopes_by_ws = {}, {}
            for tenant, btid, ws, name in _registered_all_tables():
                if ws not in perms_by_ws:
                    perms_by_ws[ws] = baserow_identity.get_workspace_token_permissions(int(ws))
                    scopes_by_ws[ws] = baserow_identity.get_workspace_token_scopes(int(ws))
                perms = perms_by_ws[ws].get(int(btid))
                if not perms or not any(perms.values()):
                    continue
                try:
                    target = _safe_scopes(tenant, perms, None)
                except HTTPException as e:   # a tenant with no table left: leave the key as it is
                    swallow("token_scope_sync.no_tables", tenant=tenant, detail=str(e.detail))
                    continue
                hidden = hidden_table_ids(tenant)
                if any(set(t) & hidden for t in target.values()):   # never, by construction
                    raise RuntimeError(f"token_scope_sync: hidden table in target for {tenant}")
                diff = plan(tenant, perms, scopes_by_ws[ws].get(int(btid)), target)
                if not diff or not _still_all_tables(int(btid)):
                    continue
                now = baserow_identity.get_workspace_token_permissions(int(ws)).get(int(btid))
                if now != perms:   # saved since this round began: the next round reads it afresh
                    continue
                baserow_identity.set_token_permissions(int(btid), perms, target)
                audit.log_change("api_token.scope_sync", None, None,
                                 {"name": name, "baserow_token_id": int(btid), "tenant": tenant,
                                  "changes": {op: {"added": a, "removed": r}
                                              for op, (a, r) in diff.items()}},
                                 current={"tenant_id": tenant, "session": {"login": "token-scope-sync"}},
                                 source="tokens")
                changed.append((tenant, int(btid), diff))
        finally:
            with lock.cursor() as cur:
                cur.execute("SELECT pg_advisory_unlock(%s)", (_LOCK_KEY,))
    finally:
        lock.close()
    return changed


async def start_loop():
    while True:
        await asyncio.sleep(_INTERVAL_S)
        try:
            done = await asyncio.to_thread(sync_once)
            for tenant, btid, diff in done:
                print(f"[T2434] token {btid} ({tenant}) scope sync: {diff}")
        except Exception as e:   # noqa: BLE001 -- the loop must outlive one bad round
            swallow("token_scope_sync.start_loop", err=str(e))
