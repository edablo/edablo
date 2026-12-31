# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/router_public_form.py
# T831+T832: Public form links -- no-login access via an expiring opaque token.
# Two modes on one mechanism:
#   mode='update' (T831): the link pins ONE row; the client edits a whitelist.
#   mode='create' (T832): the link pins a TABLE; each submit creates a new row
#                         (multi-respondent), with a server-side PREFILL map the
#                         client can neither see beyond display nor override,
#                         and an optional max_uses cap.
#
# Surfaces:
#   AUTHED (panel user):  POST /api/public-links            mint a link
#                         GET  /api/public-links            list links (row / mode scoped)
#                         POST /api/public-links/{id}/revoke
#   PUBLIC (token only):  GET  /api/public-form/{token}     form definition (+ values)
#                         POST /api/public-form/{token}     submit -> validate -> PATCH/create
#
# Security model: the token IS the authorization (invite_tokens pattern --
# opaque 256-bit urlsafe secret). The link row pins tenant/table(/row) and a
# field WHITELIST; the public surface never returns or accepts anything outside
# it. Prefill lives ONLY server-side (never in the URL, merged after the
# whitelist filter, prefill wins). Invalid / expired / revoked / consumed /
# exhausted tokens all collapse into ONE generic 404 (no state enumeration).
# Host is cross-checked against the link's tenant. Writes ride the SAME chain
# as panel edits (validate_write -> _br_as_user PATCH, or create_row_core for
# creates) attributed to the link creator; audit carries form_link provenance.
#
# Storage: panel.form_links (ensure-on-first-use, comments.py pattern; the two
# ALTERs below upgrade a T831-era table in place -- idempotent).

import json
import threading
import time

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request

from .deps import get_current_user
from .tenant_context import request_host, require_table_in_tenant, tenant_id_from_host
from .tenant_ids import request_int   # T2513
from .tenant_manager import get_tenant
from .permissions import can_design, interface_namespace
from .tenant_paths import NS_LIVE   # T1533: NS_DRAFT left with the mint core
from .baserow_client import _br_read, _br_as_user
from .audit import log_change
from .validate import validate_write
from .limits import RateLimiter, ip_key   # T2443
from .pg import pg_connect
from . import public_form_free as _free, public_form_guard as _guard, public_form_uses as _uses   # T2744, T2638
from . import public_link_password as _password   # T2733
from .public_form_uses import (_bump_use_count, _claim_create_use, _claim_single_use,
                               _release_create_use, _release_single_use)
from .public_form_visibility import (hidden_public_fields, _required_errors, _rules_payload)   # T1533 slice 2: server half of visibleWhen
from .file_size_limits import limits_of   # T2705
from .public_form_defaults import _lock_value, _show_locked, _create_default, _field_default, _field_meta_for   # T2176
from .public_link_author import author_write_gate, log_refused_save, update_author_wall   # T2393, T2460
from .field_meta_schema import _norm_field_meta_entry   # T2266: legacy pastDates -> dateAllowance

router = APIRouter()

# ── storage ──────────────────────────────────────────────────────
_DDL = """
CREATE SCHEMA IF NOT EXISTS panel;
CREATE TABLE IF NOT EXISTS panel.form_links (
    id              bigserial PRIMARY KEY,
    token           text        NOT NULL UNIQUE,
    tenant_id       text        NOT NULL,
    table_id        integer     NOT NULL,
    mode            text        NOT NULL DEFAULT 'update',   -- 'update' | 'create'
    row_id          integer,                                 -- update mode: the pinned row
    editable_fields jsonb       NOT NULL,                    -- [field title, ...] whitelist
    context_fields  jsonb       NOT NULL DEFAULT '[]',       -- read-only titles shown to the client
    label           text,
    expires_at      timestamptz NOT NULL,
    single_use      boolean     NOT NULL DEFAULT false,
    used_at         timestamptz,                             -- set when a single-use link is consumed
    use_count       integer     NOT NULL DEFAULT 0,
    revoked_at      timestamptz,
    created_by      text        NOT NULL,                    -- panel login; write attribution
    created_at      timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE panel.form_links ADD COLUMN IF NOT EXISTS prefill  jsonb   NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE panel.form_links ADD COLUMN IF NOT EXISTS max_uses integer;
ALTER TABLE panel.form_links ADD COLUMN IF NOT EXISTS form_id  text;
ALTER TABLE panel.form_links ADD COLUMN IF NOT EXISTS require_login boolean NOT NULL DEFAULT false;
-- T1165: upsert on the PUBLIC link is opt-in PER LINK, never inherited from the
-- form's "Match on". Default false, so every link minted before this column
-- existed keeps inserting exactly as it did.
ALTER TABLE panel.form_links ADD COLUMN IF NOT EXISTS allow_upsert boolean NOT NULL DEFAULT false;
-- T2584: the card of the assistant the link was made from; NULL = made elsewhere.
ALTER TABLE panel.form_links ADD COLUMN IF NOT EXISTS made_from text;
-- T2638: submissions per UTC day; NULL = the default (public_form_uses).
ALTER TABLE panel.form_links ADD COLUMN IF NOT EXISTS max_per_day integer;
-- T2733: bcrypt; NULL = no password (public_link_password).
ALTER TABLE panel.form_links ADD COLUMN IF NOT EXISTS password_hash text;
CREATE INDEX IF NOT EXISTS form_links_record_idx
    ON panel.form_links (tenant_id, table_id, row_id, created_at DESC);
"""
_ENSURED = False
_ENSURE_LOCK = threading.Lock()


