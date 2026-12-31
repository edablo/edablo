# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/public_form_mint.py
# T1533: MINTING a public form link -- the AUTHORISED half of the public-form
# surface, moved out of router_public_form.py.
#
# WHY THIS IS A SEAM AND NOT A SHUFFLE, and I would cut it with no size gate in
# sight: one file was holding TWO TRUST SURFACES. Minting is done by a signed-in
# owner or by a tenant automation key (T852); reading and submitting a form is
# done by a STRANGER with no account, authorised by nothing but the token in the
# URL. Those two want opposite things from every line they share -- the mint path
# wants helpful errors naming the field it rejected, the public path collapses
# every failure into one generic 404 so nothing can be enumerated. Keeping them
# apart is what stops a helpful message being added on the wrong side of that
# line. (It also freed the room slice 2 needed, but that is a consequence, not
# the reason -- a seam taken only to make room is the artificial one this
# project's own gate message warns about.)
#
# T852: the automation-key endpoints mint through here too --
# `router_public_form` calls `mint_link()` for both the browser and the key.
# Anyone arriving from the automation side looking for the mint core: this is it.
#
# The helpers are imported INSIDE the function, deliberately. router_public_form
# imports this module at load time, so a module-level import back would be a
# cycle; the deferred form is the pattern baserow_admin and pdf_instruments
# already use here, and it keeps ONE copy of each helper rather than a second set
# that would drift from the public path's.

import json
import secrets

from fastapi import HTTPException

from .pg import pg_connect
from .validate import validate_write
from .tenant_context import require_table_in_tenant
from .tenant_ids import request_int   # T2513
from .tenant_paths import NS_DRAFT


def check_link(tenant_id: str, body: dict, field_gate=None) -> dict:
    """Everything a mint refuses, and the settings as they will be stored. Writes
    nothing: the assistant (T2580, ai_links) shows a link with it before the person
    creates one.

    T2370: `field_gate(table_id, editable, context, prefill_names)` is the
    caller's ROLE check, run on the field lists AS THEY WILL BE STORED -- after a
    designed form has been projected, which is the only place those lists exist.
    The session endpoint passes one (it raises 403); the automation key passes
    none and mints exactly as before."""
    # Deferred (see the header): these live with the PUBLIC surface and are
    # shared, not duplicated.
    from .router_public_form import (
        _EDITABLE_TYPES, _ensure_table, _fields_for, _load_form, _project_form, _row_for,
    )
    _ensure_table()
    mode = str(body.get("mode") or "update").strip().lower()
    if mode not in ("update", "create"):
        raise HTTPException(status_code=400, detail="Unknown mode.")
    tid = request_int(body.get("tableId") or 0, "tableId")
    if not tid:
        raise HTTPException(status_code=400, detail="tableId is required.")
    require_table_in_tenant(tid, tenant_id)

    row_id = request_int(body.get("rowId") or 0, "rowId")
    if mode == "update" and not row_id:
        raise HTTPException(status_code=400, detail="rowId is required for an update link.")

    form_id = (str(body.get("formId") or "").strip() or None)
    editable = [str(x) for x in (body.get("editableFields") or []) if str(x).strip()]
    context = [str(x) for x in (body.get("contextFields") or []) if str(x).strip()]
    proj = None
    if form_id:
        # T846: a designed form owns the field set. The stored lists below are a
        # DISPLAY snapshot for the manager only -- runtime re-projects the LIVE
        # form on every request, so form edits propagate without a re-mint.
        proj = _project_form(tenant_id, tid, form_id)
        if not proj:
            # T928: the modal lists the DRAFT forms a designer sees, the mint
            # resolves live -- so the same id can sit on screen and be missing
            # here. A bare "not found" for a form the owner is looking at is a
            # dead end; name the real state instead. (Third instance of the
            # T873/T882 class: write goes to draft, a server reader takes live.)
            if _load_form(tenant_id, tid, form_id, NS_DRAFT):
                raise HTTPException(status_code=400,
                    detail="This form is not published yet - publish the interface to use it on a public link.")
            raise HTTPException(status_code=404, detail="Form not found.")
        if proj["has_current_user"]:
            raise HTTPException(status_code=400,
                detail="This form uses a Current user field - not available on public links.")
        if not proj["editable"]:
            raise HTTPException(status_code=400,
                detail="This form has no publicly editable fields (all locked or of unsupported types).")
        editable = list(proj["editable"])
        context = [n for n, _cfg in proj["locked"]] + list(proj["unsupported_free"])
    else:
        if not editable:
            raise HTTPException(status_code=400, detail="Pick at least one editable field.")
        by_name = {f.get("name"): f for f in _fields_for(tid)}
        for name in editable:
            f = by_name.get(name)
            if not f:
                raise HTTPException(status_code=400, detail=f"Unknown field: {name}")
            if f.get("read_only") or f.get("type") not in _EDITABLE_TYPES:
                raise HTTPException(status_code=400,
                    detail=f"Field type not supported for public editing: {name}")
        for name in context:
            if name not in by_name:
                raise HTTPException(status_code=400, detail=f"Unknown field: {name}")

    # T832: server-side prefill (create mode only). Validated + normalized at
    # MINT time via validate_write -- a bad prefill fails HERE, in front of the
    # owner, never in front of the client.
    prefill = {}
    if mode == "create" and not form_id:
        raw = body.get("prefill") or {}
        if not isinstance(raw, dict):
            raise HTTPException(status_code=400, detail="prefill must be an object.")
        for name, val in raw.items():
            f = by_name.get(str(name))
            if not f:
                raise HTTPException(status_code=400, detail=f"Unknown prefill field: {name}")
            if f.get("read_only") or f.get("type") not in _EDITABLE_TYPES:
                raise HTTPException(status_code=400,
                    detail=f"Field type not supported for prefill: {name}")
            if str(name) in editable:
                raise HTTPException(status_code=400,
                    detail=f"Field cannot be both editable and prefilled: {name}")
            prefill[str(name)] = val
        if field_gate is not None:   # T2717: before any value is compared with stored rows
            field_gate(tid, list(editable), list(context), list(prefill.keys()))
        if prefill:
            # T1756: judged with NO role, for the same reason the submission is
            # (router_public_form) -- a prefill is a value a STRANGER will carry,
            # so it must clear the rules written for '*' rather than borrow the
            # minter's. Mint-time is also the only moment this can be said before
            # the URL leaves the building.
            verr = validate_write(tid, prefill, tenant_id, roles=None)
            if verr:
                raise HTTPException(status_code=422, detail=verr)

    # T1165: upsert over a public link is an EXPLICIT per-link decision, taken
    # at the moment somebody hands this URL to the internet -- not inherited from
    # the form's "Match on", which exists for the panel. Refusing loudly here
    # (rather than accepting the flag and quietly doing nothing) is the point:
    # a link minted believing it de-duplicates, and silently not doing so, is
    # worse than one that never claimed to.
    allow_upsert = bool(body.get("allowUpsert", False))
    if allow_upsert:
        if mode != "create":
            raise HTTPException(status_code=400,
                detail="Matching an existing record applies to create links only.")
        if not form_id:
            raise HTTPException(status_code=400,
                detail="Matching an existing record needs a designed form - pick one first.")
        if not proj.get("upsertKey"):
            raise HTTPException(status_code=400,
                detail='This form has no "Match on" field set. Open the form designer, '
                       "choose the field to match on, publish, then mint the link again.")
        if proj["upsertKey"] not in editable:
            # A key the visitor cannot type is a key that can never match: the
            # link would insert every time while claiming otherwise.
            raise HTTPException(status_code=400,
                detail=f'The "Match on" field ({proj["upsertKey"]}) is not fillable on this '
                       "form, so a submission could never match. Unlock it or pick another key.")

    if field_gate is not None and not (mode == "create" and not form_id):   # asked above otherwise
        field_gate(tid, list(editable), list(context), list(prefill.keys()))

    max_uses = None
    if mode == "create":
        mu = body.get("maxUses")
        if mu not in (None, ""):
            try:
                max_uses = max(1, int(mu))
            except (TypeError, ValueError):
                raise HTTPException(status_code=400, detail="maxUses must be a number.")

    from .public_form_uses import clean_per_day   # T2638: both modes; None = the default
    per_day = clean_per_day(body.get("maxPerDay"))
    from .public_link_password import clean as clean_password   # T2733
    password_hash = clean_password(body.get("password"))
    try:
        ttl_h = int(body.get("ttlHours") or 24)
    except (TypeError, ValueError):
        ttl_h = 24
    ttl_h = max(1, min(ttl_h, 24 * 365))
    single_use = bool(body.get("singleUse", True)) if mode == "update" else False
    require_login = bool(body.get("requireLogin", False))   # T851: both modes
    label = (str(body.get("label") or "").strip() or None)
    if label and len(label) > 120:
        label = label[:120]
    if form_id and not label:
        label = ((proj.get("name") or "").strip()[:120] or None)   # form name as default

    if mode == "update" and not _row_for(tid, row_id):
        raise HTTPException(status_code=404, detail="Row not found.")

    return {"tid": tid, "mode": mode, "row_id": row_id if mode == "update" else None,
            "form_id": form_id, "form_name": (proj.get("name") if proj else None),
            "editable": editable, "context": context, "prefill": prefill, "label": label,
            "ttl_h": ttl_h, "single_use": single_use, "max_uses": max_uses,
            "require_login": require_login, "allow_upsert": allow_upsert, "max_per_day": per_day,
            "password_hash": password_hash}


