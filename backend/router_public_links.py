# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_public_links.py
# T2370: the SIGNED-IN half of the public-link surface -- mint, list, revoke and
# the field candidates of the mint dialog.
#
# WHY ITS OWN FILE. router_public_form.py held two trust surfaces (the header of
# public_form_mint.py says why that matters): routes a signed-in person calls,
# judged by their ROLE, and routes a stranger calls, judged by nothing but the
# token in the URL. T2370 is what happens when they share a file: the four
# routes here were written beside the token-only ones and inherited their
# posture -- "signed in, table in the workspace" -- with no role gate at all.
# Everything role-shaped about public links now lives here; the helpers that
# describe a link (_fields_for, _link_url, the table DDL) stay with the public
# surface and are imported, not copied.

import json
import time

from fastapi import APIRouter, Body, Depends, HTTPException, Query

from .deps import get_current_user
from .pg import pg_connect
from .tenant_context import require_table_in_tenant
from .public_form_mint import mint_link
from .public_form_uses import DEFAULT_PER_DAY, clean_per_day   # T2638
from .public_link_password import clean as clean_password   # T2733
from .router_public_form import _EDITABLE_TYPES, _ensure_table, _fields_for, _link_url, _project_form

router = APIRouter()


# T2370: these four routes used to ask only "is somebody signed in, and is the
# table in their workspace". A public link is a way to READ context fields and
# WRITE editable ones without an account (the submit runs with
# skip_edit_roles), so minting one is exactly as strong as reading and writing
# those fields -- and has to be judged by the same role gates:
#   * the table must be one the caller has a way to (table_reach),
#   * the row must be inside the caller's row boundary (404, like every read),
#   * a context field must be VISIBLE to the caller's roles,
#   * an editable or prefilled field must be visible AND editable for them.
# Owner and a designer as themselves are not narrowed (table_reach.unrestricted);
# the automation key (T852) mints through mint_link directly and is unchanged.
def _link_unrestricted(current) -> bool:
    from .table_reach import unrestricted
    return bool(unrestricted(current))


def _role_field_names(current, tid: int):
    """(hidden, read_only) field NAMES of this table for the caller's roles.
    A rule set that cannot be read REFUSES (T1422) -- "nothing is hidden" is the
    one answer this must never invent."""
    from .permissions import blocked_cols_for_request, edit_blocked_cols_for_request
    from .permissions_common import refuse_unreadable
    try:
        hidden_cols = set(blocked_cols_for_request(current, tid))
        ro_cols = set(edit_blocked_cols_for_request(current, tid))
    except HTTPException:
        raise
    except Exception:
        refuse_unreadable('router_public_links._role_field_names', tid=tid)
    hidden, read_only = set(), set()
    for f in _fields_for(tid):
        col = f"field_{f.get('id')}"
        if col in hidden_cols:
            hidden.add(f.get("name"))
        elif col in ro_cols:
            read_only.add(f.get("name"))
    return hidden, read_only


def _require_link_table(current, tid: int, row_id=None):
    """Tenant, table reach, then the row boundary -- in the order every row
    read answers them (404 cross-tenant, 403 no way to the table, 404 row)."""
    from .table_reach import require_table_reachable
    from .baserow_rows_common import _require_rows_in_scope
    require_table_in_tenant(int(tid), current["tenant_id"])
    require_table_reachable(current, int(tid))
    if row_id:
        _require_rows_in_scope(current, int(tid), [int(row_id)])


def _link_field_gate(current):
    """The mint-time role check on the resolved field lists (see mint_link)."""
    def gate(tid, editable, context, prefill_names):
        if _link_unrestricted(current):
            return
        hidden, read_only = _role_field_names(current, tid)
        if (set(context) & hidden) or ((set(editable) | set(prefill_names)) & (hidden | read_only)):
            # No field name in the answer: naming it would confirm a hidden
            # field exists under that name.
            raise HTTPException(status_code=403,
                detail="Your role cannot share one or more of these fields on a public link.")
    return gate


def _widget_configs(w):
    """(flat config, view_id) for every view of a widget -- a toggle switched on in
    any view of it is an action the person can reach on screen."""
    views = w.get('views') if isinstance(w, dict) else None
    if isinstance(views, list) and views:
        return [(v.get('typeConfig') if isinstance(v.get('typeConfig'), dict) else {},
                 v.get('viewId')) for v in views if isinstance(v, dict)]
    cfg = w.get('config') if isinstance(w, dict) else None
    return [(cfg if isinstance(cfg, dict) else {}, None)]