def _ensure_table():
    """Idempotent create/upgrade (comments.ensure_comments_table pattern). Fail-open."""
    global _ENSURED
    if _ENSURED:
        return
    with _ENSURE_LOCK:
        if _ENSURED:
            return
        try:
            conn = pg_connect(connect_timeout=5)
            try:
                with conn, conn.cursor() as cur:
                    cur.execute(_DDL)
                _ENSURED = True
            finally:
                conn.close()
        except Exception as exc:
            print(f"[T831] form_links ensure failed: {exc}")


# ── rate limit (public surface only) ─────────────────────────────
_RL_WINDOW = 60.0     # seconds
_RL_MAX    = 30       # requests per ip per window
_RL = RateLimiter("public form", _RL_MAX, _RL_WINDOW)   # T2443: limits.py
# T2638: apart, so that fetching a challenge takes no place from an office sending forms.
_RL_CHALLENGE = RateLimiter("public form challenge", 2 * _RL_MAX, _RL_WINDOW)


def _rate_limit(request: Request):
    # T1424: was a local copy reading the FIRST X-Forwarded-For entry -- client
    # input, so one forged header per request bypassed this limiter entirely.
    # attempt_guard.client_ip takes the hop Caddy appended instead.
    _RL.require(ip_key(request))


# ── shared helpers ───────────────────────────────────────────────
# Field models the public renderer supports as EDITABLE. Attachment / link_row /
# collaborators / formula-family are deliberately out (mint rejects them);
# context (read-only) fields may be of any non-secret type. Prefill keys use the
# same set: they flow through validate_write at MINT time, so the owner sees a
# bad prefill immediately instead of every client 422-ing later.
_EDITABLE_TYPES = {
    "text", "long_text", "url", "email", "phone_number", "number",
    "rating", "boolean", "date", "single_select", "multiple_select", "duration", "file",   # T1533
}
_GENERIC_404 = "This link is not active."
# T1165: ONE sentence for every reason an upsert submission is refused -- lookup
# failed, several rows match, key gone. The reasons differ enormously to us and
# must not differ at all to the sender: a message that distinguishes them tells a
# stranger whether their key value is in the table, which is the probe this whole
# ticket exists to prevent.
# T1596: {code, params}, not a sentence -- the language-agnostic contract of
# T34 S3. A stranger cannot have OUR English translated; the front renders it
# through errors.* (api/publicLinks.js). Used for the 502s below as well.
_GENERIC_SAVE_FAIL = {"code": "public_form_save_failed", "params": {}}


def _base_url_for(tenant_id: str) -> str:
    try:
        from .mailer import panel_base_url
        return panel_base_url(tenant_id) or ""
    except Exception:
        return ""


def _link_url(tenant_id: str, token: str) -> str:
    base = _base_url_for(tenant_id)
    return f"{base}/f/{token}" if base else f"/f/{token}"


def _fields_for(tid: int) -> list:
    flds = _br_read(f"/api/database/fields/table/{tid}/")
    return flds if isinstance(flds, list) else []


def _row_for(tid: int, row_id: int) -> dict:
    r = _br_read(f"/api/database/rows/table/{tid}/{row_id}/?user_field_names=true")
    return r if isinstance(r, dict) else {}


def _load_link(token: str):
    """Fetch one link row by token. Returns dict or None. Never enumerates why."""
    _ensure_table()
    tok = (token or "").strip()
    if not tok or len(tok) > 200:
        return None
    try:
        conn = pg_connect(connect_timeout=5)
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, tenant_id, table_id, mode, row_id, editable_fields, "
                    "       context_fields, label, expires_at, single_use, used_at, "
                    "       revoked_at, created_by, use_count, prefill, max_uses, form_id, "
                    "       require_login, allow_upsert, max_per_day, password_hash "
                    "FROM panel.form_links WHERE token=%s", (tok,))
                r = cur.fetchone()
        finally:
            conn.close()
    except Exception:
        return None
    if not r:
        return None
    keys = ("id", "tenant_id", "table_id", "mode", "row_id", "editable_fields",
            "context_fields", "label", "expires_at", "single_use", "used_at",
            "revoked_at", "created_by", "use_count", "prefill", "max_uses", "form_id",
            "require_login", "allow_upsert", "max_per_day", "password_hash")
    d = dict(zip(keys, r))
    for k in ("editable_fields", "context_fields"):
        v = d.get(k)
        if isinstance(v, str):
            try:
                v = json.loads(v)
            except Exception:
                v = []
        d[k] = v if isinstance(v, list) else []
    pv = d.get("prefill")
    if isinstance(pv, str):
        try:
            pv = json.loads(pv)
        except Exception:
            pv = {}
    d["prefill"] = pv if isinstance(pv, dict) else {}
    return d


def _link_active(link: dict) -> bool:
    if not link or link.get("revoked_at") is not None:
        return False
    exp = link.get("expires_at")
    try:
        if exp is not None and exp.timestamp() < time.time():
            return False
    except Exception:
        return False
    if link.get("single_use") and link.get("used_at") is not None:
        return False
    if (link.get("mode") == "create" and link.get("max_uses") is not None
            and (link.get("use_count") or 0) >= link["max_uses"]):
        return False       # exhausted create link == dead link (same generic wall)
    return True


def _guard_public(link: dict, request: Request):
    """One generic 404 for every inactive/unknown state + host/tenant cross-check."""
    # T2718: a suspended company's links rest with it (its own host then resolves to nobody)
    if not _link_active(link) or not get_tenant(link["tenant_id"]):
        raise HTTPException(status_code=404, detail=_GENERIC_404)
    host_tid = tenant_id_from_host(request_host(request))
    if host_tid and host_tid != link["tenant_id"]:
        raise HTTPException(status_code=404, detail=_GENERIC_404)