def mint_link(tenant_id: str, login: str, body: dict, field_gate=None) -> dict:
    """Shared mint core -- the panel modal and the automation endpoint (T852)
    both land here. The CALLER owns authentication (session or automation key);
    check_link validates, this inserts. `login` becomes created_by = the identity
    anonymous submits are attributed to."""
    from .router_public_form import _link_url
    ln = check_link(tenant_id, body, field_gate)
    token = secrets.token_urlsafe(32)
    try:
        conn = pg_connect(connect_timeout=5)
        try:
            with conn, conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO panel.form_links (token, tenant_id, table_id, mode, row_id, "
                    "  editable_fields, context_fields, label, expires_at, single_use, "
                    "  created_by, prefill, max_uses, form_id, require_login, allow_upsert, made_from, max_per_day, "
                    "  password_hash) "
                    "VALUES (%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s, "
                    "        now() + make_interval(hours => %s), %s, %s, %s::jsonb, %s, %s, %s, %s, %s, %s, %s) "
                    "RETURNING id, expires_at",
                    (token, tenant_id, ln["tid"], ln["mode"], ln["row_id"],
                     json.dumps(ln["editable"]), json.dumps(ln["context"]), ln["label"],
                     ln["ttl_h"], ln["single_use"], login, json.dumps(ln["prefill"]),
                     ln["max_uses"], ln["form_id"], ln["require_login"], ln["allow_upsert"],
                     str(body.get("card") or "")[:32] or None, ln["max_per_day"], ln["password_hash"]))
                link_id, exp = cur.fetchone()
        finally:
            conn.close()
    except HTTPException:
        raise
    except Exception as exc:
        print(f"[T831] mint failed: {exc}")
        raise HTTPException(status_code=500, detail="Could not create the link.")
    return {"id": link_id, "token": token, "url": _link_url(tenant_id, token),
            "expiresAt": exp.isoformat() if exp else None}