def _panel_offers_link(current, tid: int, mode: str) -> bool:
    """T2437 p3: does the panel give THIS caller the "Public link..." action on
    this table -- and, for a create link, a way to add a record there?

    Minting used to ask only about the table and the fields: a role that sees a
    table read-only (no editRoles set, so nothing is "read-only" field by field)
    could mint a create or update link and write through it as a stranger. The
    link is exactly as strong as the actions it replaces, so it is judged by the
    widget gates the panel itself shows them by: some widget of this table, on a
    page the caller's roles open, has allowPublicLink on and grants it to them
    (allowPublicLinkPerms), and for a create link also grants adding a row
    (allowAddRow / allowCreateRecord, the same ops the write path asks)."""
    import os
    from .permissions import gate_roles, interface_namespace, widget_op_allowed
    from .tenant_paths import sidebar_config_dir, page_configs_dir
    from .pageconfig_schema import normalize_page_config
    from .occurrences import occurrences_from_config, menu_pages_for_roles
    from .add_targets import resolve_add_actions
    from .permissions_common import refuse_unreadable
    tenant = current.get("tenant_id")
    ns = interface_namespace(current, 0)
    roles = gate_roles(current)
    try:
        with open(os.path.join(sidebar_config_dir(tenant, ns), "full_config.json"),
                  encoding="utf-8") as f:
            full = json.load(f)
    except FileNotFoundError:
        return False
    except (OSError, ValueError):
        refuse_unreadable("router_public_links._panel_offers_link", tid=tid)

    def grants(w):
        for cfg, vid in _widget_configs(w):
            if cfg.get("allowPublicLink") is not True:
                continue
            if not widget_op_allowed(current, w, "allowPublicLink", None, vid):
                continue
            if mode != "create":
                return True
            acts = resolve_add_actions(cfg)
            if (acts["addRow"] and widget_op_allowed(current, w, "allowAddRow", "allowAdd", vid)) \
                    or (acts["createRecord"]
                        and widget_op_allowed(current, w, "allowCreateRecord", "allowAdd", vid)):
                return True
        return False

    pdir = page_configs_dir(tenant, ns)
    for p in menu_pages_for_roles(full, roles):
        safe = "".join(c for c in p["pageId"] if c.isalnum() or c in "-_")
        path = os.path.join(pdir, safe + ".json") if safe else None
        if not path or not os.path.exists(path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                cfg = normalize_page_config(json.load(f))
        # silent-ok: one unreadable page grants nothing; the answer can only get narrower
        except (OSError, ValueError):
            continue
        if occurrences_from_config(cfg, int(tid), roles, grants):
            return True
    return False


def _require_panel_link_right(current, tid: int, mode: str):
    if _link_unrestricted(current):
        return
    if not _panel_offers_link(current, tid, mode):
        raise HTTPException(status_code=403, detail=(
            "Your role cannot create public links that add records to this table."
            if mode == "create" else
            "Your role cannot create public links for this table."))


def _int_or_0(v) -> int:
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return 0


def gate_link(current, body):
    """May THIS person make this link: table, record, the panel's action, the row boundary.
    Also asked before the assistant shows the settings (T2580, ai_links)."""
    tid = _int_or_0(body.get("tableId"))
    if tid:
        mode = str(body.get("mode") or "update").strip().lower()
        _require_link_table(current, tid, _int_or_0(body.get("rowId")) if mode == "update" else None)
        _require_panel_link_right(current, tid, mode)   # T2437 p3
        if mode == "create" and body.get("allowUpsert"):
            # T2402: an upsert link lets a stranger overwrite ANY row matching the key,
            # so the minter must not be bounded by a row scope on this table.
            from .row_scope import row_scope_ids
            if row_scope_ids(tid, current) is not None:
                raise HTTPException(status_code=403, detail=(
                    "Your role sees only some rows of this table, so it cannot create "
                    "a public link that updates existing records."))


@router.post("/api/public-links")
def create_public_link(body: dict = Body(...), current=Depends(get_current_user)):
    login = ((current.get("session") or {}).get("login") or "").strip().lower()
    gate_link(current, body)
    return mint_link(current["tenant_id"], login, body, field_gate=_link_field_gate(current))




@router.get("/api/public-links")
def list_public_links(tableId: int = Query(...), rowId: int = Query(None),
                      mode: str = Query("update"), current=Depends(get_current_user)):
    _ensure_table()
    md = "create" if str(mode).strip().lower() == "create" else "update"
    # T2370: the list hands out working URLs, so it is gated like the mint.
    _require_link_table(current, int(tableId), rowId if md == "update" else None)
    _require_panel_link_right(current, int(tableId), md)   # T2460 (R2-13): the right to share, as at the mint
    _open = _link_unrestricted(current)
    _hidden, _read_only, _scope, _row_bound = set(), set(), None, False
    if not _open:
        from .row_scope import row_scope_ids
        _row_bound = md == "create" and row_scope_ids(int(tableId), current) is not None
        from .baserow_rows_common import _row_scope_ids
        _hidden, _read_only = _role_field_names(current, int(tableId))
        _scope = _row_scope_ids(int(tableId), current) if md == "update" else None
    cols = ("id, token, row_id, editable_fields, context_fields, label, expires_at, "
            "single_use, used_at, revoked_at, use_count, created_by, created_at, max_uses, "
            "form_id, require_login, allow_upsert, prefill, max_per_day, password_hash")
    # T2718: every link that still works is listed; only the ended ones are cut at 100
    live = ("(revoked_at IS NULL AND (expires_at IS NULL OR expires_at >= now())"
            " AND NOT (coalesce(single_use, false) AND used_at IS NOT NULL)"
            " AND (mode <> 'create' OR max_uses IS NULL OR coalesce(use_count, 0) < max_uses))")
    q = "FROM panel.form_links WHERE tenant_id=%s AND table_id=%s AND mode=%s"
    args = [current["tenant_id"], int(tableId), md]
    if rowId is not None:
        q += " AND row_id=%s"
        args.append(int(rowId))
    q = (f"SELECT {cols} FROM (SELECT {cols}, {live} AS live, "
         f"row_number() OVER (PARTITION BY {live} ORDER BY created_at DESC) AS n {q}) AS l "
         "WHERE live OR n <= 100 ORDER BY created_at DESC")
    try:
        conn = pg_connect(connect_timeout=5)
        try:
            with conn.cursor() as cur:
                cur.execute(q, args)
                rows = cur.fetchall()
        finally:
            conn.close()
    except Exception as exc:
        print(f"[T831] list failed: {exc}")
        raise HTTPException(status_code=500, detail="Could not list links.")
    out = []
    forms = {}   # form id -> its lists as the link serves them now
    now = time.time()
    for r in rows:
        (lid, token, row_id, ef, cf, label, exp, su, used, rev, cnt, by, created, mx, fid,
         rlog, aups, pf, mpd, has_pw) = r
        unread = False
        if isinstance(ef, str):
            try: ef = json.loads(ef)
            except ValueError: ef, unread = [], True
        if isinstance(cf, str):
            try: cf = json.loads(cf)
            except ValueError: cf, unread = [], True
        if not _open:
            if unread:   # T2464: [] passed the hidden-field question below, and the URL went out
                continue
            # A link the caller could not have minted is not listed: its URL
            # would read a hidden field, write a read-only one, or reach a row
            # outside the caller's boundary.
            if _scope is not None and row_id is not None and int(row_id) not in _scope:
                continue
            if isinstance(pf, str):
                try: pf = json.loads(pf)
                except ValueError: continue   # unreadable prefill: not listed
            if fid and rev is None:
                if fid not in forms:
                    forms[fid] = _project_form(current["tenant_id"], int(tableId), fid)
                live_form = forms[fid] or {"editable": [], "locked": [], "unsupported_free": []}
                if (set(live_form["editable"]) & (_hidden | _read_only)) or (
                        ({n for n, _c in live_form["locked"]} | set(live_form["unsupported_free"])) & _hidden):
                    continue
            if (set(cf or []) & _hidden) or ((set(ef or []) | set(pf or {})) & (_hidden | _read_only)):
                continue
            # T2460 (R2-13): an upsert link writes into ANY matching row, so a role
            # bounded by rows cannot mint one (T2402) -- nor be handed someone's.
            if aups and _row_bound:
                continue
        state = ("revoked" if rev is not None
                 else "used" if (su and used is not None)
                 else "exhausted" if (md == "create" and mx is not None and (cnt or 0) >= mx)
                 else "expired" if (exp is not None and exp.timestamp() < now)
                 else "active")
        out.append({
            "id": lid, "rowId": row_id, "label": label,
            "editableFields": ef or [], "contextFields": cf or [],
            "expiresAt": exp.isoformat() if exp else None,
            "singleUse": bool(su), "useCount": cnt, "maxUses": mx, "state": state,
            "formId": fid, "requireLogin": bool(rlog), "allowUpsert": bool(aups),
            "maxPerDay": mpd or DEFAULT_PER_DAY,
            "hasPassword": bool(has_pw),   # T2733: that there is one, never which
            "createdBy": by, "createdAt": created.isoformat() if created else None,
            "url": _link_url(current["tenant_id"], token) if state == "active" else None,
        })
    return {"links": out}


def _change_own_link(link_id: int, current, change: str, args=()):
    """T2370: the AUTHOR of a link, the owner, or a designer as themselves.
    Anybody else used to be able to switch off a colleague's link by counting
    ids. A link on a table or row the caller has no way to answers 404, the
    same as a link that does not exist."""
    _ensure_table()
    login = ((current.get("session") or {}).get("login") or "").strip().lower()
    try:
        conn = pg_connect(connect_timeout=5)
        try:
            with conn, conn.cursor() as cur:
                cur.execute(
                    "SELECT table_id, mode, row_id, created_by FROM panel.form_links "
                    "WHERE id=%s AND tenant_id=%s AND revoked_at IS NULL",
                    (int(link_id), current["tenant_id"]))
                found = cur.fetchone()
        finally:
            conn.close()
    except Exception as exc:
        print(f"[T831] link lookup failed: {exc}")
        raise HTTPException(status_code=500, detail="Could not change the link.")
    if not found:
        raise HTTPException(status_code=404, detail="Link not found.")
    if not _link_unrestricted(current):
        l_tid, l_mode, l_row, l_by = found
        try:
            _require_link_table(current, int(l_tid), l_row if l_mode == "update" else None)
        except HTTPException as exc:
            if exc.status_code in (403, 404):
                raise HTTPException(status_code=404, detail="Link not found.")
            raise
        if not login or (l_by or "").strip().lower() != login:
            raise HTTPException(status_code=403,
                detail="Only the person who created this link, an owner or a designer can change it.")
    try:
        conn = pg_connect(connect_timeout=5)
        try:
            with conn, conn.cursor() as cur:
                cur.execute(
                    f"UPDATE panel.form_links SET {change} "
                    "WHERE id=%s AND tenant_id=%s AND revoked_at IS NULL RETURNING id",
                    (*args, int(link_id), current["tenant_id"]))
                hit = cur.fetchone()
        finally:
            conn.close()
    except Exception as exc:
        print(f"[T831] link change failed: {exc}")
        raise HTTPException(status_code=500, detail="Could not change the link.")
    if not hit:
        raise HTTPException(status_code=404, detail="Link not found.")
    return {"ok": True}


@router.post("/api/public-links/{link_id}/revoke")
def revoke_public_link(link_id: int, current=Depends(get_current_user)):
    return _change_own_link(link_id, current, "revoked_at=now()")


@router.post("/api/public-links/{link_id}/max-per-day")
def set_link_max_per_day(link_id: int, body: dict = Body(...), current=Depends(get_current_user)):
    """T2638: the daily ceiling of a link that exists; empty = back to the default."""
    n = clean_per_day(body.get("maxPerDay"))
    _change_own_link(link_id, current, "max_per_day=%s", (n,))
    return {"ok": True, "maxPerDay": n or DEFAULT_PER_DAY}


@router.post("/api/public-links/{link_id}/password")
def set_link_password(link_id: int, body: dict = Body(...), current=Depends(get_current_user)):
    """T2733: set, change or (empty) remove the password of a link that exists."""
    hashed = clean_password(body.get("password"))
    _change_own_link(link_id, current, "password_hash=%s", (hashed,))
    return {"ok": True, "hasPassword": hashed is not None}


@router.get("/api/public-links/fields")
def public_link_field_candidates(tableId: int = Query(...), current=Depends(get_current_user)):
    """Field candidates for the mint UI, served by the SAME rules the mint
    endpoint enforces (single source of truth). The modal keeps NO client-side
    mirror of _EDITABLE_TYPES: the T831 launch bug was exactly such a mirror,
    reading /api/baserow fields ({"fields":[{model,...}]}) with the Baserow REST
    vocabulary (type/read_only) -- shape mismatch, every candidate list empty."""
    _ensure_table()
    tid = int(tableId)
    _require_link_table(current, tid)   # T2370: tenant + a way to the table
    hidden, read_only = (set(), set()) if _link_unrestricted(current) else _role_field_names(current, tid)
    out = []
    for f in _fields_for(tid):
        if f.get("name") in hidden:
            continue   # T2370: a field the role may not see is not offered, by name either
        t = f.get("type")
        editable = bool(not f.get("read_only") and t in _EDITABLE_TYPES
                        and f.get("name") not in read_only)
        out.append({
            "name": f.get("name"),
            "type": t,
            "primary": bool(f.get("primary")),
            "editable": editable,
            "context": t != "password",
            "prefill": bool(editable and t != "boolean"),
        })
    return {"fields": out}
