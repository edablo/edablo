# SPDX-License-Identifier: AGPL-3.0-or-later
# backend/permissions_common.py  (T1179 S7/S3)
# The floor every permission decision stands on: whose roles are in play, which
# widget a request is talking about, where the interface config for a tenant
# lives, and the field_meta overlay.
#
# WHY IT EXISTS. permissions.py was 1908 lines and split into three. Both halves
# that came out -- record-layout permissions and the link-picker filter -- call
# back into the same nine primitives (`effective_roles`, `can_access_widget`,
# `interface_namespace`, `_load_page_config`, `_field_meta_fields`, ...), and the
# core calls the halves. Without a shared floor that is an import cycle, resolved
# or not depending on which module Python loads first. Nothing here decides a
# permission on its own; it answers the questions a decision is built from.
import os
import sys as _sys   # T1422: refuse_unreadable inspects the live exception
import json

from .observability.swallow import swallow, swallowed
from .roles_pool import is_pool_role  # T65 opaque slots
from fastapi import HTTPException   # T1347: require_owner

from .tenant_paths import page_configs_dir, NS_DRAFT, NS_LIVE
from .pageconfig_schema import (iter_widgets as _iter_widgets_any)   # T1141: the v3 section cascade


def require_owner(current):
    """Owner gate on the REAL role (View-As ignored). T1347: four routers each
    kept a private `_require_owner` with this exact body. effective_role lives
    in permissions.py, which imports this module -- hence the lazy import."""
    from .permissions import effective_role
    if effective_role(current) != "owner":
        raise HTTPException(status_code=403, detail="Owner only")


def require_build(current):
    """T2416: 403 unless this person may build (can_build: owner or designer)."""
    if not can_build(current):
        raise HTTPException(status_code=403, detail="Owner or designer only")


def coerce_roles(value):
    """Normalize a role value into a SET of valid role strings (T56 composable
    roles). Accepts a single role string ('biuro'), a CSV string ('biuro,hr'),
    a list/tuple/set (['biuro','hr']), or None. Clamps to the opaque role pool
    (roles_pool.ROLE_POOL); unknown or
    empty -> empty set (callers decide the floor). Mirrors the storage-layer
    parser in tenant_manager._parse_roles (request-time set vs stored list)."""
    out = set()
    if value is None:
        return out
    if isinstance(value, str):
        parts = [p.strip().lower() for p in value.split(',')]
    elif isinstance(value, (list, tuple, set)):
        parts = []
        for v in value:
            if isinstance(v, str):
                parts.extend(p.strip().lower() for p in v.split(','))
    else:
        return out
    for p in parts:
        if is_pool_role(p):
            out.add(p)
    return out

def effective_roles(current):
    """The REAL role SET for server-side enforcement (T56). View-As is ignored
    -- it is a UI-only preview and must never alter server perms -- so we read
    the real role(s) straight off the user record. Prefers ``user['roles']``
    (list), falling back to coercing the legacy scalar ``user['role']`` /
    ``current['role']``. Empty -> empty set (deny-by-absence at the gates)."""
    if not isinstance(current, dict):
        return set()
    user = current.get('user')
    if isinstance(user, dict):
        if user.get('roles'):
            return coerce_roles(user.get('roles'))
        if user.get('role'):
            return coerce_roles(user.get('role'))
    return coerce_roles(current.get('role'))

def gate_roles(current):
    """The role SET the server's DATA and INTERFACE gates judge by (T1857).

    The REAL roles (effective_roles), except that a real owner with an active
    View-As preview is judged as the previewed slot set (``session['view_as']``,
    written by router_system.set_view_as). The preview is honored solely for a
    person who may build (can_build: owner or designer), 'owner' is stripped out
    of it, and an empty preview falls back to the real set.

    T2416: a designer who is not previewing gets 'owner' added -- the maintainer's decision
    2026-12-16, a designer sees all data like the owner. That is the ONLY widening
    and it rides on the designer capability, which only an owner grants.

    Used by: widget/section/view access, per-widget op perms, hidden and blocked
    field cols, field add/edit roles, row scope, record-layout gates, the menu,
    search, action buttons, PDF access and the write-side stage validation.
    NOT used by admin/identity gates (users, roles, View-As exit, Workspace
    builder surfaces, trash restore, capabilities): those stay on
    effective_roles, so the owner keeps the keys to leave the preview.

    Reverses the "View-As is UI-only, enforcement reads the REAL role" rule of
    T56/KL-050 for data gates: a preview the server did not enforce showed rows
    and fields the real role is refused (northwind Panel Pracownika, 2026-10-12 -- the
    owner previewing Produkcja saw the panel, the Produkcja login got 403)."""
    roles = effective_roles(current)
    if not can_build(current):
        return roles
    # T2416 (the maintainer 2026-12-16): a designer SEES ALL DATA, like the owner. The data
    # gates read 'owner' in this set as "no rule applies", so a designer not in a
    # preview is judged as an owner; in View-As both are judged as the preview.
    return view_as_preview(current) or (roles | {'owner'})