def _optional_user(request: Request):
    """Session user or None -- never raises. deps.get_current_user already
    enforces host<->session tenant authority (T83-S5), and _guard_public has
    matched the host to the LINK's tenant, so a user returned here belongs to
    the link's tenant."""
    try:
        return get_current_user(request)
    except HTTPException:
        return None
    except Exception:
        return None


def _login_gate(link: dict, request: Request):
    """Both gates of every public route: the sign-in, then the password (T2733)."""
    viewer = _signed_in(link, request)
    _password.gate(link, request)
    return viewer


def _signed_in(link: dict, request: Request):
    """T851 require-login links: a 401 with loginRequired (NOT the generic 404)
    -- this state is deliberately distinguishable, the visitor is supposed to
    sign in and come back, not bounce off a dead-link wall. Returns the current
    user dict when signed in."""
    if not link.get("require_login"):
        return None
    cur = _optional_user(request)
    # T2512: a user of the link's OWN company. Where the address names no company
    # (self-hosted, one address for several) any session used to pass.
    if not cur or str(cur.get("tenant_id") or "") != str(link.get("tenant_id") or ""):
        raise HTTPException(status_code=401, detail={"loginRequired": True})
    return cur


def _display_value(v):
    """Flatten a Baserow user_field_names cell into a plain display string for
    the read-only context block (select objects -> value, lists -> joined)."""
    if v is None:
        return ""
    if isinstance(v, dict):
        return str(v.get("value") if v.get("value") is not None else "")
    if isinstance(v, list):
        return ", ".join(filter(None, (_display_value(x) for x in v)))
    if isinstance(v, bool):
        return "Yes" if v else "No"
    return str(v)


def _public_field(f: dict, value, editable: bool, fm: dict = None) -> dict:
    out = {
        "name": f.get("name"),
        "type": f.get("type"),
        "editable": bool(editable),
    }
    if editable:
        out["value"] = value
        if f.get("type") in ("single_select", "multiple_select"):
            out["options"] = [
                {"id": o.get("id"), "value": o.get("value"), "color": o.get("color")}
                for o in (f.get("select_options") or [])
            ]
        if f.get("type") == "date":
            out["includeTime"] = bool(f.get("date_include_time"))
            # T2266: "Date allowance" for the date input (UI only; legacy pastDates via the normaliser)
            _da = (_norm_field_meta_entry((fm or {}).get(f"field_{f.get('id')}")) or {}).get("dateAllowance")
            if _da:
                out["dateAllowance"] = _da
        if f.get("type") == "rating":
            out["maxValue"] = f.get("max_value") or 5
        if f.get("type") == "file":   # T2705: the browser says the size limit before the upload
            out.update(limits_of((fm or {}).get(f"field_{f.get('id')}")))
    else:
        out["display"] = _display_value(value)
    return out


# ── T846: designed-form projection ───────────────────────────────
# A link can be driven by a form from the forms manager instead of ad-hoc field
# lists. The projection is computed from the LIVE form on EVERY request, so
# editing the form in the designer propagates to already-shared links with no
# re-mint. Lock vocabulary mirrors _enforce_form (router_recordform):
# config.locked + defaultMode/dynamicSource/defaultValue. currentUser and
# parentRecord have no meaning on the anonymous channel -- mint rejects
# currentUser outright; a post-mint form edit that adds one degrades to
# "field skipped" (nothing written), never a 503.

def _load_form(tenant_id: str, tid: int, form_id: str, namespace: str = NS_LIVE):
    """One designed form from the given namespace (normalized), or None.

    LIVE by default, and live on every path a public link touches: the consumer
    is an anonymous client who can never read draft, so a draft-backed link
    would render as nothing. T928 passes NS_DRAFT for ONE purpose -- telling
    "designed but not published yet" apart from "does not exist" when the mint
    misses -- never to widen what a link may serve."""
    try:
        from .router_recordform import _path as _rf_path
        from .recordlayout_schema import normalize_record_forms
        import os as _os
        p = _rf_path(int(tid), tenant_id, namespace)
        if not _os.path.exists(p):
            return None
        with open(p, encoding="utf-8") as fh:
            doc = json.load(fh)
        doc = normalize_record_forms(doc)
        for f in (doc.get("forms") or []):
            if str(f.get("formId")) == str(form_id):
                return f
    except Exception as exc:
        print(f"[T846] form load failed t={tenant_id} tid={tid} form={form_id}: {exc}")
    return None


def _grid_pos_map(grid):
    """Widget id -> (y, x). Accepts both grid shapes: dict {wid:{x,y,..}} and
    react-grid-layout style list [{i,x,y,..}]."""
    m = {}
    if isinstance(grid, dict):
        for wid, g in grid.items():
            if isinstance(g, dict):
                m[wid] = (g.get("y"), g.get("x"))
    elif isinstance(grid, list):
        for g in grid:
            if isinstance(g, dict) and g.get("i"):
                m[g["i"]] = (g.get("y"), g.get("x"))
    return m


def _iter_form_field_widgets(form: dict):
    """Field widgets in visual order: sections in order; inside a body by grid
    (y, x); widgets without a grid entry keep insertion order (stable sort)."""
    secs = form.get("sections")
    if isinstance(secs, list) and secs:
        bodies = [(s.get("body") or {}) for s in secs]
    else:
        bodies = [{"widgets": form.get("widgets") or {}, "grid": form.get("grid") or {}}]
    for body in bodies:
        ws = body.get("widgets") or {}
        pos = _grid_pos_map(body.get("grid"))
        def _k(wid):
            y, x = pos.get(wid, (None, None))
            try:
                return (0, int(y), int(x))
            except (TypeError, ValueError):
                return (1, 0, 0)
        for wid in sorted(ws.keys(), key=_k):
            w = ws.get(wid)
            if isinstance(w, dict) and w.get("type") == "field":
                yield w


def _project_form(tenant_id: str, tid: int, form_id: str, namespace: str = NS_LIVE):
    """Live projection of a designed form onto the public renderer. None when
    the form is gone. Otherwise:
      editable          [name, ...]  free inputs of public-supported types, visual order
      locked            [(name, widget cfg), ...] visual order
      unsupported_free  [name, ...]  free inputs the public renderer cannot edit
      free_shown        [name, ...]  those of them an update link lists (T2744)
      required          {name, ...}  widget-level required among editable
      has_current_user  bool
      name              form display name
      submitLabel       T903: per-FORM submit button label ("" = client default)
      upsertKey         T1165: field NAME the form matches on, or "" -- resolved
                        here so mint and submit read one answer, not two"""
    form = _load_form(tenant_id, tid, form_id, namespace)
    if not form:
        return None
    by_id = {f"field_{f.get('id')}": f for f in _fields_for(tid)}
    _sl = form.get("submitLabel")
    out = {"editable": [], "locked": [], "unsupported_free": [], "free_shown": [],
           "required": set(), "has_current_user": False,
           "name": (form.get("name") or ""),
           # T903: rides the projection next to `name`, same trim/cap as the
           # designer normalizer (recordlayout_schema), because the public page
           # never sees the form envelope -- only what this function projects.
           "submitLabel": (_sl.strip()[:60] if isinstance(_sl, str) else ""),
           "upsertKey": "",
           # T1533 slice 2: what a conditional rule needs in order to be
           # EVALUATED rather than merely shipped. `visibleWhen` is the rule per
           # field name; `fieldIdByName` and `schemaMap` exist because a rule
           # leaf references field_<id> (D3 keying) while everything on this
           # surface is keyed by NAME -- without the bridge every condition
           # resolves against nothing and reads as false, which measured as
           # "conditional fields always vanish". Only OFFERED fields go in: the
           # visitor already reads those names off the screen.
           "visibleWhen": {}, "fieldIdByName": {}, "schemaMap": {},
           # T1533 slice 3: one STEP per form section, in order, naming the
           # editable fields that belong to it. The maintainer's decision is "steps = form
           # sections as in Wizard (T1306)", and Wizard reads exactly this
           # structure, so the public form gets the same one rather than a second
           # notion of a step.
           "steps": [],
           # T2176: the widget config of each editable field, by name -- only
           # its DEFAULT is read (the value the visitor's input starts from).
           "editable_cfg": {}}
    # T1165: the key is configured ONCE, in the form designer ("Match on"), and
    # read here by field name because everything downstream on this surface is
    # keyed by name (user_field_names). Resolving it does NOT enable anything --
    # the public link only acts on it when its own allow_upsert says so.
    _uk = (form.get("upsertKeyFieldId") or "").strip()
    if _uk:
        _ukf = by_id.get(_uk)
        if isinstance(_ukf, dict):
            out["upsertKey"] = _ukf.get("name") or ""
    # Which section each field came from -- _iter_form_field_widgets flattens
    # them on purpose (everything downstream is keyed by name), so the step map
    # is built from the sections themselves.
    _secs = form.get("sections")
    _sec_of = {}
    if isinstance(_secs, list) and _secs:
        for _i, _sec in enumerate(_secs):
            for _w in ((_sec.get("body") or {}).get("widgets") or {}).values():
                if isinstance(_w, dict) and _w.get("type") == "field":
                    _fid = (_w.get("config") or {}).get("fieldId")
                    if _fid:
                        _sec_of[_fid] = _i
        out["steps"] = [{"title": ((s_.get("header") or {}).get("title") or "").strip(),
                         "fields": []} for s_ in _secs]

    seen = set()
    for w in _iter_form_field_widgets(form):
        cfg = w.get("config") or {}
        fld = by_id.get(cfg.get("fieldId"))
        if not isinstance(fld, dict):
            continue
        name = fld.get("name")
        if not name or name in seen:
            continue
        seen.add(name)
        if cfg.get("defaultMode") == "dynamic" and cfg.get("dynamicSource") == "currentUser":
            out["has_current_user"] = True
        if cfg.get("locked"):
            out["locked"].append((name, cfg))
            continue
        if not fld.get("read_only") and fld.get("type") in _EDITABLE_TYPES:
            out["editable"].append(name)
            out["editable_cfg"][name] = cfg   # T2176: its default seeds the input
            if cfg.get("required"):
                out["required"].add(name)
            _fid = cfg.get("fieldId")
            if _fid:
                out["fieldIdByName"][name] = _fid
                out["schemaMap"][_fid] = {"title": name, "uidt": fld.get("uidt") or fld.get("type")}
            _vw = cfg.get("visibleWhen")
            if _vw and _fid:
                out["visibleWhen"][name] = _vw
            _si = _sec_of.get(_fid)
            if _si is not None and _si < len(out["steps"]):
                out["steps"][_si]["fields"].append(name)
        else:
            out["unsupported_free"].append(name)
            if _free.shown(form, cfg):
                out["free_shown"].append(name)
    return out