def can_build(current):
    """T2416: THE answer to "may this person build" -- pages, sections, widgets,
    fields, tables, automations, and see every row and column while doing it.
    The owner, or anyone holding the `designer` capability (developer implies it).

    What it does NOT open, and must never be reused for (they stay on
    require_owner): users, their roles and capabilities, role names, table access
    and row scope (rights of roles), tokens and automation keys, security settings
    (2FA policy, image domains), billing/usage/plan, data rewind and deleting the
    company. Real identity: View-As is ignored here, as in every admin gate."""
    return 'owner' in effective_roles(current) or can_design(current)


def view_as_preview(current):
    """T2416: the View-As role set the server honors -- non-empty only for a person
    who may build (owner or designer) with an active preview; 'owner' is never in
    it. Empty set = not previewing. ONE reading, so gate_roles and every "is this
    request a preview" question agree."""
    if not isinstance(current, dict) or not can_build(current):
        return set()
    sess = current.get('session')
    va = sess.get('view_as') if isinstance(sess, dict) else None
    if not isinstance(va, list):
        va = [va] if va else []
    return coerce_roles(va) - {'owner'}

def capabilities(current):
    """T63 -- the per-user capability SET, orthogonal to roles (roles gate DATA
    visibility; capabilities gate WHAT MODE a user may use). Returns
    ``{"designer": bool, "developer": bool}`` with the implication rule applied:

        developer implies designer  (a developer can always design)

    T63 capability-only model: owner does NOT imply any capability — owner is a
    pure data/admin role. An owner who wants to design or develop grants it to
    themselves via the User-accounts capability toggles (owner-only), the same as
    any other user. This keeps mode-gating a single check (the flag), never a
    branch on "is this the owner".

    The raw flags are boolean columns on the user's own users-table row
    (tenant_manager.USER_TABLE_FIELD_SPEC) and ride in the session snapshot
    (tenant_auth ``_pu`` -> resolve_user_from_session). View-As is irrelevant
    here -- a capability is not a role. NOTE: ``developer`` here means the user
    MAY use developer tools; whether Develop mode is *active* is ADDITIONALLY
    gated on the request being in the dev tenant -- that gate lives at the tool
    boundary (S1c), not in this pure capability read."""
    if not isinstance(current, dict):
        return {"designer": False, "developer": False}
    user = current.get("user") if isinstance(current.get("user"), dict) else {}
    # T63 (capability-only): owner does NOT imply any capability — owner is a
    # data/admin role and grants design/develop to itself via the User-accounts
    # toggles, like any user. Only developer => designer is implied.
    developer = bool(user.get("developer"))
    designer = developer or bool(user.get("designer"))
    # T2338: a self-hosted installation (EDABLO_MODE=single) has no code-lab --
    # its tools assume OUR servers. The flag is cut HERE,
    # at the one read every developer gate goes through (can_develop, /me, the
    # Topbar's canDevelop), so no gate can forget it. A stored developer=true
    # still implies designer: the user keeps designing their own interface.
    if developer:
        from .edablo_mode import is_self_hosted
        if is_self_hosted():
            developer = False
    return {"designer": designer, "developer": developer}

def can_design(current):
    """T63-S2 -- may this request EDIT interface configuration (page configs,
    record layouts, record forms, sidebar) for its OWN tenant? TRUE iff the user
    has the designer capability. Unlike can_develop there is NO dev-tenant gate:
    designing your own tenant's interface is honored on EVERY tenant (a client
    designer designs their LIVE tenant). developer=>designer is already folded
    into capabilities(); owner has no implied capability (T63 capability-only).
    View-As is irrelevant (capabilities ignores it -- a previewing designer still
    designs)."""
    return bool(capabilities(current).get("designer"))

def refuse_self_designer_removal(current, target_email, new_designer):
    """T1881: an owner cannot take the Designer capability away from THEMSELVES.
    Doing it drops their own mode pill and builder surfaces mid-session; a tester
    read that as a lockout. Granting it to yourself stays allowed (that is how an
    owner gets Designer at all, T63), and removing it from anyone else too. For a
    self-edit the actor IS the target, so can_design(current) is the target's live
    flag -- the user record the routers resolve does not carry capability columns."""
    login = (((current or {}).get("session") or {}).get("login") or "").strip().lower()
    if login and login == (target_email or "").strip().lower() \
            and can_design(current) and not new_designer:
        raise HTTPException(status_code=409, detail=(
            "You cannot remove Designer from your own account. Ask another owner."))

def interface_namespace(current, want_draft):
    """T58: which interface-config namespace a request READS from. Draft is
    designer-only (T63-S2) and only when the request explicitly asks
    (edit-mode/'view draft' signal); everyone else -- and a designer viewing
    live -- reads live. An end-user can NEVER read draft (enforced here, not just
    client). View-As ignored (capabilities/effective_role). Writes target
    NS_DRAFT directly, not via here."""
    if want_draft and can_design(current):
        return NS_DRAFT
    return NS_LIVE

# T2232: the key deps.get_current_user sets from the X-Edablo-Read-Draft header,
# which the browser sends while it reads the DRAFT interface (Designer and
# View-As, state/interfaceView.js isReadDraft).
READ_DRAFT_KEY = 'read_draft'

def gate_namespace(current):
    """T2232: which interface namespace the DATA gates judge by -- the widget
    boundary (widget_scope), the table reach and the menu gate (table_reach),
    the card lists (card_scope) and is_widget_accessible.

    Live for everybody, except a designer whose browser reads the draft: View-As
    shows the DRAFT pages (T67), so judging its reads by the LIVE pages refused
    a widget the draft had just opened to the previewed role (northwind Realizacja
    test, 2026-11-16: ownerOnly true live, false in the draft -> 403). Same gate
    as interface_namespace: the header alone never moves an end user to the
    draft, and a designer reads and edits the draft anyway."""
    if isinstance(current, dict) and current.get(READ_DRAFT_KEY) and can_design(current):
        return NS_DRAFT
    return NS_LIVE

def can_access_widget(roles, perms):
    """Mirror of the InterfaceCanvas.jsx role gate (T56: ``roles`` is a SET --
    any overlap grants).

        'owner' in roles            -> always True (dogfooding / god-mode)
        perms.ownerOnly truthy      -> only owner
        perms.visibleTo empty/none  -> any authenticated role
        perms.visibleTo non-empty   -> at least one of the user's roles is listed

    Accepts a single role string too (coerced) for backward compatibility.
    Exact membership (not hierarchical rank) is deliberate: it matches the UI
    one-to-one so the server denies exactly what the client hides.
    """
    roleset = roles if isinstance(roles, set) else coerce_roles(roles)
    if 'owner' in roleset:
        return True
    if not isinstance(perms, dict):
        return True
    if perms.get('ownerOnly'):
        return False
    vt = perms.get('visibleTo')
    if not vt or not isinstance(vt, list):
        return True
    return not roleset.isdisjoint(vt)

def _iter_page_widgets(page_cfg):
    """Yield widget dicts from a page config (v2 flat layout AND v3 sections).

    Delegates to pageconfig_schema.iter_widgets -- the single source of truth
    for widget descent -- so v3 section bodies are traversed and per-column /
    field-role stripping applies to enveloped data widgets inside sections.
    """
    yield from _iter_widgets_any(page_cfg)

def _widget_perms(w):
    """Extract widget-level perms, mirroring InterfaceCanvas fallback
    ``w.shared?.permissions ?? w.config ?? {}``: enveloped data widgets carry
    shared.permissions; stat/text/section_header carry flat config perms.
    """
    shared = w.get('shared')
    if isinstance(shared, dict) and isinstance(shared.get('permissions'), dict):
        return shared['permissions']
    cfg = w.get('config')
    if isinstance(cfg, dict):
        return {k: cfg[k] for k in ('ownerOnly', 'visibleTo') if k in cfg}
    return {}

def _page_path(page_id, tenant_id=None, namespace=None):
    """Sanitised page-config path, identical to router_actions / router_pageconfig."""
    safe = ''.join(c for c in str(page_id) if c.isalnum() or c in '-_')
    if not safe:
        return None
    # T873: namespace=None keeps the historic live-only behaviour; a caller that
    # knows the viewer is the owner in edit/preview mode passes the draft one.
    if namespace is None:
        return os.path.join(page_configs_dir(tenant_id), safe + '.json')
    return os.path.join(page_configs_dir(tenant_id, namespace), safe + '.json')