def _create_projection_payload(by_name: dict, proj: dict, fm=None):
    """Context + editable fields of a form-driven CREATE surface, in one
    place. T941 (child of T940): the anonymous /f/<token> page and the authed
    designer preview both render THIS payload, so the two cannot drift."""
    ctx, edit = [], []
    for name, cfg in proj["locked"]:
        ok, val = _lock_value(cfg)
        if not ok:
            continue
        f = by_name.get(name)
        if f and _show_locked(cfg, val):
            ctx.append(_public_field(f, val, editable=False))
    for name in proj["editable"]:
        f = by_name.get(name)
        if f and f.get("type") in _EDITABLE_TYPES and not f.get("read_only"):
            pf = _public_field(f, _create_default(f, proj.get("editable_cfg", {}).get(name), fm or {}),
                               editable=True, fm=fm)
            if name in proj["required"]:
                pf["required"] = True
            edit.append(pf)
    return ctx, edit


def _apply_visibility(proj: dict, values: dict) -> dict:
    """Strip hidden values, THEN check required -- one order, both submits
    (T1742). The preview route did neither half, so a field a rule hides was
    written in preview and dropped live: the opposite of what a preview is for."""
    hidden = set()
    if proj and proj.get("visibleWhen"):
        hidden = set(hidden_public_fields(proj["visibleWhen"], proj["fieldIdByName"], values))
        for _hn in hidden:
            values.pop(_hn, None)
    return _required_errors(proj, values, hidden)


def _merge_locks(proj: dict, values: dict) -> dict:
    """values + server-computed lock values (locks win; the client cannot
    override them even by guessing a name). Shared create-path helper."""
    payload = dict(values)
    if proj:
        for _lname, _lcfg in proj["locked"]:
            _ok, _lval = _lock_value(_lcfg)
            if _ok:
                payload[_lname] = _lval
    return payload


# ── AUTHED: mint / list / revoke ─────────────────────────────────
# T2370: moved to router_public_links.py -- the SIGNED-IN half (role-gated), the
# same cut public_form_mint.py made for the mint core. This file is the
# STRANGER's half: every route below is authorised by the token in the URL.


# ── PUBLIC: read definition / submit ─────────────────────────────
@router.get("/api/public-form/{token}")
def get_public_form(token: str, request: Request):
    _rate_limit(request)
    link = _load_link(token)
    _guard_public(link, request)
    _login_gate(link, request)          # T851: 401 loginRequired when unauthenticated
    tid = link["table_id"]
    is_create = link["mode"] == "create"
    try:
        by_name = {f.get("name"): f for f in _fields_for(tid)}
        row = {} if is_create else _row_for(tid, link["row_id"])
    except HTTPException:
        raise HTTPException(status_code=404, detail=_GENERIC_404)
    # T846: a form-driven link re-projects the LIVE form on every open; the
    # stored field lists are only the manager's display snapshot.
    proj = _project_form(link["tenant_id"], tid, link["form_id"]) if link.get("form_id") else None
    if link.get("form_id") and (not proj or not proj["editable"]):
        raise HTTPException(status_code=404, detail=_GENERIC_404)   # form gone/empty -> dead link
    if not is_create:
        update_author_wall(link, proj, _GENERIC_404)
    ctx, edit = [], []
    if proj and is_create:
        # T941: the ONE create-projection builder, shared with the authed
        # designer preview endpoint -- the page and its preview cannot drift.
        ctx, edit = _create_projection_payload(by_name, proj, _field_meta_for(tid, link["tenant_id"]))
        ctx_pairs, edit_names = [], []
    elif proj:
        # T2740, T2744: a field the visitor cannot edit leaves the server only with "Show on
        # public form" on. Empty ones too: here "nothing entered" is a fact about somebody's record.
        ctx_pairs = ([(n, row.get(n)) for n, cfg in proj["locked"] if cfg.get("showLocked")]
                     + [(n, row.get(n)) for n in proj["free_shown"]])
        edit_names = proj["editable"]
    else:
        # create mode: the read-only context shows the server-side prefill (the only
        # values that exist before the first submit); update mode shows the row.
        ctx_src = link["prefill"] if is_create else row
        ctx_pairs = [(name, ctx_src.get(name)) for name in link["context_fields"]]
        edit_names = link["editable_fields"]
    for name, val in ctx_pairs:
        f = by_name.get(name)
        if f:
            ctx.append(_public_field(f, val, editable=False))
    fm = _field_meta_for(tid, link["tenant_id"]) if edit_names else {}   # T2266: edit links read dateAllowance too
    for name in edit_names:
        f = by_name.get(name)
        if f and f.get("type") in _EDITABLE_TYPES and not f.get("read_only"):
            # T2176: a create link starts each input on the field's default
            pf = _public_field(f, _field_default(f, fm) if is_create else row.get(name),
                               editable=True, fm=fm)
            if proj and name in proj["required"]:
                pf["required"] = True
            edit.append(pf)
    if not edit:      # schema drifted since mint (field deleted/retyped) -> dead link
        raise HTTPException(status_code=404, detail=_GENERIC_404)
    return {
        "mode": link["mode"],
        "label": link.get("label") or (proj["name"] if proj else ""),
        # T903: per-FORM, never per-link (the maintainer, 2026-08-06) -- a link minted
        # from a form inherits it; field-list links have none and the client
        # falls back to its own default.
        "submitLabel": (proj.get("submitLabel") if proj else "") or "",
        "singleUse": bool(link.get("single_use")),
        "expiresAt": link["expires_at"].isoformat() if link.get("expires_at") else None,
        "context": ctx,
        "fields": edit,
        **_rules_payload(proj),
        "full": _uses.is_full(link),
        "guard": _guard.issue(link),   # T2638: without it nothing can be sent
    }


@router.get("/api/public-form/{token}/challenge")
def new_challenge(token: str, request: Request):
    """T2638: the next challenge, for a page whose first one ran out or was used."""
    _RL_CHALLENGE.require(ip_key(request))
    link = _load_link(token)
    _guard_public(link, request)
    _login_gate(link, request)
    return _guard.issue(link)


@router.post("/api/public-form/{token}")
def submit_public_form(token: str, request: Request, body: dict = Body(...)):
    _rate_limit(request)
    link = _load_link(token)
    _guard_public(link, request)
    viewer = _login_gate(link, request)   # T851: signed-in user on require-login links
    _guard.spend(link, body)   # T2638: before anything is said about the fields
    tid = link["table_id"]
    tenant_id = link["tenant_id"]

    values = body.get("values")
    if not isinstance(values, dict) or not values:
        raise HTTPException(status_code=400, detail="Nothing to save.")
    # T846: form-driven links re-project the LIVE form at submit time too --
    # the whitelist follows the current form, never the mint-time snapshot.
    proj = _project_form(tenant_id, tid, link["form_id"]) if link.get("form_id") else None
    if link.get("form_id") and (not proj or not proj["editable"]):
        raise HTTPException(status_code=404, detail=_GENERIC_404)
    allowed = set(proj["editable"]) if proj else set(link["editable_fields"])
    if any(k not in allowed for k in values.keys()):
        # whitelist breach -> same generic wall as a dead token (no probing)
        raise HTTPException(status_code=404, detail=_GENERIC_404)
    _guard.refuse_long_text(values)   # T2672
    # T1533 slice 2: conditional visibility, EVALUATED ON THE SERVER against the
    # server's own copy of the rules -- because the client half alone is
    # decoration. A hidden field's value is STRIPPED (a stale or tampered draft
    # must not write it) and its `required` is SKIPPED (a rule the form's author
    # meant as a convenience must not block an honest visitor over a field they
    # were never shown). Same two effects, same order, as the panel does in
    # router_recordform.
    # required is checked AFTER the strip, so a hidden field's requirement is
    # gone rather than merely ignored -- one order, not two rules.
    _req = _apply_visibility(proj, values)
    if _req:
        raise HTTPException(status_code=422, detail=_req)

    with _uses.one_today(link):   # T2638: gives the place back when nothing was saved
        return _save_submission(link, proj, values, viewer)


def _save_submission(link: dict, proj, values: dict, viewer) -> dict:
    """The write of a judged submission; the answer the visitor gets. The row of an update
    link is the one stored in the link, judged when the link was made (T2370)."""
    tid, tenant_id = link["table_id"], link["tenant_id"]
    # write ATTRIBUTED to the accountable identity: on a require-login link the
    # SIGNED-IN user (real actor in Baserow + audit, T851); otherwise the link
    # creator (the identity that let this form in). Audit keeps source=form_link.
    synthetic = viewer or {"tenant_id": tenant_id, "session": {"login": link["created_by"]}}

    if link["mode"] == "create":
        # merge AFTER the whitelist filter; server-owned values win (the client
        # cannot override them even by guessing a field name): form locks first
        # (T846: static / today / now computed on the server clock; currentUser
        # and parentRecord are skipped -- nothing is written), then the manual
        # link's prefill (form links carry an empty prefill).
        payload = _merge_locks(proj, values)
        payload.update(link["prefill"] or {})
        claim = _claim_create_use(link["id"])
        if not claim:
            raise HTTPException(status_code=404, detail=_GENERIC_404)
        cnt_after, mx = claim
        try:
            _public_create_or_update(tid, link, proj, payload, values, synthetic)
        except HTTPException as exc:
            _release_create_use(link["id"])
            if exc.status_code == 422:
                raise HTTPException(status_code=422, detail=_public_refusal(exc.detail))
            log_refused_save(link, exc)
            raise HTTPException(status_code=502, detail=_GENERIC_SAVE_FAIL)
        except Exception as exc:
            _release_create_use(link["id"])
            log_refused_save(link, exc)
            raise HTTPException(status_code=502, detail=_GENERIC_SAVE_FAIL)
        can_repeat = mx is None or cnt_after < mx
        # T1165 decision 2 (the maintainer, 2026-08-26): this answer is BYTE-IDENTICAL
        # whether the submission created a row or matched one. On the panel form
        # the opposite rule holds (T1168 says "Record updated" out loud), and the
        # difference is not inconsistency: here the person on the other end is a
        # stranger, so "created" vs "updated" would turn the form into a probe
        # for whether a given e-mail is in the database. Do not add a flag here
        # to make a client nicer -- the silence IS the feature.
        return {"ok": True, "canRepeat": bool(can_repeat)}

    # mode == 'update' (T831)
    update_author_wall(link, proj, _GENERIC_404)
    row_id = link["row_id"]
    verr = validate_write(tid, values, tenant_id, row_id, roles=None)   # T1756: the submitter is a STRANGER -- no role, so only '*' rules match and no owner bypass is inherited from whoever minted the link
    if verr:
        raise HTTPException(status_code=422, detail=_public_refusal(verr))

    claimed = False
    if link.get("single_use"):
        claimed = _claim_single_use(link["id"])
        if not claimed:
            raise HTTPException(status_code=404, detail=_GENERIC_404)

    try:
        _public_patch_row(tid, row_id, values, synthetic, link["id"])
    except Exception as exc:
        log_refused_save(link, exc)
        if claimed:
            _release_single_use(link["id"])
        raise HTTPException(status_code=502, detail=_GENERIC_SAVE_FAIL)

    _bump_use_count(link["id"])
    return {"ok": True, "canRepeat": False}