def _load_page_config(page_id, tenant_id=None, namespace=None):
    """Load + normalize a page config from disk (no cache). None on missing/parse error."""
    path = _page_path(page_id, tenant_id, namespace)
    if not path or not os.path.exists(path):
        return None
    try:
        with open(path, encoding='utf-8') as f:
            cfg = json.load(f)
    except Exception as exc:
        # T1340: os.path.exists said the file is there, so this is a read or parse
        # failure. None is the same answer as "no such page", and callers build widget
        # access decisions on it -- reported rather than changed, because the None
        # contract has many readers (see the ticket).
        # deny-ok: the widget gate asks widget_context.refuse_if_unreadable before it trusts None
        return swallowed('permissions_common.page_config_unreadable', None,
                         page_id=page_id, error=type(exc).__name__)
    try:
        from .pageconfig_schema import normalize_page_config
        cfg = normalize_page_config(cfg)
    except Exception:
        try:
            from pageconfig_schema import normalize_page_config
            cfg = normalize_page_config(cfg)
        except Exception:
            pass
    return cfg

def _find_widget(cfg, widget_id):
    """Find a widget dict in a (normalized) page config by id. None if absent."""
    if not isinstance(cfg, dict):
        return None
    wid = str(widget_id)
    for w in _iter_page_widgets(cfg):
        if str(w.get('id') or w.get('widgetId') or w.get('i') or '') == wid:
            return w
    return None

def _find_section_by_id(cfg, section_id):
    """T1144: find a v3 SECTION dict (views[].sections[]) by its own id --
    distinct from _find_widget, which walks section BODIES (iter_widgets)
    and therefore never matches a section id itself. A section-header
    filter dropdown sends its section id as `widgetId` (same channel a
    canvas widget uses for its own id), so callers resolving that id need
    this fallback or the lookup silently misses every section-header
    dropdown. v3 only -- legacy/v2 configs have no sections to find."""
    if not isinstance(cfg, dict):
        return None
    sid = str(section_id)
    for v in cfg.get('views') or []:
        if not isinstance(v, dict):
            continue
        for sec in v.get('sections') or []:
            if isinstance(sec, dict) and str(sec.get('id')) == sid:
                return sec
    return None

def _widget_column_maps_by_view(w):
    """Every per-column config map on a widget, each with the id of the VIEW it
    belongs to: [(view_id, columns_map)]. The flat config.columns map has no
    view (None); each envelope view's typeConfig.columns carries its `viewId`.
    T2334: a table widget keeps one column map per view, so a per-column
    setting that must be judged for the view the user is ON (the "+ New"
    override, add_linked_gate) needs to know which map is which."""
    out = []
    cfg = w.get('config')
    if isinstance(cfg, dict) and isinstance(cfg.get('columns'), dict):
        out.append((None, cfg['columns']))
    view_lists = []
    views = w.get('views')
    if isinstance(views, list):
        view_lists.append(views)
    if isinstance(cfg, dict):
        env = cfg.get('envelope')
        if isinstance(env, dict) and isinstance(env.get('views'), list):
            view_lists.append(env['views'])
    for vl in view_lists:
        for v in vl:
            if isinstance(v, dict):
                tc = v.get('typeConfig')
                if isinstance(tc, dict) and isinstance(tc.get('columns'), dict):
                    out.append((v.get('viewId'), tc['columns']))
    return out


def _widget_column_maps(w):
    """Every per-column config map on a widget: flat config.columns plus each
    envelope view's typeConfig.columns. Both keyed by field_XXXX (D3 field-ID).
    E18-S3 also descends into config.envelope.views (master_detail keeps its
    OWN envelope under config.envelope -- E7) so the per-column gates cover
    the split-page list view too. Same walk as _widget_column_maps_by_view
    (one source), without the view ids.
    """
    return [m for _vid, m in _widget_column_maps_by_view(w)]

_FM_CACHE = {}   # (tenant_id, table_id) -> (mtime, fields_dict)


class FieldMetaUnreadable(RuntimeError):
    """T1340: the field_meta overlay for a table EXISTS but could not be read.

    Raised instead of answering {}, because {} is not "we do not know" -- it is
    the positive statement "this table restricts nothing", and every consumer
    acts on it: permissions.py builds hidden/read-only column sets from it,
    link_scope filters the link picker with it, filters_sql compiles it into
    WHERE clauses. One unparseable file therefore un-hid every roleAccess field
    and un-locked every editRoles field, for every role, silently.

    An ABSENT overlay is still {} -- that genuinely means "nothing configured".
    This is only for the file that is there and will not read."""



UNREADABLE_DETAIL = "Access rules are temporarily unreadable; the request was refused"


def refuse_unreadable(where: str, **ctx):
    """T1422: a gate that cannot read its own rules REFUSES, it does not permit.

    Every call site that hands control here used to substitute a permissive
    default when the rules would not load -- an empty hidden-column set, an
    empty write-blocked set, an empty field list, "no link filter". None of
    those mean "we do not know": each is the positive claim "nothing is
    restricted here", and the consumers act on it. T1340 fixed exactly this in
    the LOADER (FieldMetaUnreadable above); these were the frames one level up
    that turned the raised answer straight back into permission, so the loader
    refused and the caller granted.

    The traceback and context go through swallow() -- the failure stays
    diagnosable, which the bare `except: pass` shapes were not -- and the
    request answers 503. 503 rather than 403 on purpose: the role was not
    denied, the rules were unavailable, and the difference is what tells an
    owner to go and look at the file instead of at the user's permissions.

    Must be called from inside an `except` block: swallow() reads the live
    exception for its breadcrumb, and an HTTPException already on its way out
    is re-raised untouched -- a 403 from a deeper gate is a real answer about
    this caller and must not be relabelled as "rules unavailable". Handling it
    here rather than as `except HTTPException: raise` at every call site keeps
    the six sites to one line of handling each.
    """
    _live = _sys.exc_info()[1]
    if isinstance(_live, HTTPException):
        raise _live
    swallow(where, **ctx)
    raise HTTPException(
        status_code=503,
        detail=UNREADABLE_DETAIL,
    )


def read_config_or_refuse(path, where: str, **ctx):
    """A JSON config object for a GATE: {} when the file is absent (nothing was
    ever configured), the object when it reads, 503 (refuse_unreadable) when it
    is there and will not read or is not an object. T2455 (R2-04): the shape
    `except Exception: cfg = {}` answers "nothing is configured" for a file whose
    rules are merely unknown."""
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding='utf-8') as f:
            cfg = json.load(f)
        if not isinstance(cfg, dict):
            raise ValueError('config is not an object')
        return cfg
    except (OSError, ValueError):
        refuse_unreadable(where, **ctx)


def _field_meta_fields(table_id, tenant_id=None):
    """Normalized ``fields`` dict of the per-tenant field_meta overlay for a
    table; {} when the overlay is ABSENT. mtime-keyed cache: the PUT rewrites
    the file, so changes apply on the next request with no TTL lag.

    T1340: a file that exists but does not read is no longer {}. The docstring
    used to justify that with "the overlay is only ever written through the
    validated owner-only PUT" -- true of the writer, and no protection at all
    against a partial write, a half-finished restore, a hand-edit, or a disk.
    Order of preference now: the last value we read successfully (stale beats
    open), otherwise raise FieldMetaUnreadable and let the request fail."""
    try:
        tid = int(table_id)
    except (TypeError, ValueError):
        return {}
    key = (tenant_id, tid)
    try:
        from .tenant_paths import field_meta_dir
        from .recordlayout_schema import normalize_field_meta
        path = os.path.join(field_meta_dir(tenant_id), '%d.json' % tid)
        try:
            mtime = os.path.getmtime(path)
        except FileNotFoundError:     # T2444: absent only; any other OSError refuses below
            _FM_CACHE.pop(key, None)
            return {}
        hit = _FM_CACHE.get(key)
        if hit and hit[0] == mtime:
            return hit[1]
        with open(path, encoding='utf-8') as f:
            cfg = json.load(f)
        fields = normalize_field_meta(cfg, tid).get('fields') or {}
    except Exception as exc:
        # T1340: the file is THERE (getmtime succeeded above; its absence already
        # returned {} through the inner OSError branch), so this is a read or parse
        # failure on a permission overlay. Two answers, neither of them {}:
        _stale = _FM_CACHE.get(key)
        if _stale:
            # Stale beats open. The overlay we last read is a restriction the owner
            # actually configured; the mtime changed, but nothing says the NEW file
            # removes restrictions -- and if it does, the next successful read applies
            # it. ERROR-level, because this one is ours to fix.
            return swallowed('permissions_common.field_meta_stale', _stale[1],
                             table_id=tid, error=type(exc).__name__)
        swallow('permissions_common.field_meta_unreadable',
                table_id=tid, error=type(exc).__name__)
        raise FieldMetaUnreadable(
            'field_meta for table %d exists but could not be read (%s)'
            % (tid, type(exc).__name__)) from exc
    _FM_CACHE[key] = (mtime, fields)
    return fields