# Refusals whose text depends on what the matched row holds.
_ROW_CODES = {"transition_not_allowed", "not_unique", "read_only"}


def _upsert_refusal(errors):
    """T1165: a link that may update rows answers a stranger the same way whether a row was
    matched or not, so these refusals carry no field and no value of a row."""
    if isinstance(errors, dict) and any(isinstance(e, dict) and e.get("code") in _ROW_CODES
                                        for e in errors.values()):
        return _GENERIC_SAVE_FAIL
    return errors


def _public_refusal(errors):
    """T2697: field errors go to the visitor as they are, except "already exists",
    which speaks about other records: that one is the general sentence."""
    if isinstance(errors, dict) and any(isinstance(e, dict) and e.get("code") == "not_unique"
                                        for e in errors.values()):
        return _GENERIC_SAVE_FAIL
    return errors


def _public_create_or_update(tid: int, link: dict, proj, payload: dict,
                             values: dict, synthetic: dict):
    """Write a create-mode public submission: INSERT, or UPDATE the row whose key
    field already holds this submission's key value (T1165).

    Upsert here is off unless the LINK says otherwise (`allow_upsert`, set once
    at mint time) -- a form's "Match on" alone never reaches this surface, so
    sharing a link cannot silently turn a form that de-duplicates for staff into
    one that lets the internet write into existing rows.

    Three rules the panel form does not have, all because the writer is a
    stranger:
      - only fields the submission actually FILLED are written (upsert.filled_only,
        the maintainer's decision 1). A blank box must not blank out what the row holds,
        so a visitor who knows one e-mail address cannot erase a record by
        submitting an otherwise empty form;
      - a lookup that cannot answer REFUSES. Inserting on a failed lookup would
        duplicate the row the submission meant to update -- the one failure mode
        this whole feature exists to remove;
      - more than one match refuses too, and says nothing about what matched.

    Scope, stated plainly because the ticket asks for it: a create-mode public
    form has no row filter of its own -- it is a create surface, it never lists
    rows -- so the match runs over the table. The boundary is therefore the
    per-link opt-in above plus the form's editable whitelist (which bounds what
    a match may overwrite), NOT a row scope, and no comment here should suggest
    otherwise.
    """
    from .router_baserow_write import create_row_core
    from . import upsert as _ups

    # T2393: the link's AUTHOR answers "may this table and these fields be seen",
    # on a require-login link too -- the link is the authority, the signed-in
    # person is who the write is recorded under.
    gate = author_write_gate(link)
    key_name = (proj or {}).get("upsertKey") or ""
    if not (link.get("allow_upsert") and link.get("form_id") and key_name):
        result = create_row_core(tid, payload, synthetic, skip_edit_roles=True, write_gate=gate)
        _log_public_create(tid, result, link, synthetic)
        return

    form = _load_form(link["tenant_id"], tid, link["form_id"])
    fld = _ups.resolve_key_field(tid, ((form or {}).get("upsertKeyFieldId") or ""))
    if fld is _ups.REFUSE:
        raise HTTPException(status_code=422, detail=_GENERIC_SAVE_FAIL)
    if fld is None:
        # The key vanished or changed to a type that cannot be matched on. Fall
        # back to the pre-T1165 behaviour rather than guessing: an INSERT is what
        # this link did before anyone ticked the box, and it leaks nothing.
        result = create_row_core(tid, payload, synthetic, skip_edit_roles=True, write_gate=gate)
        _log_public_create(tid, result, link, synthetic)
        return

    # Before the lookup: asked only on the insert branch, a refused link would
    # answer differently for a key that exists and one that does not (T1165).
    gate(tid, list(payload.keys()))
    with _ups.key_lock(tid, fld):          # T1169: no two submits both insert
        matched = _ups.match_ids(tid, fld, values.get(key_name))   # T1764: no `current` BY DECISION -- no session, no role, no row boundary; see upsert.visible_ids
        if matched is _ups.REFUSE:
            raise HTTPException(status_code=422, detail=_GENERIC_SAVE_FAIL)
        if len(matched) > 1:
            # Loud, but still mute about WHAT matched: the visitor learns their
            # submission was not saved, not who else is in the table.
            raise HTTPException(status_code=422, detail=_GENERIC_SAVE_FAIL)
        if matched:
            from .form_match import blank_required
            blank = blank_required(tid, payload, link["tenant_id"])   # T2697: as a new record would be refused
            if blank:
                raise HTTPException(status_code=422, detail=blank)
            writable = _ups.filled_only(payload)
            writable.pop(key_name, None)   # the key identifies the row; re-writing it is a no-op
            if writable:
                # T2402 p1: the match branch is an UPDATE, so it answers to the same
                # rules as update mode -- Min/Max, Unique, stage transitions. The
                # submitter is a stranger: roles=None (no owner bypass inherited).
                verr = validate_write(tid, writable, link["tenant_id"], matched[0], roles=None)
                if verr:
                    raise HTTPException(status_code=422, detail=_upsert_refusal(verr))
                _public_patch_row(tid, matched[0], writable, synthetic, link["id"])
            return
        try:
            result = create_row_core(tid, payload, synthetic, skip_edit_roles=True, write_gate=gate)
        except HTTPException as exc:
            if exc.status_code != 422:
                raise
            raise HTTPException(status_code=422, detail=_upsert_refusal(exc.detail))
        _log_public_create(tid, result, link, synthetic)


def _log_public_create(tid: int, result, link: dict, synthetic: dict):
    try:
        new_id = result.get("id") or result.get("Id")
        log_change("form_link_submit", tid, new_id, {"form_link": link["id"]},
                   synthetic, source=f"form_link:{link['id']}")
    except Exception as exc:
        print(f"[T832] audit skipped: {exc}")

def _public_patch_row(tid: int, row_id: int, values: dict, synthetic: dict, link_id):
    """PATCH an EXISTING row on behalf of a public link, plus its audit entry.

    Shared by the pinned update mode (T831) and the create-mode upsert (T1165),
    which write the same way to the same kind of row for the same identity --
    the only difference is how the row id was arrived at. Deliberately NOT
    routed through router_baserow_write.update_row_core: that core gates on the
    CALLER's editRoles, and the caller here is a synthetic stand-in for a
    stranger with no role at all. The boundary on this surface is the form's own
    editable whitelist, which the submit handler has already applied -- swapping
    it for a role gate would not tighten anything and would make an anonymous
    submit depend on the link creator's permissions changing under it.

    Raises on failure; the caller owns the use-count bookkeeping and the wall.
    """
    old = {}
    try:
        old = _row_for(tid, row_id)
    except Exception:
        old = {}
    _br_as_user(synthetic,
                f"/api/database/rows/table/{tid}/{row_id}/?user_field_names=true",
                "PATCH", values)
    try:
        from .baserow_rows_common import _field_title_to_col
        t2c = _field_title_to_col(tid)
        chg = {t2c.get(k, k): {"old": old.get(k), "new": v} for k, v in values.items()}
        if chg:
            log_change("update", tid, row_id, chg, synthetic,
                       source=f"form_link:{link_id}")
    except Exception as exc:
        print(f"[T831] audit skipped: {exc}")

# ── T941: authed designer preview of the PUBLIC form render ───────────────
# Child of epic T940 (Designer parity). The Public-link modal renders the form
# through the exact same projection the anonymous /f/<token> page consumes --
# built by the same functions, in the caller-chosen namespace (draft only for
# can_design via interface_namespace, T882 rule a). No token exists or is
# needed; nothing here widens what a real link may serve (T928 rule e stands:
# minting stays live-only).

@router.get("/api/public-form-preview")
def get_public_form_preview(tableId: int = Query(...), formId: str = Query(...),
                            draft: int = Query(1),
                            current=Depends(get_current_user)):
    tenant_id = current["tenant_id"]
    require_table_in_tenant(int(tableId), tenant_id)
    if not can_design(current):
        raise HTTPException(status_code=403, detail="Designer capability required.")
    ns = interface_namespace(current, bool(draft))
    proj = _project_form(tenant_id, int(tableId), formId, namespace=ns)
    if not proj:
        raise HTTPException(status_code=404, detail="Form not found in this namespace.")
    by_name = {f.get("name"): f for f in _fields_for(int(tableId))}
    ctx, edit = _create_projection_payload(by_name, proj, _field_meta_for(int(tableId), tenant_id))
    published = _load_form(tenant_id, int(tableId), formId, namespace=NS_LIVE) is not None
    # fields may be EMPTY here: the designer must see the truth (an anonymous
    # visitor would hit the dead-link wall); the client explains it.
    return {"mode": "create", "label": proj["name"],
            "submitLabel": proj.get("submitLabel") or "",
            "singleUse": False, "expiresAt": None,
            "context": ctx, "fields": edit,
            **_rules_payload(proj),
            "preview": True, "publishedExists": bool(published)}


@router.post("/api/public-form-preview")
def submit_public_form_preview(body: dict = Body(...),
                               current=Depends(get_current_user)):
    """REAL create through the same whitelist / required / lock-merge / write
    path the anonymous submit takes (create_row_core, skip_edit_roles), so the
    previewed behaviour IS the behaviour. Attributed to the signed-in designer;
    audit source=form_preview; no link, so no use counters or claims."""
    tid = request_int(body.get("tableId") or 0, "tableId")
    form_id = str(body.get("formId") or "")
    values = body.get("values")
    tenant_id = current["tenant_id"]
    require_table_in_tenant(tid, tenant_id)
    if not can_design(current):
        raise HTTPException(status_code=403, detail="Designer capability required.")
    if not isinstance(values, dict) or not values:
        raise HTTPException(status_code=400, detail="Nothing to save.")
    ns = interface_namespace(current, bool(body.get("draft", True)))
    proj = _project_form(tenant_id, tid, form_id, namespace=ns)
    if not proj or not proj["editable"]:
        raise HTTPException(status_code=404, detail="Form not found in this namespace.")
    allowed = set(proj["editable"])
    unknown = sorted(k for k in values.keys() if k not in allowed)
    if unknown:
        # authed diagnostic channel: name the field instead of the generic wall
        raise HTTPException(status_code=400,
                            detail=f"Not editable on the public form: {unknown[0]}")
    _guard.refuse_long_text(values)   # T2672: as on the link
    _req = _apply_visibility(proj, values)
    if _req:
        raise HTTPException(status_code=422, detail=_req)
    payload = _merge_locks(proj, values)
    from .router_baserow_write import create_row_core
    result = create_row_core(tid, payload, current, skip_edit_roles=True)
    new_id = result.get("id") or result.get("Id")
    try:
        log_change("form_link_submit", tid, new_id, {"form_preview": form_id},
                   current, source="form_preview")
    except Exception as exc:
        print(f"[T941] audit skipped: {exc}")
    return {"ok": True, "canRepeat": True, "rowId": new_id}
